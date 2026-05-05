from __future__ import annotations

from typing import Optional

from sqlalchemy import func

from app.models import Project, ReviewAssignment, ReviewBatch, ReviewIssue
from app.services.project_service import ProjectService
from app.utils.constants import (
    PROCUREMENT_TYPE_LABELS,
    WORKFLOW_NODE_LABELS,
    WORKFLOW_STATUS_FILTER_LABELS,
    WORKFLOW_STATUS_LABELS,
    resolve_workflow_status_filter,
)


class DashboardService:
    COMPLETED_STATUSES = {"reviewed", "completed", "archived"}
    AI_REVIEWING_STATUSES = {"ai_pre_reviewing"}
    PENDING_STATUSES = {
        "pending_review",
        "ai_pre_review_failed",
        "pending_assignment",
        "waiting_revision",
        "waiting_audit_confirm",
        "waiting_admin_confirm",
        "rejected",
    }

    @staticmethod
    def build_stats(user=None, filters: Optional[dict] = None):
        filters = filters or {}
        query = ProjectService.base_query(user=user, include_deleted=False)

        if filters.get("procurement_type"):
            query = query.filter(Project.procurement_type == filters["procurement_type"])
        if filters.get("status"):
            status_values = resolve_workflow_status_filter(filters["status"])
            if status_values:
                query = query.filter(Project.current_status.in_(status_values))
        if filters.get("source_type"):
            query = query.filter(Project.source_type == filters["source_type"])
        if filters.get("date_from"):
            query = query.filter(func.date(Project.project_date) >= filters["date_from"])
        if filters.get("date_to"):
            query = query.filter(func.date(Project.project_date) <= filters["date_to"])

        all_projects = query.order_by(func.coalesce(Project.project_date, Project.created_at).desc()).all()

        total_projects = len(all_projects)
        completed_count = sum(1 for item in all_projects if item.current_status in DashboardService.COMPLETED_STATUSES)
        ai_reviewing_count = sum(1 for item in all_projects if item.current_status in DashboardService.AI_REVIEWING_STATUSES)
        pending_count = sum(1 for item in all_projects if item.current_status in DashboardService.PENDING_STATUSES)
        in_progress_count = sum(
            1
            for item in all_projects
            if item.current_status not in DashboardService.COMPLETED_STATUSES and item.current_status != "draft"
        )

        visible_project_ids = [item.id for item in all_projects]
        high_risk_project_ids = set()
        if visible_project_ids:
            high_risk_rows = (
                ReviewBatch.query.with_entities(ReviewBatch.project_id)
                .filter(ReviewBatch.project_id.in_(visible_project_ids), ReviewBatch.high_risk_count > 0)
                .distinct()
                .all()
            )
            high_risk_project_ids = {row[0] for row in high_risk_rows}

        procurement_cards = {key: sum(1 for item in all_projects if item.procurement_type == key) for key in PROCUREMENT_TYPE_LABELS}

        status_breakdown = {}
        for procurement_type in PROCUREMENT_TYPE_LABELS:
            status_breakdown[procurement_type] = {}
            for status_key in WORKFLOW_STATUS_FILTER_LABELS:
                status_values = resolve_workflow_status_filter(status_key)
                status_breakdown[procurement_type][status_key] = sum(
                    1
                    for item in all_projects
                    if item.procurement_type == procurement_type and item.current_status in status_values
                )

        type_summaries = {}
        for key, label in PROCUREMENT_TYPE_LABELS.items():
            projects = [item for item in all_projects if item.procurement_type == key]
            type_total = len(projects)
            type_completed = sum(1 for item in projects if item.current_status in DashboardService.COMPLETED_STATUSES)
            type_pending = sum(1 for item in projects if item.current_status in DashboardService.PENDING_STATUSES)
            type_in_progress = sum(
                1
                for item in projects
                if item.current_status not in DashboardService.COMPLETED_STATUSES and item.current_status != "draft"
            )
            type_summaries[key] = {
                "key": key,
                "label": label,
                "total": type_total,
                "in_progress": type_in_progress,
                "completed": type_completed,
                "pending": type_pending,
                "completion_rate": DashboardService._percent(type_completed, type_total),
                "share": DashboardService._percent(type_total, total_projects),
                "recent": projects[:5],
            }

        grouped_projects = {key: [item for item in all_projects if item.procurement_type == key][:10] for key in PROCUREMENT_TYPE_LABELS}

        issue_query = ReviewIssue.query
        if visible_project_ids:
            issue_query = (
                issue_query.join(ReviewBatch, ReviewIssue.review_batch_id == ReviewBatch.id)
                .join(Project, ReviewBatch.project_id == Project.id)
                .filter(Project.id.in_(visible_project_ids))
            )
        else:
            issue_query = issue_query.filter(False)

        dimension_rows = (
            issue_query.with_entities(ReviewIssue.dimension, func.count(ReviewIssue.id))
            .group_by(ReviewIssue.dimension)
            .all()
        )
        status_rows = []
        for status_key, label in WORKFLOW_STATUS_FILTER_LABELS.items():
            status_values = resolve_workflow_status_filter(status_key)
            count = sum(1 for item in all_projects if item.current_status in status_values)
            if count:
                status_rows.append(
                    {
                        "key": status_key,
                        "label": label,
                        "count": count,
                        "percent": DashboardService._percent(count, total_projects),
                    }
                )
        status_rows = status_rows[:8]

        type_compare = [
            {
                "key": key,
                "label": value["label"],
                "total": value["total"],
                "completion_rate": value["completion_rate"],
                "share": value["share"],
            }
            for key, value in type_summaries.items()
        ]

        pending_projects = [item for item in all_projects if item.current_status in DashboardService.PENDING_STATUSES][:8]
        my_projects = DashboardService._build_my_projects(user, all_projects)
        table_projects = {
            "recent": all_projects[:8],
            "pending": pending_projects,
            "mine": my_projects[:8],
        }

        return {
            "cards": procurement_cards,
            "overview": {
                "total": total_projects,
                "in_progress": in_progress_count,
                "completed": completed_count,
                "pending": pending_count,
                "ai_reviewing": ai_reviewing_count,
                "high_risk": len(high_risk_project_ids),
                "completion_rate": DashboardService._percent(completed_count, total_projects),
            },
            "type_summaries": type_summaries,
            "status_breakdown": status_breakdown,
            "grouped_projects": grouped_projects,
            "status_rows": status_rows,
            "type_compare": type_compare,
            "table_projects": table_projects,
            "dimension_labels": [row[0] for row in dimension_rows],
            "dimension_values": [row[1] for row in dimension_rows],
            "total_projects": total_projects,
        }

    @staticmethod
    def project_to_row(project: Project) -> dict:
        return {
            "id": project.id,
            "project_code": project.project_code,
            "display_name": project.display_name,
            "procurement_type": project.procurement_type,
            "procurement_type_label": PROCUREMENT_TYPE_LABELS.get(project.procurement_type, project.procurement_type),
            "owner": project.applicant or project.operator_name or "-",
            "project_date": project.project_date.strftime("%Y-%m-%d %H:%M") if project.project_date else "-",
            "status": WORKFLOW_STATUS_LABELS.get(project.current_status, project.status),
            "current_node": project.current_node or WORKFLOW_NODE_LABELS.get(project.current_status, "-"),
        }

    @staticmethod
    def _build_my_projects(user, all_projects: list[Project]) -> list[Project]:
        if not user:
            return all_projects[:8]
        owned = [item for item in all_projects if item.created_by == user.id or item.revision_assignee_id == user.id]
        if owned:
            return owned
        assigned_project_ids = [
            row[0]
            for row in ReviewAssignment.query.with_entities(ReviewAssignment.project_id)
            .filter(ReviewAssignment.reviewer_id == user.id)
            .distinct()
            .all()
        ]
        if assigned_project_ids:
            assigned_set = set(assigned_project_ids)
            return [item for item in all_projects if item.id in assigned_set]
        return all_projects[:8]

    @staticmethod
    def _percent(part: int, total: int) -> int:
        if not total:
            return 0
        return round(part / total * 100)
