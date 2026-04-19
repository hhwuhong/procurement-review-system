from __future__ import annotations

from flask import current_app

from app.extensions import db
from app.models import JdySyncLog


class JdySyncService:
    @staticmethod
    def is_enabled() -> bool:
        return bool(current_app.config.get("JDY_ENABLED", False))

    @staticmethod
    def fetch_projects():
        if not JdySyncService.is_enabled():
            return {"enabled": False, "message": "简道云接口暂未配置，当前仅支持手动录入和 Excel 导入", "items": []}
        return {"enabled": True, "message": "当前为占位实现，尚未接入真实接口", "items": []}

    @staticmethod
    def fetch_project_detail(_project_id: str):
        if not JdySyncService.is_enabled():
            return {"enabled": False, "message": "简道云接口暂未启用"}
        return {"enabled": True, "message": "当前为占位实现，尚未接入真实接口"}

    @staticmethod
    def sync_to_local(user=None):
        result = JdySyncService.fetch_projects()
        db.session.add(
            JdySyncLog(
                sync_type="projects",
                status="未启用" if not result["enabled"] else "占位成功",
                message=result["message"],
                request_summary="fetch_projects",
                response_summary=str(result["items"])[:500],
                triggered_by=getattr(user, "id", None),
            )
        )
        db.session.commit()
        return result
