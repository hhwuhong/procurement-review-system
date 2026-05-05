from flask import Blueprint, current_app, flash, redirect, render_template, request, send_file, session, url_for

from app.models import CompliancePoint, LLMCallLog, OperationLog, Role, User
from app.services.auth_service import AuthService
from app.services.compliance_service import ComplianceService
from app.services.llm_config_service import LLMConfigService
from app.services.workflow_config_service import WorkflowConfigService
from app.utils.auth import login_required, role_required
from app.utils.constants import (
    COMPLIANCE_DIMENSIONS,
    PROCUREMENT_METHODS,
    PROCUREMENT_TYPE_LABELS,
    PROJECT_STATUSES,
    REVIEW_ROLE_ORDER,
    RISK_LEVELS,
    ROLE_LABELS,
)
from app.utils.llm import DEFAULT_LLM_BASE_URL, DEFAULT_LLM_MAX_TOKENS, DEFAULT_LLM_MODEL


admin_bp = Blueprint("admin", __name__)


def _ensure_secure_key_submission():
    api_key = (request.form.get("api_key") or "").strip()
    if not api_key:
        return
    forwarded_proto = (request.headers.get("X-Forwarded-Proto") or "").lower()
    host = (request.host or "").split(":", 1)[0].lower()
    is_local = host in {"localhost", "127.0.0.1"}
    if request.is_secure or forwarded_proto == "https" or is_local:
        return
    raise ValueError("API Key 提交必须通过 HTTPS 传输，生产环境请先启用 HTTPS 或反向代理加密。")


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
    active_llm_config = LLMConfigService.get_active_config()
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
            "llm_model": active_llm_config.model if active_llm_config else "未配置",
            "llm_base_url": active_llm_config.base_url if active_llm_config else "未配置",
            "llm_storage_mode": "仅数据库加密存储",
            "ai_pre_review_auto": "是" if current_app.config.get("AI_PRE_REVIEW_AUTO") else "否",
            "db_active_llm_config": active_llm_config.name if active_llm_config else "无",
            "jdy_enabled": "是" if current_app.config.get("JDY_ENABLED") else "否",
            "jdy_base_url": current_app.config.get("JDY_BASE_URL") or "未配置",
            "timeout": active_llm_config.timeout if active_llm_config else "-",
            "temperature": active_llm_config.temperature if active_llm_config and active_llm_config.temperature is not None else "-",
            "procurement_methods": PROCUREMENT_METHODS,
            "project_statuses": PROJECT_STATUSES,
            "risk_levels": RISK_LEVELS,
        },
    )


@admin_bp.route("/workflow-configs", methods=["GET", "POST"])
@login_required
@role_required("admin")
def workflow_configs():
    if request.method == "POST":
        procurement_type = request.form.get("procurement_type", "").strip()
        try:
            WorkflowConfigService.save_config(procurement_type, request.form, session.get("user_id"))
            flash("流程配置已保存。", "success")
            return redirect(url_for("admin.workflow_configs"))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template(
        "admin/workflow_configs.html",
        configs=WorkflowConfigService.list_configs(),
        procurement_type_labels=PROCUREMENT_TYPE_LABELS,
        review_role_order=REVIEW_ROLE_ORDER,
        role_labels=ROLE_LABELS,
        enabled_roles=WorkflowConfigService.load_enabled_roles,
        flow_nodes=WorkflowConfigService.build_flow_nodes,
    )


@admin_bp.route("/llm-configs")
@login_required
@role_required("admin")
def llm_configs():
    configs = LLMConfigService.list_configs().all()
    active_config = LLMConfigService.get_active_config()
    return render_template("admin/llm_config_list.html", configs=configs, active_config=active_config)


