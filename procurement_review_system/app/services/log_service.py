from flask import current_app, request

from app.extensions import db
from app.models import LLMCallLog, OperationLog


class LogService:
    """统一记录业务操作日志与模型调用日志。"""

    @staticmethod
    def record_operation(user=None, action_type="操作", module="系统", summary=""):
        log = OperationLog(
            user_id=getattr(user, "id", None),
            username=getattr(user, "username", None),
            action_type=action_type,
            module=module,
            summary=summary,
            ip_address=request.headers.get("X-Forwarded-For", request.remote_addr),
        )
        db.session.add(log)
        db.session.commit()
        current_app.logger.info("[%s][%s] %s", module, action_type, summary)

    @staticmethod
    def record_llm_call(model_name, request_summary, response_summary, success, duration_ms, error_message=None):
        log = LLMCallLog(
            model_name=model_name,
            request_summary=request_summary,
            response_summary=response_summary,
            success=success,
            duration_ms=duration_ms,
            error_message=error_message,
        )
        db.session.add(log)
        db.session.commit()
