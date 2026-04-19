from __future__ import annotations

from typing import Optional

from sqlalchemy import func

from app.models import Project, ReviewBatch, ReviewIssue
from app.services.project_service import ProjectService
from app.utils.constants import PROCUREMENT_TYPE_LABELS, WORKFLOW_STATUS_LABELS


class DashboardService:
    @staticmethod
    def build_stats(user=None, filters: Optional[dict] = None):
        filters = filters or {}
        query = ProjectService.base_query(user=user, include_deleted=False)

        if filters.get("procurement_type"):
            query = query.filter(Project.procurement_type == filters["procurement_type"])
        if filters.get("status"):
            query = query.filter(Project.current_status == filters["status"])
        if filters.get("source_type"):
            query = query.filter(Project.source_type == filters["source_type"])
        if filters.get("date_from"):
            query = query.filter(func.date(Project.project_date) >= filters["date_from"])
        if filters.get("date_to"):
            query = query.filter(func.date(Project.project_date) <= filters["date_to"])

        all_projects = query.order_by(func.coalesce(Project.project_date, Project.created_at).desc()).all()

        procurement_cards = {
            key: sum(1 for item in all_projects if item.procurement_type == key)
            for key in PROCUREMENT_TYPE_LABELS
        }

        status_breakdown = {}
        for procurement_type in PROCUREMENT_TYPE_LABELS:
            status_breakdown[procurement_type] = {
                status_key: sum(
                    1
                    for item in all_projects
                    if item.procurement_type == procurement_type and item.current_status == status_key
                )
                for status_key in WORKFLOW_STATUS_LABELS
            }

        grouped_projects = {
            key: [item for item in all_projects if item.procurement_type == key][:10]
            for key in PROCUREMENT_TYPE_LABELS
        }

        visible_project_ids = [item.id for item in all_projects]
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
        return {
            "cards": procurement_cards,
            "status_breakdown": status_breakdown,
            "grouped_projects": grouped_projects,
            "dimension_labels": [row[0] for row in dimension_rows],
            "dimension_values": [row[1] for row in dimension_rows],
            "total_projects": len(all_projects),
        }