@admin_bp.route("/llm-configs/create", methods=["GET", "POST"])
@login_required
@role_required("admin")
def llm_config_create():
    if request.method == "POST":
        try:
            _ensure_secure_key_submission()
            config = LLMConfigService.create_config(request.form, session["user_id"])
            flash(f"大模型配置创建成功。当前保存的 Base URL 为：{config.base_url}", "success")
            return redirect(url_for("admin.llm_config_detail", config_id=config.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template(
        "admin/llm_config_form.html",
        config_item=None,
        default_base_url=DEFAULT_LLM_BASE_URL,
        default_model=DEFAULT_LLM_MODEL,
        default_max_tokens=DEFAULT_LLM_MAX_TOKENS,
    )


@admin_bp.route("/llm-configs/<int:config_id>")
@login_required
@role_required("admin")
def llm_config_detail(config_id):
    config_item = LLMConfigService.get_config(config_id)
    if not config_item:
        flash("大模型配置不存在。", "warning")
        return redirect(url_for("admin.llm_configs"))
    return render_template(
        "admin/llm_config_detail.html",
        config_item=config_item,
        default_max_tokens=DEFAULT_LLM_MAX_TOKENS,
    )


@admin_bp.route("/llm-configs/<int:config_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("admin")
def llm_config_edit(config_id):
    config_item = LLMConfigService.get_config(config_id)
    if not config_item:
        flash("大模型配置不存在。", "warning")
        return redirect(url_for("admin.llm_configs"))
    if request.method == "POST":
        try:
            _ensure_secure_key_submission()
            updated_config = LLMConfigService.update_config(config_id, request.form, session["user_id"])
            flash(f"大模型配置更新成功。当前保存的 Base URL 为：{updated_config.base_url}", "success")
            return redirect(url_for("admin.llm_configs"))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template(
        "admin/llm_config_form.html",
        config_item=config_item,
        default_base_url=DEFAULT_LLM_BASE_URL,
        default_model=DEFAULT_LLM_MODEL,
        default_max_tokens=DEFAULT_LLM_MAX_TOKENS,
    )


@admin_bp.route("/llm-configs/<int:config_id>/enable", methods=["POST"])
@login_required
@role_required("admin")
def llm_config_enable(config_id):
    try:
        LLMConfigService.enable_config(config_id, session["user_id"])
        flash("大模型配置已启用，其他配置已自动停用。", "success")
    except Exception as exc:  # noqa: BLE001
        flash(str(exc), "danger")
    return redirect(url_for("admin.llm_configs"))


@admin_bp.route("/llm-configs/<int:config_id>/disable", methods=["POST"])
@login_required
@role_required("admin")
def llm_config_disable(config_id):
    try:
        LLMConfigService.disable_config(config_id, session["user_id"])
        flash("大模型配置已停用，当前系统可能没有启用模型。", "warning")
    except Exception as exc:  # noqa: BLE001
        flash(str(exc), "danger")
    return redirect(url_for("admin.llm_configs"))


@admin_bp.route("/llm-configs/<int:config_id>/delete", methods=["POST"])
@login_required
@role_required("admin")
def llm_config_delete(config_id):
    try:
        LLMConfigService.delete_config(config_id, session["user_id"])
        flash("大模型配置已删除。", "success")
    except Exception as exc:  # noqa: BLE001
        flash(str(exc), "danger")
    return redirect(url_for("admin.llm_configs"))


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
    point_stats = ComplianceService.get_point_statistics()
    return render_template(
        "admin/compliance_list.html",
        points=points,
        filters=filters,
        dimensions=COMPLIANCE_DIMENSIONS,
        procurement_type_options=ComplianceService.get_procurement_type_options(),
        point_stats=point_stats,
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
        procurement_type_options=ComplianceService.get_procurement_type_options(),
        selected_procurement_types=[],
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
        procurement_type_options=ComplianceService.get_procurement_type_options(),
        selected_procurement_types=ComplianceService.get_selected_procurement_types(point.applicable_procurement_type),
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


@admin_bp.route("/compliance-points/repair", methods=["POST"])
@login_required
@role_required("admin")
def compliance_point_repair():
    result = ComplianceService.repair_legacy_points(auto_enable_when_all_disabled=True)
    message = (
        f"合规点数据修复完成：共 {result['total']} 条，修复 {result['changed']} 处，当前启用 {result['enabled_total']} 条。"
    )
    if result["procurement_mappings"]:
        mapping_text = "；".join(f"{src} -> {target}" for src, target in list(result["procurement_mappings"].items())[:6])
        message += f" 映射示例：{mapping_text}。"
    if result["unknown_procurement_total"]:
        message += f" 存在 {result['unknown_procurement_total']} 个无法识别的适用采购方式，请查看日志或修复脚本输出。"
    flash(message, "warning" if result["unknown_procurement_total"] else "success")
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
