from flask import current_app, has_request_context, request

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
            ip_address=request.headers.get("X-Forwarded-For", request.remote_addr) if has_request_context() else None,
        )
        db.session.add(log)
        db.session.commit()
        current_app.logger.info("[%s][%s] %s", module, action_type, summary)

    @staticmethod
    def record_llm_call(
        model_name,
        request_summary,
        response_summary,
        success,
        duration_ms,
        error_message=None,
        *,
        base_url="",
        request_url="",
        config_source="",
        config_name="",
        request_mode="",
        max_tokens=None,
        timeout=None,
        api_key_summary="",
    ):
        summary_prefix = (
            f"[source={config_source or '-'}]"
            f"[config={config_name or '-'}]"
            f"[mode={request_mode or '-'}]"
            f"[base_url={base_url or '-'}]"
            f"[request_url={request_url or '-'}]"
            f"[max_tokens={max_tokens if max_tokens is not None else '-'}]"
            f"[timeout={timeout if timeout is not None else '-'}]"
            f"[key={api_key_summary or '-'}]"
        )
        log = LLMCallLog(
            model_name=model_name,
            request_summary=f"{summary_prefix} {request_summary}",
            response_summary=response_summary,
            success=success,
            duration_ms=duration_ms,
            error_message=error_message,
        )
        db.session.add(log)
        db.session.commit()
        current_app.logger.info(
            "[LLM调用日志] model=%s mode=%s success=%s duration_ms=%s base_url=%s request_url=%s max_tokens=%s timeout=%s key=%s error=%s",
            model_name,
            request_mode or "-",
            success,
            duration_ms,
            base_url or "-",
            request_url or "-",
            max_tokens if max_tokens is not None else "-",
            timeout if timeout is not None else "-",
            api_key_summary or "-",
            error_message or "-",
        )

    @staticmethod
    def record_alert(module="监控告警", level="ERROR", summary=""):
        log = OperationLog(
            user_id=None,
            username="system",
            action_type=level,
            module=module,
            summary=(summary or "")[:255],
            ip_address=request.headers.get("X-Forwarded-For", request.remote_addr) if has_request_context() else None,
        )
        db.session.add(log)
        db.session.commit()
        current_app.logger.error("[%s][%s] %s", module, level, summary)
