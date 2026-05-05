from flask import Blueprint, g, render_template, request

from app.services.dashboard_service import DashboardService
from app.services.workflow_service import WorkflowService
from app.utils.auth import login_required
from app.utils.constants import PROCUREMENT_TYPE_LABELS, PROJECT_SOURCE_TYPES, WORKFLOW_STATUS_FILTER_LABELS


dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/dashboard")
@login_required
def index():
    filters = {
        "procurement_type": request.args.get("procurement_type", ""),
        "status": request.args.get("status", ""),
        "source_type": request.args.get("source_type", ""),
        "date_from": request.args.get("date_from", ""),
        "date_to": request.args.get("date_to", ""),
    }
    stats = DashboardService.build_stats(g.current_user, filters)
    return render_template(
        "dashboard/index.html",
        stats=stats,
        filters=filters,
        procurement_type_labels=PROCUREMENT_TYPE_LABELS,
        status_labels=WORKFLOW_STATUS_FILTER_LABELS,
        source_type_labels=PROJECT_SOURCE_TYPES,
    )


@dashboard_bp.route("/todos")
@login_required
def my_todos():
    todos = WorkflowService.get_user_todos(g.current_user)
    return render_template("projects/todos.html", todos=todos)
