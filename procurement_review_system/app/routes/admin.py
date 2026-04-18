from flask import Blueprint, current_app, flash, redirect, render_template, request, send_file, url_for

from app.models import CompliancePoint, LLMCallLog, OperationLog, Role, User
from app.services.auth_service import AuthService
from app.services.compliance_service import ComplianceService
from app.utils.auth import login_required, role_required
from app.utils.constants import COMPLIANCE_DIMENSIONS, PROCUREMENT_METHODS, PROJECT_STATUSES, RISK_LEVELS


admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/users")
@login_required
@role_required("admin")
def user_list():
    users = User.query.order_by(User.created_at.desc()).all()
    roles = Role.query.all()
    return render_template("admin/users.html", users=users, roles=roles)


@admin_bp.route("/users/create", methods=["GET", "POST"])
@login_required
@role_required("admin")
def create_user():
    roles = Role.query.all()
    if request.method == "POST":
        try:
            role_names = request.form.getlist("roles")
            AuthService.create_user(request.form, role_names)
            flash("用户创建成功。", "success")
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template("admin/user_form.html", user=None, roles=roles)


@admin_bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("admin")
def edit_user(user_id):
    user = User.query.get_or_404(user_id)
    roles = Role.query.all()
    if request.method == "POST":
        try:
            role_names = request.form.getlist("roles")
            AuthService.update_user(user, request.form, role_names)
            flash("用户更新成功。", "success")
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template("admin/user_form.html", user=user, roles=roles)


@admin_bp.route("/logs")
@login_required
@role_required("admin")
def logs():
    operation_logs = OperationLog.query.order_by(OperationLog.created_at.desc()).limit(200).all()
    llm_logs = LLMCallLog.query.order_by(LLMCallLog.created_at.desc()).limit(200).all()
    return render_template("admin/logs.html", operation_logs=operation_logs, llm_logs=llm_logs)


@admin_bp.route("/settings")
@login_required
@role_required("admin")
def settings():
    llm_base_url = current_app.config.get("LLM_BASE_URL", "")
    db_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "")
    if "@" in db_uri and "://" in db_uri:
        prefix, suffix = db_uri.split("://", 1)
        if "@" in suffix and ":" in suffix.split("@", 1)[0]:
            userinfo, rest = suffix.split("@", 1)
            username = userinfo.split(":", 1)[0]
            db_uri = f"{prefix}://{username}:******@{rest}"
    return render_template(
        "admin/settings.html",
        config_info={
            "app_name": current_app.config.get("APP_NAME"),
            "database_uri": db_uri,
            "upload_dir": current_app.config.get("UPLOAD_DIR"),
            "llm_model": current_app.config.get("LLM_MODEL"),
            "llm_base_url_configured": "是" if llm_base_url else "否",
            "llm_mock_enabled": "是" if current_app.config.get("LLM_MOCK_ENABLED") else "否",
            "timeout": current_app.config.get("LLM_TIMEOUT"),
            "temperature": current_app.config.get("LLM_TEMPERATURE"),
            "procurement_methods": PROCUREMENT_METHODS,
            "project_statuses": PROJECT_STATUSES,
            "risk_levels": RISK_LEVELS,
        },
    )


@admin_bp.route("/compliance-points")
@login_required
@role_required("admin")
def compliance_points():
    filters = {
        "keyword": request.args.get("keyword", ""),
        "dimension": request.args.get("dimension", ""),
        "enabled": request.args.get("enabled", ""),
        "procurement_method": request.args.get("procurement_method", ""),
    }
    points = ComplianceService.query_points(filters).all()
    return render_template(
        "admin/compliance_list.html",
        points=points,
        filters=filters,
        dimensions=COMPLIANCE_DIMENSIONS,
        procurement_methods=PROCUREMENT_METHODS,
    )


@admin_bp.route("/compliance-points/create", methods=["GET", "POST"])
@login_required
@role_required("admin")
def compliance_point_create():
    if request.method == "POST":
        try:
            point = ComplianceService.save_point(request.form)
            flash("合规点创建成功。", "success")
            return redirect(url_for("admin.compliance_point_edit", point_id=point.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template(
        "admin/compliance_form.html",
        point=None,
        dimensions=COMPLIANCE_DIMENSIONS,
        procurement_methods=PROCUREMENT_METHODS,
        risk_levels=RISK_LEVELS,
    )


@admin_bp.route("/compliance-points/<int:point_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("admin")
def compliance_point_edit(point_id):
    point = CompliancePoint.query.get_or_404(point_id)
    if request.method == "POST":
        try:
            ComplianceService.save_point(request.form, point=point)
            flash("合规点更新成功。", "success")
            return redirect(url_for("admin.compliance_points"))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template(
        "admin/compliance_form.html",
        point=point,
        dimensions=COMPLIANCE_DIMENSIONS,
        procurement_methods=PROCUREMENT_METHODS,
        risk_levels=RISK_LEVELS,
    )


@admin_bp.route("/compliance-points/<int:point_id>/toggle", methods=["POST"])
@login_required
@role_required("admin")
def compliance_point_toggle(point_id):
    point = CompliancePoint.query.get_or_404(point_id)
    point.enabled = not point.enabled
    from app.extensions import db

    db.session.commit()
    flash("合规点状态已更新。", "success")
    return redirect(url_for("admin.compliance_points"))


@admin_bp.route("/compliance-points/<int:point_id>/delete", methods=["POST"])
@login_required
@role_required("admin")
def compliance_point_delete(point_id):
    point = CompliancePoint.query.get_or_404(point_id)
    ComplianceService.delete_point(point)
    flash("合规点已删除。", "success")
    return redirect(url_for("admin.compliance_points"))


@admin_bp.route("/compliance-points/import", methods=["GET", "POST"])
@login_required
@role_required("admin")
def compliance_point_import():
    if request.method == "POST":
        upload_file = request.files.get("file")
        if not upload_file or not upload_file.filename:
            flash("请选择要导入的 Excel 文件。", "warning")
            return redirect(url_for("admin.compliance_point_import"))
        try:
            count = ComplianceService.import_from_excel(upload_file)
            flash(f"合规点导入完成，共处理 {count} 条。", "success")
            return redirect(url_for("admin.compliance_points"))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template("admin/compliance_import.html")


@admin_bp.route("/compliance-points/template")
@login_required
@role_required("admin")
def compliance_point_template():
    output = ComplianceService.export_import_template()
    return send_file(
        output,
        as_attachment=True,
        download_name="合规点导入模板.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
