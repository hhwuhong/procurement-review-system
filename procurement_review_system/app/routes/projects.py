from flask import (
    Blueprint,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    send_file,
    url_for,
)

from app.models import Project, ProjectFile, ReviewBatch
from app.services.file_service import FileService
from app.services.log_service import LogService
from app.services.project_service import ProjectService
from app.services.review_service import ReviewService
from app.utils.auth import login_required, role_required
from app.utils.constants import PROCUREMENT_METHODS, PROJECT_STATUSES


project_bp = Blueprint("projects", __name__)


@project_bp.route("/")
@login_required
def list_projects():
    filters = {
        "keyword": request.args.get("keyword", ""),
        "status": request.args.get("status", ""),
        "date_from": request.args.get("date_from", ""),
        "date_to": request.args.get("date_to", ""),
    }
    page = request.args.get("page", 1, type=int)
    pagination = ProjectService.query_projects(filters, page=page, per_page=10)
    return render_template(
        "projects/list.html",
        pagination=pagination,
        statuses=PROJECT_STATUSES,
        filters=filters,
    )


@project_bp.route("/create", methods=["GET", "POST"])
@login_required
@role_required("admin", "operator")
def create_project():
    if request.method == "POST":
        try:
            project = ProjectService.create_project(request.form, user_id=session["user_id"])
            LogService.record_operation(
                user=g.current_user,
                action_type="新增",
                module="项目管理",
                summary=f"创建项目 {project.name}",
            )
            flash("项目创建成功。", "success")
            return redirect(url_for("projects.project_detail", project_id=project.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template("projects/form.html", project=None, methods=PROCUREMENT_METHODS, statuses=PROJECT_STATUSES)


@project_bp.route("/<int:project_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("admin", "operator")
def edit_project(project_id):
    project = Project.query.get_or_404(project_id)
    if request.method == "POST":
        try:
            ProjectService.update_project(project, request.form)
            LogService.record_operation(g.current_user, "编辑", "项目管理", f"编辑项目 {project.name}")
            flash("项目更新成功。", "success")
            return redirect(url_for("projects.project_detail", project_id=project.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template("projects/form.html", project=project, methods=PROCUREMENT_METHODS, statuses=PROJECT_STATUSES)


@project_bp.route("/<int:project_id>")
@login_required
def project_detail(project_id):
    project = Project.query.get_or_404(project_id)
    files = (
        ProjectFile.query.filter_by(project_id=project_id, is_deleted=False)
        .order_by(ProjectFile.is_current.desc(), ProjectFile.version_no.desc(), ProjectFile.created_at.desc())
        .all()
    )
    batches = ReviewBatch.query.filter_by(project_id=project_id).order_by(ReviewBatch.created_at.desc()).all()
    latest_batch = batches[0] if batches else None
    compliance_stats = None
    if latest_batch:
        compliance_stats = {
            "total": latest_batch.compliance_total_count,
            "pass": latest_batch.compliance_pass_count,
            "fail": latest_batch.compliance_fail_count,
            "doubt": latest_batch.compliance_doubt_count,
            "unmentioned": latest_batch.compliance_unmentioned_count,
        }
    return render_template(
        "projects/detail.html",
        project=project,
        files=files,
        batches=batches,
        latest_batch=latest_batch,
        compliance_stats=compliance_stats,
    )


@project_bp.route("/<int:project_id>/upload", methods=["POST"])
@login_required
@role_required("admin", "operator", "dept_user")
def upload_file(project_id):
    project = Project.query.get_or_404(project_id)
    upload_file = request.files.get("file")
    file_type = request.form.get("file_type", "attachment")
    remark = request.form.get("remark", "")
    try:
        file_record = FileService.save_project_file(project, upload_file, file_type, session["user_id"], remark)
        ReviewService().ensure_parsed(file_record)
        LogService.record_operation(g.current_user, "上传", "文件管理", f"上传文件 {file_record.original_filename}")
        flash("文件上传并解析成功。", "success")
    except Exception as exc:  # noqa: BLE001
        flash(str(exc), "danger")
    return redirect(url_for("projects.project_detail", project_id=project_id))


@project_bp.route("/files/<int:file_id>/preview")
@login_required
def preview_file(file_id):
    file_record = ProjectFile.query.get_or_404(file_id)
    preview = ReviewService.preview_parsed_document(file_record)
    if not preview:
        flash("当前文件尚未解析。", "warning")
        return redirect(url_for("projects.project_detail", project_id=file_record.project_id))
    return render_template("files/preview.html", file_record=file_record, preview=preview)


@project_bp.route("/files/<int:file_id>/download")
@login_required
def download_file(file_id):
    file_record = ProjectFile.query.get_or_404(file_id)
    return send_file(file_record.file_path, as_attachment=True, download_name=file_record.original_filename)
