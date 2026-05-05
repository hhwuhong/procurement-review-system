import json

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    stream_with_context,
    url_for,
)

from app.models import Project, ProjectFile, ProjectImportLog, ReviewAssignment, ReviewBatch, ReviewIssue, ReviewRecord, User, WorkflowLog
from app.services.ai_pre_review_service import AiPreReviewService
from app.services.compliance_service import ComplianceService
from app.services.file_service import FileService
from app.services.jdy_sync_service import JdySyncService
from app.services.local_document_viewer_service import LocalDocumentViewerService
from app.services.log_service import LogService
from app.services.professional_review_service import ProfessionalReviewService
from app.services.project_import_service import ProjectImportService
from app.services.project_service import ProjectService
from app.services.review_service import ReviewService
from app.services.workflow_service import WorkflowService
from app.services.workflow_config_service import WorkflowConfigService
from app.services.excel_import_service import ExcelImportService
from app.utils.auth import login_required, role_required
from app.utils.constants import (
    PROCUREMENT_METHODS,
    PROCUREMENT_TYPE_LABELS,
    PROJECT_SOURCE_TYPES,
    REVIEW_CONCLUSIONS,
    REVIEW_ROLE_ORDER,
    REVIEWER_DECISIONS,
    ROLE_LABELS,
    WORKFLOW_STATUS_FILTER_LABELS,
    WORKFLOW_STATUS_LABELS,
    WORKFLOW_STATUS_UPDATE_LABELS,
)


project_bp = Blueprint("projects", __name__)


def _resolve_internal_next(default_endpoint: str, **values):
    target = (request.form.get("next") or request.args.get("next") or "").strip()
    if target.startswith("/") and not target.startswith("//"):
        return target
    return url_for(default_endpoint, **values)


def _resolve_internal_error_next(default_endpoint: str, **values):
    target = (request.form.get("next_on_error") or request.args.get("next_on_error") or "").strip()
    if target.startswith("/") and not target.startswith("//"):
        return target
    return url_for(default_endpoint, **values)


def _build_compliance_flash_message(project, base_message: str) -> str:
    if not g.current_user.has_role("admin"):
        return base_message
    diagnostics = ComplianceService.build_project_match_diagnostics(project)
    return (
        f"{base_message}（采购类型：{diagnostics['procurement_type_raw'] or '-'}，"
        f"启用合规点 {diagnostics['enabled_total']} 条，最终匹配 {diagnostics['matched_total']} 条）"
    )


def _get_accessible_file(file_id: int):
    file_record = ProjectFile.query.filter_by(id=file_id, is_deleted=False).first_or_404()
    _get_accessible_project(file_record.project_id)
    return file_record


def _get_accessible_project(project_id: int):
    query = ProjectService.base_query(user=g.current_user, include_deleted=False)
    project = query.filter(Project.id == project_id).first()
    if not project:
        abort(404)
    return project


def _get_review_page_context(project):
    latest_batch = ReviewBatch.query.filter_by(project_id=project.id).order_by(ReviewBatch.created_at.desc()).first()
    return {
        "latest_batch": latest_batch,
        "assignments": ReviewAssignment.query.filter_by(project_id=project.id).order_by(ReviewAssignment.review_role.asc()).all(),
        "review_records": ReviewRecord.query.filter_by(project_id=project.id).order_by(ReviewRecord.submitted_at.desc()).all(),
    }


def _get_latest_pre_review(project):
    return AiPreReviewService().get_latest_pre_review(project.id)


def _get_purchaser_options():
    return [user for user in User.query.order_by(User.full_name.asc()).all() if user.is_active and user.has_role("purchaser")]


@project_bp.route("/")
@login_required
def list_projects():
    filters = {
        "keyword": request.args.get("keyword", ""),
        "status": request.args.get("status", ""),
        "source_type": request.args.get("source_type", ""),
        "procurement_type": request.args.get("procurement_type", ""),
        "show_deleted": request.args.get("show_deleted", ""),
        "date_from": request.args.get("date_from", ""),
        "date_to": request.args.get("date_to", ""),
    }
    page = request.args.get("page", 1, type=int)
    per_page = ProjectService.normalize_per_page(request.args.get("per_page", ProjectService.DEFAULT_PER_PAGE))
    pagination = ProjectService.query_projects(filters, page=page, per_page=per_page, user=g.current_user)
    return render_template(
        "projects/list.html",
        pagination=pagination,
        status_filter_options=WORKFLOW_STATUS_FILTER_LABELS,
        status_update_options=WORKFLOW_STATUS_UPDATE_LABELS,
        filters=filters,
        procurement_types=PROCUREMENT_TYPE_LABELS,
        source_types=PROJECT_SOURCE_TYPES,
        purchaser_options=_get_purchaser_options(),
        per_page=per_page,
        per_page_min=ProjectService.MIN_PER_PAGE,
        per_page_max=ProjectService.MAX_PER_PAGE,
    )


