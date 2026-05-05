from flask import Flask, redirect, render_template, session, url_for
from typing import Optional

from config import ConfigLoader
from app.extensions import db
from app.models import seed_default_roles
from app.routes import register_blueprints
from app.services.schema_service import SchemaService
from app.services.workflow_config_service import WorkflowConfigService
from app.utils.constants import COMPLIANCE_CONCLUSION_LABELS, ROLE_LABELS, WORKFLOW_STATUS_LABELS
from app.utils.display import get_role_label, get_roles_text
from app.utils.logging_utils import setup_logging
from app.utils.template_filters import register_template_filters


def create_app(config_path: Optional[str] = None) -> Flask:
    config_loader = ConfigLoader(config_path)
    app = Flask(
        __name__,
        instance_path=config_loader.as_flask_config()["INSTANCE_DIR"],
        instance_relative_config=True,
    )
    app.config.update(config_loader.as_flask_config())

    setup_logging(app)
    db.init_app(app)
    register_template_filters(app)
    register_blueprints(app)

    @app.context_processor
    def inject_display_utils():
        return {
            "role_name_map": ROLE_LABELS,
            "workflow_status_map": WORKFLOW_STATUS_LABELS,
            "compliance_conclusion_map": COMPLIANCE_CONCLUSION_LABELS,
            "display_role": get_role_label,
            "display_roles": get_roles_text,
        }

    with app.app_context():
        db.create_all()
        SchemaService.ensure_schema_updates()
        seed_default_roles()
        WorkflowConfigService.ensure_defaults()

    @app.route("/")
    def index():
        if session.get("user_id"):
            return redirect(url_for("dashboard.index"))
        return redirect(url_for("auth.login"))

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors/403.html"), 403

    return app
