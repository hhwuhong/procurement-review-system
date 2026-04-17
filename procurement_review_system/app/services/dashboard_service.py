from sqlalchemy import func

from app.models import Project, ReviewIssue


class DashboardService:
    @staticmethod
    def build_stats():
        total_projects = Project.query.count()
        reviewed_projects = Project.query.filter(Project.status.in_(["待整改", "待复审", "已完成", "已归档"])).count()
        pending_rectify = Project.query.filter_by(status="待整改").count()
        completed = Project.query.filter(Project.status.in_(["已完成", "已归档"])).count()
        total_issues = ReviewIssue.query.count()
        high_risk = ReviewIssue.query.filter_by(risk_level="高").count()

        dimension_rows = (
            ReviewIssue.query.with_entities(ReviewIssue.dimension, func.count(ReviewIssue.id))
            .group_by(ReviewIssue.dimension)
            .all()
        )
        status_rows = (
            Project.query.with_entities(Project.status, func.count(Project.id))
            .group_by(Project.status)
            .all()
        )
        return {
            "cards": {
                "total_projects": total_projects,
                "reviewed_projects": reviewed_projects,
                "pending_rectify": pending_rectify,
                "completed": completed,
                "total_issues": total_issues,
                "high_risk": high_risk,
            },
            "dimension_labels": [row[0] for row in dimension_rows],
            "dimension_values": [row[1] for row in dimension_rows],
            "status_labels": [row[0] for row in status_rows],
            "status_values": [row[1] for row in status_rows],
        }