@project_bp.route("/bulk-status", methods=["POST"])
@login_required
@role_required("admin", "purchase_admin")
def bulk_update_status():
    project_ids = [int(item) for item in request.form.getlist("project_ids") if str(item).isdigit()]
    target_status = request.form.get("target_status", "").strip()
    remark = request.form.get("remark", "").strip()
    try:
        result = ProjectService.bulk_update_status(project_ids, target_status, session["user_id"], remark)
        message = f"批量更新完成：成功 {result['success_count']} 个，失败 {result['fail_count']} 个。"
        if result["failures"]:
            message += " 失败原因：" + "；".join(
                f"项目{item['project_id']} - {item['reason']}" for item in result["failures"][:5]
            )
        flash(message, "success" if result["fail_count"] == 0 else "warning")
    except Exception as exc:  # noqa: BLE001
        flash(str(exc), "danger")
    return redirect(_resolve_internal_next("projects.list_projects"))


@project_bp.route("/create", methods=["GET", "POST"])
@login_required
@role_required("admin", "purchase_admin", "purchaser")
def create_project():
    if request.method == "POST":
        try:
            project = ProjectService.create_project(
                request.form,
                user_id=session["user_id"],
                source_type=request.form.get("source_type", "manual"),
            )
            WorkflowService.initialize_project(project, g.current_user, "手动创建项目")
            LogService.record_operation(g.current_user, "新增", "项目管理", f"创建项目 {project.display_name}")
            flash("项目创建成功。", "success")
            return redirect(url_for("projects.project_detail", project_id=project.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template(
        "projects/form.html",
        project=None,
        methods=PROCUREMENT_METHODS,
        statuses=WORKFLOW_STATUS_UPDATE_LABELS,
        procurement_types=PROCUREMENT_TYPE_LABELS,
        source_types=PROJECT_SOURCE_TYPES,
    )


@project_bp.route("/<int:project_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("admin", "purchase_admin", "purchaser")
def edit_project(project_id):
    project = _get_accessible_project(project_id)
    if g.current_user.has_role("purchaser") and project.created_by != g.current_user.id and not g.current_user.has_role("admin"):
        abort(403)
    if request.method == "POST":
        try:
            ProjectService.update_project(project, request.form)
            LogService.record_operation(g.current_user, "编辑", "项目管理", f"编辑项目 {project.display_name}")
            flash("项目更新成功。", "success")
            return redirect(url_for("projects.project_detail", project_id=project.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template(
        "projects/form.html",
        project=project,
        methods=PROCUREMENT_METHODS,
        statuses=WORKFLOW_STATUS_UPDATE_LABELS,
        procurement_types=PROCUREMENT_TYPE_LABELS,
        source_types=PROJECT_SOURCE_TYPES,
    )


@project_bp.route("/import/excel", methods=["GET", "POST"])
@login_required
@role_required("admin", "purchase_admin", "purchaser")
def import_excel():
    if request.method == "POST":
        procurement_type = request.form.get("procurement_type", "")
        upload_file = request.files.get("file")
        if not procurement_type or procurement_type not in PROCUREMENT_TYPE_LABELS:
            flash("请先选择采购类型。", "warning")
            return redirect(url_for("projects.import_excel"))
        if not upload_file or not upload_file.filename:
            flash("请选择需要导入的 Excel 文件。", "warning")
            return redirect(url_for("projects.import_excel"))
        try:
            log = ProjectImportService.import_excel(upload_file, procurement_type, g.current_user)
            flash(
                f"导入完成：成功 {log.success_count} 条，失败 {log.fail_count} 条。",
                "success" if log.fail_count == 0 else "warning",
            )
            return redirect(url_for("projects.import_logs"))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template("projects/import_excel.html", procurement_types=PROCUREMENT_TYPE_LABELS)


@project_bp.route("/import/logs")
@login_required
@role_required("admin", "purchase_admin", "purchaser")
def import_logs():
    query = ProjectImportLog.query.order_by(ProjectImportLog.created_at.desc())
    if g.current_user.has_role("purchaser") and not g.current_user.has_role("admin"):
        query = query.filter_by(imported_by=g.current_user.id)
    logs = query.limit(100).all()
    return render_template("projects/import_logs.html", logs=logs, procurement_types=PROCUREMENT_TYPE_LABELS)


@project_bp.route("/import/template/<procurement_type>")
@login_required
@role_required("admin", "purchase_admin", "purchaser")
def download_import_template(procurement_type):
    output = ExcelImportService.export_template(procurement_type)
    return send_file(
        output,
        as_attachment=True,
        download_name=f"{procurement_type}_导入模板.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@project_bp.route("/sync/jdy", methods=["GET", "POST"])
@login_required
@role_required("admin", "purchase_admin", "purchaser")
def jdy_sync():
    result = None
    if request.method == "POST":
        result = JdySyncService.sync_to_local(g.current_user)
        flash(result["message"], "warning" if not result["enabled"] else "info")
    return render_template("projects/jdy_sync.html", result=result, jdy_enabled=JdySyncService.is_enabled())


@project_bp.route("/<int:project_id>")
@login_required
def project_detail(project_id):
    project = _get_accessible_project(project_id)
    files = (
        ProjectFile.query.filter_by(project_id=project_id, is_deleted=False)
        .order_by(ProjectFile.is_current.desc(), ProjectFile.version_no.desc(), ProjectFile.created_at.desc())
        .all()
    )
    batches = ReviewBatch.query.filter_by(project_id=project_id).order_by(ReviewBatch.created_at.desc()).all()
    latest_batch = batches[0] if batches else None
    latest_issues = []
    compliance_stats = None
    if latest_batch:
        compliance_stats = {
            "total": latest_batch.compliance_total_count,
            "pass": latest_batch.compliance_pass_count,
            "fail": latest_batch.compliance_fail_count,
            "doubt": latest_batch.compliance_doubt_count,
            "unmentioned": latest_batch.compliance_unmentioned_count,
        }
        latest_issues = (
            ReviewIssue.query.filter_by(review_batch_id=latest_batch.id)
            .order_by(ReviewIssue.issue_no.asc())
            .limit(8)
            .all()
        )
    current_main_file = next((item for item in files if item.file_type == "main" and item.is_current), None)
    current_review_file = current_main_file or next((item for item in files if item.is_current), None)
    review_context = _get_review_page_context(project)
    workflow_logs = WorkflowLog.query.filter_by(project_id=project.id).order_by(WorkflowLog.created_at.desc()).all()
    latest_pre_review = _get_latest_pre_review(project)
    pre_review_context = AiPreReviewService().build_result_context(latest_pre_review) if latest_pre_review else None
    compliance_match_diagnostics = None
    if g.current_user.has_role("admin"):
        compliance_match_diagnostics = ComplianceService.build_project_match_diagnostics(project)
    file_delete_states = {file.id: FileService.can_delete_file(file) for file in files}
    workflow_config = WorkflowConfigService.get_for_project(project)
    return render_template(
        "projects/detail.html",
        project=project,
        files=files,
        current_review_file=current_review_file,
        batches=batches,
        latest_batch=latest_batch,
        latest_issues=latest_issues,
        compliance_stats=compliance_stats,
        detail_sections=ProjectService.build_detail_sections(project),
        assignments=review_context["assignments"],
        review_records=review_context["review_records"],
        workflow_logs=workflow_logs,
        workflow_status_labels=WORKFLOW_STATUS_LABELS,
        procurement_types=PROCUREMENT_TYPE_LABELS,
        role_labels=ROLE_LABELS,
        latest_pre_review=latest_pre_review,
        pre_review_context=pre_review_context,
        compliance_match_diagnostics=compliance_match_diagnostics,
        file_delete_states=file_delete_states,
        purchaser_options=_get_purchaser_options(),
        workflow_config=workflow_config,
        workflow_nodes=WorkflowConfigService.build_flow_nodes(workflow_config),
        has_project_workflow_config=WorkflowConfigService.is_project_override(workflow_config),
    )


@project_bp.route("/<int:project_id>/delete", methods=["POST"])
@login_required
@role_required("admin", "purchase_admin")
def delete_project(project_id):
    try:
        ProjectService.delete_project(project_id, session["user_id"], request.form.get("remark", ""))
        flash("项目已删除，默认列表中不再显示；历史痕迹已保留。", "success")
    except Exception as exc:  # noqa: BLE001
        flash(str(exc), "danger")
        return redirect(_resolve_internal_error_next("projects.project_detail", project_id=project_id))
    return redirect(_resolve_internal_next("projects.list_projects"))


@project_bp.route("/<int:project_id>/send-revision", methods=["POST"])
@login_required
@role_required("admin")
def send_revision_to_purchaser(project_id):
    project = _get_accessible_project(project_id)
    try:
        WorkflowService.send_revision_to_purchaser(
            project,
            g.current_user,
            request.form.get("purchaser_id", type=int),
            request.form.get("remarks", ""),
        )
        flash("已发送给采购员修改。", "success")
    except Exception as exc:  # noqa: BLE001
        flash(str(exc), "danger")
        return redirect(_resolve_internal_error_next("projects.project_detail", project_id=project.id))
    return redirect(_resolve_internal_next("projects.project_detail", project_id=project.id))


@project_bp.route("/<int:project_id>/ai-pre-review/run", methods=["POST"])
@login_required
@role_required("admin", "purchase_admin")
def run_ai_pre_review(project_id):
    project = _get_accessible_project(project_id)
    try:
        pre_review = AiPreReviewService().run_pre_review(project, session["user_id"])
        flash(f"AI 初步评审完成：{pre_review.summary or '已生成预审结果。'}", "success")
    except ValueError as exc:
        message = str(exc)
        if message in {
            AiPreReviewService.NO_COMPLIANCE_POINTS_MESSAGE,
            AiPreReviewService.NO_APPLICABLE_COMPLIANCE_POINTS_MESSAGE,
        }:
            flash(_build_compliance_flash_message(project, message), "warning")
        else:
            flash(message, "danger")
    except Exception as exc:  # noqa: BLE001
        flash(str(exc), "danger")
    return redirect(url_for("projects.project_detail", project_id=project.id))


@project_bp.route("/<int:project_id>/ai-pre-review/run-stream", methods=["POST"])
@login_required
@role_required("admin", "purchase_admin")
def run_ai_pre_review_stream(project_id):
    project = _get_accessible_project(project_id)
    user_id = session["user_id"]

    def emit(event_type: str, payload: dict):
        body = dict(payload or {})
        body.setdefault("event", event_type)
        if event_type == "completed":
            body.setdefault("redirect_url", url_for("projects.ai_pre_review_result", project_id=project.id))
            body.setdefault("reload_url", url_for("projects.project_detail", project_id=project.id))
        return f"event: {event_type}\ndata: {json.dumps(body, ensure_ascii=False)}\n\n"

    @stream_with_context
    def generate():
        service = AiPreReviewService()
        yield emit(
            "status",
            {
                "message": "已接收 AI 初步评审请求，正在准备调用大模型。",
                "project_id": project.id,
                "project_name": project.display_name,
            },
        )
        for event in service.stream_pre_review(project, user_id):
            yield emit(event.get("event", "status"), event)

    headers = {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    }
    return Response(generate(), mimetype="text/event-stream", headers=headers)


@project_bp.route("/<int:project_id>/ai-pre-review")
@login_required
def ai_pre_review_result(project_id):
    project = _get_accessible_project(project_id)
    pre_review = _get_latest_pre_review(project)
    if not pre_review:
        flash("当前项目尚无 AI 初步评审记录。", "warning")
        return redirect(url_for("projects.project_detail", project_id=project.id))
    context = AiPreReviewService().build_result_context(pre_review)
    return render_template(
        "projects/ai_pre_review_result.html",
        project=project,
        pre_review=pre_review,
        context=context,
        role_labels=ROLE_LABELS,
    )


@project_bp.route("/<int:project_id>/ai-pre-review/document")
@login_required
def ai_pre_review_document(project_id):
    project = _get_accessible_project(project_id)
    pre_review = _get_latest_pre_review(project)
    if not pre_review:
        flash("当前项目尚无 AI 初步评审记录。", "warning")
        return redirect(url_for("projects.project_detail", project_id=project.id))
    dimension = request.args.get("dimension", "").strip()
    pre_review_service = AiPreReviewService()
    ReviewService().ensure_parsed(pre_review.file)
    highlight_view = pre_review_service.build_highlight_view(pre_review, dimension=dimension)
    context = pre_review_service.build_result_context(pre_review)
    highlight_items = pre_review_service.get_dimension_items(pre_review, dimension) if dimension else [
        item for item in pre_review.items if item.item_type == "issue"
    ]
    local_view_result = None
    if request.args.get("open_local", "1") != "0":
        local_docx = LocalDocumentViewerService.build_highlight_docx(
            pre_review.file,
            pre_review.file.parsed_document,
            highlight_items,
            title="AI 初审高亮文本",
        )
        local_view_result = LocalDocumentViewerService.open_preferred(local_docx)
    return render_template(
        "projects/ai_pre_review_document.html",
        project=project,
        pre_review=pre_review,
        highlight_view=highlight_view,
        context=context,
        selected_dimension=dimension,
        local_view_result=local_view_result,
    )


@project_bp.route("/<int:project_id>/workflow-config", methods=["GET", "POST"])
@login_required
@role_required("admin")
def project_workflow_config(project_id):
    project = _get_accessible_project(project_id)
    configurable_statuses = {"draft", "pending_review", "ai_pre_review_failed", "pending_assignment"}
    if request.method == "POST":
        try:
            if project.current_status not in configurable_statuses:
                raise ValueError("当前项目已进入评审流转，不能再调整项目流程。")
            if request.form.get("action") == "reset":
                WorkflowConfigService.reset_project_config(project)
                flash("已恢复为采购类型默认流程。", "success")
            else:
                WorkflowConfigService.save_project_config(project, request.form, session.get("user_id"))
                flash("项目流程配置已保存。", "success")
            return redirect(url_for("projects.assign_reviewers", project_id=project.id) if project.current_status == "pending_assignment" else url_for("projects.project_detail", project_id=project.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")

    default_config = WorkflowConfigService.get_for_procurement_type(project.procurement_type)
    workflow_config = WorkflowConfigService.get_for_project(project)
    return render_template(
        "projects/workflow_config.html",
        project=project,
        workflow_config=workflow_config,
        default_config=default_config,
        enabled_review_roles=WorkflowConfigService.get_enabled_review_roles(project),
        review_role_order=REVIEW_ROLE_ORDER,
        role_labels=ROLE_LABELS,
        workflow_nodes=WorkflowConfigService.build_flow_nodes(workflow_config, include_optional=True),
        has_project_workflow_config=WorkflowConfigService.is_project_override(workflow_config),
        can_edit_workflow=project.current_status in configurable_statuses,
    )


@project_bp.route("/<int:project_id>/assign", methods=["GET", "POST"])
@login_required
@role_required("admin", "purchase_admin")
def assign_reviewers(project_id):
    project = _get_accessible_project(project_id)
    latest_pre_review = _get_latest_pre_review(project)
    workflow_config = WorkflowConfigService.get_for_project(project)
    enabled_review_roles = WorkflowConfigService.get_enabled_review_roles(project)
    finance_users = [user for user in User.query.order_by(User.full_name.asc()).all() if user.has_role("finance_reviewer")]
    legal_users = [user for user in User.query.order_by(User.full_name.asc()).all() if user.has_role("legal_reviewer")]
    audit_users = [user for user in User.query.order_by(User.full_name.asc()).all() if user.has_role("audit_reviewer")]
    reviewer_options = {
        "finance_reviewer": finance_users,
        "legal_reviewer": legal_users,
        "audit_reviewer": audit_users,
    }
    if request.method == "POST":
        try:
            reviewers = {}
            for role in enabled_review_roles:
                reviewers[role] = User.query.get_or_404(request.form.get(role, type=int))
            WorkflowService.assign_reviewers(project, g.current_user, reviewers, request.form.get("remarks", ""))
            flash("评审员分派完成。", "success")
            return redirect(url_for("projects.project_detail", project_id=project.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    existing = {item.review_role: item for item in project.review_assignments}
    return render_template(
        "projects/assign.html",
        project=project,
        latest_pre_review=latest_pre_review,
        pre_review_context=AiPreReviewService().build_result_context(latest_pre_review) if latest_pre_review else None,
        workflow_config=workflow_config,
        enabled_review_roles=enabled_review_roles,
        workflow_nodes=WorkflowConfigService.build_flow_nodes(workflow_config),
        has_project_workflow_config=WorkflowConfigService.is_project_override(workflow_config),
        reviewer_options=reviewer_options,
        role_labels=ROLE_LABELS,
        existing=existing,
    )


@project_bp.route("/<int:project_id>/review/<review_role>", methods=["GET", "POST"])
@login_required
@role_required("admin", "finance_reviewer", "legal_reviewer", "audit_reviewer")
def review_project(project_id, review_role):
    project = _get_accessible_project(project_id)
    role_route_map = {
        "finance_reviewer": "finance_reviewer",
        "legal_reviewer": "legal_reviewer",
        "audit_reviewer": "audit_reviewer",
    }
    if review_role not in role_route_map:
        abort(404)
    if not (g.current_user.has_role("admin") or g.current_user.has_role(review_role)):
        abort(403)

    assignment_query = ReviewAssignment.query.filter_by(project_id=project.id, review_role=review_role)
    if not g.current_user.has_role("admin"):
        assignment_query = assignment_query.filter_by(reviewer_id=g.current_user.id)
    assignment = assignment_query.first()
    if not assignment and not g.current_user.has_role("admin"):
        abort(403)

    if request.method == "POST":
        try:
            WorkflowService.submit_review(
                project,
                g.current_user,
                review_role,
                request.form,
            )
            flash("评审意见已提交。", "success")
            return redirect(url_for("projects.project_detail", project_id=project.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")

    pre_review = assignment.ai_pre_review if assignment and assignment.ai_pre_review else _get_latest_pre_review(project)
    pre_review_service = AiPreReviewService()
    dimension = {"finance_reviewer": "财务", "legal_reviewer": "法规", "audit_reviewer": "审计"}[review_role]
    ai_items = pre_review_service.get_dimension_items(pre_review, dimension) if pre_review else []
    compliance_items = pre_review_service.get_dimension_compliance(pre_review, dimension) if pre_review else []
    highlight_view = pre_review_service.build_highlight_view(pre_review, dimension=dimension) if pre_review else {"html": "", "annotations": []}
    review_draft = ProfessionalReviewService.build_review_draft(pre_review, dimension)
    approved_clause_references = ProfessionalReviewService.find_approved_clause_references(project, ai_items)
    return render_template(
        "projects/review_form.html",
        project=project,
        review_role=review_role,
        role_label=ROLE_LABELS.get(review_role, review_role),
        dimension=dimension,
        conclusions=REVIEW_CONCLUSIONS,
        reviewer_decisions=REVIEWER_DECISIONS,
        pre_review=pre_review,
        ai_items=ai_items,
        compliance_items=compliance_items,
        highlight_view=highlight_view,
        review_draft=review_draft,
        approved_clause_references=approved_clause_references,
    )


@project_bp.route("/<int:project_id>/revision", methods=["GET", "POST"])
@login_required
@role_required("purchaser")
def submit_revision(project_id):
    project = _get_accessible_project(project_id)
    if request.method == "POST":
        try:
            WorkflowService.submit_revision(project, g.current_user, request.form.get("remarks", ""))
            flash("修改完成，已提交采购管理员确认。", "success")
            return redirect(url_for("projects.project_detail", project_id=project.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template(
        "projects/revision.html",
        project=project,
        current_review_file=FileService.get_current_main_file(project.id),
    )


@project_bp.route("/<int:project_id>/audit-confirm", methods=["GET", "POST"])
@login_required
@role_required("admin", "audit_reviewer")
def audit_confirm(project_id):
    project = _get_accessible_project(project_id)
    if request.method == "POST":
        try:
            WorkflowService.submit_audit_confirmation(
                project,
                g.current_user,
                request.form.get("conclusion", ""),
                request.form.get("remarks", ""),
            )
            flash("审计确认已提交。", "success")
            return redirect(url_for("projects.project_detail", project_id=project.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template("projects/audit_confirm.html", project=project)


@project_bp.route("/<int:project_id>/final-confirm", methods=["GET", "POST"])
@login_required
@role_required("admin", "purchase_admin")
def final_confirm(project_id):
    project = _get_accessible_project(project_id)
    if request.method == "POST":
        try:
            WorkflowService.final_confirm(project, g.current_user, request.form.get("remarks", ""))
            flash("项目已完成最终确认。", "success")
            return redirect(url_for("projects.project_detail", project_id=project.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template("projects/final_confirm.html", project=project)


@project_bp.route("/<int:project_id>/workflow-logs")
@login_required
def workflow_logs(project_id):
    project = _get_accessible_project(project_id)
    logs = WorkflowLog.query.filter_by(project_id=project.id).order_by(WorkflowLog.created_at.desc()).all()
    return render_template("projects/workflow_logs.html", project=project, logs=logs, status_labels=WORKFLOW_STATUS_LABELS)


@project_bp.route("/<int:project_id>/upload", methods=["POST"])
@login_required
@role_required("admin", "purchase_admin", "purchaser")
def upload_file(project_id):
    project = _get_accessible_project(project_id)
    upload_file = request.files.get("file")
    file_type = request.form.get("file_type", "attachment")
    remark = request.form.get("remark", "")
    try:
        revision_owner_id = project.revision_assignee_id or project.created_by
        if file_type == "revision" and project.current_status in {"waiting_revision", "rejected"} and revision_owner_id != g.current_user.id:
            raise ValueError("仅被指定的采购员可上传本轮修订版采购文件。")
        file_record = FileService.save_project_file(project, upload_file, file_type, session["user_id"], remark)
        ReviewService().ensure_parsed(file_record)
        if (
            current_app.config.get("AI_PRE_REVIEW_AUTO")
            and file_type == "main"
            and project.current_status in {"pending_review", "ai_pre_review_failed"}
        ):
            try:
                AiPreReviewService().run_pre_review(project, session["user_id"])
                flash("文件上传并解析成功，已自动完成 AI 初步评审。", "success")
            except ValueError as auto_exc:
                message = str(auto_exc)
                if message in {
                    AiPreReviewService.NO_COMPLIANCE_POINTS_MESSAGE,
                    AiPreReviewService.NO_APPLICABLE_COMPLIANCE_POINTS_MESSAGE,
                }:
                    flash(_build_compliance_flash_message(project, message), "warning")
                else:
                    flash(message, "danger")
                return redirect(url_for("projects.project_detail", project_id=project_id))
            except Exception as auto_exc:  # noqa: BLE001
                flash(f"文件已上传，但自动 AI 初步评审失败：{auto_exc}", "warning")
                return redirect(url_for("projects.project_detail", project_id=project_id))
        LogService.record_operation(g.current_user, "上传", "文件管理", f"上传文件 {file_record.original_filename}")
        flash("文件上传并解析成功。", "success")
    except Exception as exc:  # noqa: BLE001
        flash(str(exc), "danger")
    return redirect(url_for("projects.project_detail", project_id=project_id))


@project_bp.route("/files/<int:file_id>/preview")
@login_required
def preview_file(file_id):
    file_record = _get_accessible_file(file_id)
    ReviewService().ensure_parsed(file_record)
    preview = ReviewService.preview_parsed_document(file_record)
    if not preview:
        flash("当前文件尚未解析。", "warning")
        return redirect(url_for("projects.project_detail", project_id=file_record.project_id))
    local_view_result = None
    if request.args.get("open_local", "1") != "0":
        local_docx = LocalDocumentViewerService.build_parsed_text_docx(file_record, file_record.parsed_document)
        local_view_result = LocalDocumentViewerService.open_preferred(local_docx)
    return render_template("files/preview.html", file_record=file_record, preview=preview, local_view_result=local_view_result)


@project_bp.route("/files/<int:file_id>/download")
@login_required
def download_file(file_id):
    file_record = _get_accessible_file(file_id)
    return send_file(file_record.file_path, as_attachment=True, download_name=file_record.original_filename)


@project_bp.route("/files/<int:file_id>/delete", methods=["POST"])
@login_required
def delete_file(file_id):
    file_record = _get_accessible_file(file_id)
    project = _get_accessible_project(file_record.project_id)
    can_manage_file = (
        g.current_user.has_role("admin")
        or g.current_user.has_role("purchase_admin")
        or project.created_by == g.current_user.id
        or file_record.uploaded_by == g.current_user.id
    )
    if not can_manage_file:
        abort(403)
    try:
        FileService.logical_delete(file_record)
        LogService.record_operation(g.current_user, "删除", "文件管理", f"删除项目文件 {file_record.original_filename}")
        flash("文件已删除。", "success")
    except ValueError as exc:
        LogService.record_operation(g.current_user, "拒绝删除", "文件管理", f"拒绝删除文件 {file_record.original_filename}：{exc}")
        flash(str(exc), "warning")
    return redirect(url_for("projects.project_detail", project_id=file_record.project_id))
