from __future__ import annotations

from app.extensions import db
from app.models import Project, ProjectImportLog, User
from app.services.excel_import_service import ExcelImportService
from app.services.project_service import ProjectService
from app.services.workflow_service import WorkflowService


class ProjectImportService:
    @staticmethod
    def import_excel(file_storage, procurement_type: str, user: User) -> ProjectImportLog:
        rows = ExcelImportService.parse_workbook(file_storage, procurement_type)
        errors = []
        imported_projects = []

        for item in rows:
            try:
                exists = Project.query.filter_by(
                    project_code=item["project_code"],
                    procurement_type=procurement_type,
                    is_deleted=False,
                ).first()
                if exists:
                    raise ValueError(f"项目编号 {item['project_code']} 已存在")
                project = ProjectService.create_project(item, user.id, source_type="excel", auto_commit=False)
                WorkflowService._add_log(project, None, project.current_status, "Excel 导入创建项目", user, "")  # noqa: SLF001
                imported_projects.append(project)
                db.session.commit()
            except Exception as exc:  # noqa: BLE001
                db.session.rollback()
                errors.append(
                    {
                        "row_no": item.get("row_no"),
                        "project_code": item.get("project_code"),
                        "reason": str(exc),
                    }
                )

        log = ProjectImportLog(
            source_type="excel",
            procurement_type=procurement_type,
            file_name=getattr(file_storage, "filename", ""),
            import_status="部分成功" if errors and imported_projects else ("失败" if errors else "成功"),
            total_count=len(rows),
            success_count=len(imported_projects),
            fail_count=len(errors),
            error_details=ExcelImportService.dump_error_details(errors) if errors else "",
            raw_payload=ExcelImportService.dump_json_payload(rows[:20]),
            imported_by=user.id,
            project_id=imported_projects[0].id if len(imported_projects) == 1 else None,
        )
        db.session.add(log)
        db.session.commit()
        return log
