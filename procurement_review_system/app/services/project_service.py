from datetime import datetime

from sqlalchemy import and_

from app.extensions import db
from app.models import Project


class ProjectService:
    @staticmethod
    def create_project(data: dict, user_id: int):
        project = Project(
            name=data["name"].strip(),
            project_code=data["project_code"].strip(),
            procurement_method=data["procurement_method"].strip(),
            project_category=data["project_category"].strip(),
            budget_amount=data.get("budget_amount") or 0,
            department=data["department"].strip(),
            operator_name=data["operator_name"].strip(),
            contact_phone=data.get("contact_phone", "").strip(),
            description=data.get("description", "").strip(),
            status=data.get("status", "草稿"),
            created_by=user_id,
        )
        db.session.add(project)
        db.session.commit()
        return project

    @staticmethod
    def update_project(project: Project, data: dict):
        project.name = data["name"].strip()
        project.project_code = data["project_code"].strip()
        project.procurement_method = data["procurement_method"].strip()
        project.project_category = data["project_category"].strip()
        project.budget_amount = data.get("budget_amount") or 0
        project.department = data["department"].strip()
        project.operator_name = data["operator_name"].strip()
        project.contact_phone = data.get("contact_phone", "").strip()
        project.description = data.get("description", "").strip()
        project.status = data.get("status", "草稿")
        db.session.commit()
        return project

    @staticmethod
    def query_projects(filters: dict, page: int = 1, per_page: int = 10):
        query = Project.query
        conditions = []
        if filters.get("keyword"):
            keyword = f"%{filters['keyword'].strip()}%"
            conditions.append((Project.name.ilike(keyword)) | (Project.project_code.ilike(keyword)))
        if filters.get("status"):
            conditions.append(Project.status == filters["status"])
        if filters.get("date_from"):
            conditions.append(Project.created_at >= datetime.strptime(filters["date_from"], "%Y-%m-%d"))
        if filters.get("date_to"):
            conditions.append(Project.created_at <= datetime.strptime(filters["date_to"], "%Y-%m-%d"))
        if conditions:
            query = query.filter(and_(*conditions))
        return query.order_by(Project.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
