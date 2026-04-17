from app.routes.admin import admin_bp
from app.routes.auth import auth_bp
from app.routes.dashboard import dashboard_bp
from app.routes.projects import project_bp
from app.routes.reviews import review_bp


def register_blueprints(app):
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(project_bp, url_prefix="/projects")
    app.register_blueprint(review_bp, url_prefix="/reviews")
    app.register_blueprint(admin_bp, url_prefix="/admin")
