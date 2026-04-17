from flask import Blueprint, current_app, flash, render_template, request

from app.models import LLMCallLog, OperationLog, Role, User
from app.services.auth_service import AuthService
from app.utils.auth import login_required, role_required
from app.utils.constants import PROCUREMENT_METHODS, PROJECT_STATUSES, RISK_LEVELS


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
