from flask import Blueprint, render_template

from app.services.dashboard_service import DashboardService
from app.utils.auth import login_required


dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/dashboard")
@login_required
def index():
    stats = DashboardService.build_stats()
    return render_template("dashboard/index.html", stats=stats)
