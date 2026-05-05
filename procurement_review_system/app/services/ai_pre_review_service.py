from __future__ import annotations
from pathlib import Path
import re

from flask import current_app

from app.extensions import db
from app.models import AiPreReview, AiPreReviewItem, CompliancePoint, ParsedDocument, Project, ProjectFile
from app.services.annotation_service import AnnotationService
from app.services.compliance_service import ComplianceService
from app.services.file_service import FileService
from app.services.llm_client import LLMClient
from app.services.parser_service import DocumentParser
from app.services.workflow_service import WorkflowService
from app.utils.constants import HIGHLIGHT_COLOR_MAP, normalize_compliance_conclusion


class AiPreReviewService:
    NO_COMPLIANCE_POINTS_MESSAGE = "没有配置合规点"
    NO_APPLICABLE_COMPLIANCE_POINTS_MESSAGE = "当前项目未匹配到适用合规点"

    def __init__(self):
        self.parser = DocumentParser(current_app.config["DOCUMENT_MAX_TEXT_LENGTH"])
        self.llm_client = LLMClient()
        prompt_dir = Path(current_app.root_path) / "prompts"
        self.system_prompt = (prompt_dir / "pre_review_system_prompt.txt").read_text(encoding="utf-8")
        self.user_prompt_tpl = (prompt_dir / "pre_review_user_prompt.txt").read_text(encoding="utf-8")

    def ensure_parsed(self, file_record: ProjectFile) -> ParsedDocument:
        if file_record.parsed_document and file_record.parsed_document.text_content:
            return file_record.parsed_document
        return self.parser.parse(file_record)

    def run_pre_review(self, project: Project, user_id: int):
        current_file, parsed, diagnostics, compliance_points, prompt_text = self._prepare_review_context(project)
        pre_review = self._create_pre_review(project, current_file, user_id)
        WorkflowService.start_ai_pre_review(project, user_id)
        try:
            result = self._invoke_pre_review(project, prompt_text, compliance_points)
            result = self._complete_compliance_reviews(result, compliance_points)
            self._persist_result(pre_review, parsed, result, compliance_points)
            pre_review.status = "成功"
            WorkflowService.complete_ai_pre_review(project, user_id, "AI 初步评审完成")
            db.session.commit()
        except Exception as exc:  # noqa: BLE001
            pre_review.status = "失败"
            pre_review.error_message = str(exc)[:500]
            WorkflowService.fail_ai_pre_review(project, user_id, str(exc))
            db.session.commit()
            raise
        return pre_review

    def stream_pre_review(self, project: Project, user_id: int):
        try:
            yield self._build_event("status", "正在检查主采购文件。")
            current_file, parsed, diagnostics, compliance_points, prompt_text = self._prepare_review_context(project)
            truncation_note = "，已自动压缩长文本以降低超时风险" if len(prompt_text) < len(parsed.text_content or "") else ""
            yield self._build_event(
                "status",
                f"文本解析完成，可用文本 {len(prompt_text)} 字；命中 {len(compliance_points)} 条合规点{truncation_note}。",
            )
            pre_review = self._create_pre_review(project, current_file, user_id)
            WorkflowService.start_ai_pre_review(project, user_id)
            yield self._build_event("status", f"开始调用模型 {pre_review.llm_model}。")
            result = yield from self._invoke_pre_review_stream(project, prompt_text, compliance_points)
            result = self._complete_compliance_reviews(result, compliance_points)
            yield self._build_event("status", "模型输出完成，正在写入评审结果。")
            self._persist_result(pre_review, parsed, result, compliance_points)
            pre_review.status = "成功"
            WorkflowService.complete_ai_pre_review(project, user_id, "AI 初步评审完成")
            db.session.commit()
            yield self._build_event(
                "completed",
                pre_review.summary or "AI 初步评审完成。",
                pre_review_id=pre_review.id,
            )
        except Exception as exc:  # noqa: BLE001
            if "pre_review" in locals():
                pre_review.status = "失败"
                pre_review.error_message = str(exc)[:500]
                WorkflowService.fail_ai_pre_review(project, user_id, str(exc))
                db.session.commit()
            yield self._build_event("error", str(exc))

    def _invoke_pre_review(self, project: Project, text: str, compliance_points: list[CompliancePoint]):
        user_prompt = self.user_prompt_tpl.format(
            project_name=project.display_name,
            project_code=project.project_code,
            procurement_method=project.procurement_method,
            procurement_type=project.procurement_type,
            project_category=project.project_category,
            department=project.department,
            compliance_points_block=self._build_compliance_points_block(compliance_points),
            document_text=text,
        )
        return self.llm_client.review_text(self.system_prompt, user_prompt, request_mode="AI初步评审")

    def _invoke_pre_review_stream(self, project: Project, text: str, compliance_points: list[CompliancePoint]):
        user_prompt = self.user_prompt_tpl.format(
            project_name=project.display_name,
            project_code=project.project_code,
            procurement_method=project.procurement_method,
            procurement_type=project.procurement_type,
            project_category=project.project_category,
            department=project.department,
            compliance_points_block=self._build_compliance_points_block(compliance_points),
            document_text=text,
        )
        stream = self.llm_client.review_text_stream(self.system_prompt, user_prompt, request_mode="AI初步评审")
        while True:
            try:
                chunk = next(stream)
            except StopIteration as stop:
                return stop.value
            yield self._build_event("delta", chunk)

    def _persist_result(self, pre_review: AiPreReview, parsed: ParsedDocument, result: dict, compliance_points: list[CompliancePoint]):
        pre_review.summary = str(result.get("summary", "")).strip()
        pre_review.overall_risk_level = self._normalize_risk(result.get("overall_risk_level", "中"))
        pre_review.ai_suggestion = str(result.get("ai_suggestion", "")).strip()
        pre_review.finished_at = db.func.now()

        points_by_code = {point.point_code: point for point in compliance_points}
        review_groups = {
            "财务": result.get("finance_pre_reviews", []),
            "法规": result.get("legal_pre_reviews", []),
            "审计": result.get("audit_pre_reviews", []),
        }
        for dimension, items in review_groups.items():
            if not isinstance(items, list):
                continue
            for item in items:
                self._add_issue_item(pre_review, parsed, item, dimension, points_by_code)

        compliance_reviews = result.get("compliance_reviews", [])
        if isinstance(compliance_reviews, list):
            for item in compliance_reviews:
                self._add_compliance_item(pre_review, item, points_by_code)

    def get_latest_pre_review(self, project_id: int, only_success: bool = False):
        query = AiPreReview.query.filter_by(project_id=project_id).order_by(AiPreReview.created_at.desc(), AiPreReview.id.desc())
        if only_success:
            query = query.filter_by(status="成功")
        return query.first()

    def build_result_context(self, pre_review: AiPreReview):
        issue_items = [item for item in pre_review.items if item.item_type == "issue"]
        compliance_items = [item for item in pre_review.items if item.item_type == "compliance"]
        issue_stats = {
            "total": len(issue_items),
            "high": sum(1 for item in issue_items if item.risk_level == "高"),
            "finance": sum(1 for item in issue_items if item.dimension == "财务"),
            "legal": sum(1 for item in issue_items if item.dimension == "法规"),
            "audit": sum(1 for item in issue_items if item.dimension == "审计"),
        }
        compliance_stats = {
            "total": len(compliance_items),
            "pass": sum(1 for item in compliance_items if normalize_compliance_conclusion(item.conclusion) == "符合要求"),
            "fail": sum(1 for item in compliance_items if normalize_compliance_conclusion(item.conclusion) == "建议修改"),
            "doubt": sum(1 for item in compliance_items if normalize_compliance_conclusion(item.conclusion) == "需人工确认"),
            "unmentioned": sum(1 for item in compliance_items if normalize_compliance_conclusion(item.conclusion) == "建议补充"),
        }
        grouped_items = {
            "财务": [item for item in issue_items if item.dimension == "财务"],
            "法规": [item for item in issue_items if item.dimension == "法规"],
            "审计": [item for item in issue_items if item.dimension == "审计"],
        }
        compliance_grouped = {
            "财务": [item for item in compliance_items if item.dimension == "财务"],
            "法规": [item for item in compliance_items if item.dimension == "法规"],
            "审计": [item for item in compliance_items if item.dimension == "审计"],
        }
        return {
            "issue_stats": issue_stats,
            "compliance_stats": compliance_stats,
            "grouped_items": grouped_items,
            "compliance_grouped": compliance_grouped,
        }

    def build_highlight_view(self, pre_review: AiPreReview, dimension: str = ""):
        parsed = pre_review.file.parsed_document
        items = [item for item in pre_review.items if item.item_type == "issue"]
        if dimension:
            items = [item for item in items if item.dimension == dimension]
        return AnnotationService.build_highlight_view(parsed, items)

    def get_dimension_items(self, pre_review: AiPreReview, dimension: str):
        return [item for item in pre_review.items if item.item_type == "issue" and item.dimension == dimension]

    def get_dimension_compliance(self, pre_review: AiPreReview, dimension: str):
        return [item for item in pre_review.items if item.item_type == "compliance" and item.dimension == dimension]

    def _add_issue_item(self, pre_review: AiPreReview, parsed: ParsedDocument, item: dict, dimension: str, points_by_code: dict):
        payload = dict(item)
        payload["dimension"] = dimension
        location = AnnotationService.resolve_issue_location(parsed, payload)
        point = points_by_code.get(str(item.get("point_code", "")).strip())
        db.session.add(
            AiPreReviewItem(
                pre_review_id=pre_review.id,
                compliance_point_id=point.id if point else None,
                item_type="issue",
                point_code=str(item.get("point_code", "")).strip(),
                point_name=str(item.get("point_name", "")).strip(),
                dimension=dimension,
                section=str(item.get("section", "")).strip(),
                source_text=str(item.get("source_text", "")).strip(),
                problem=str(item.get("problem", "")).strip(),
                risk_level=self._normalize_risk(item.get("risk_level", "中")),
                basis=str(item.get("basis", "")).strip(),
                suggestion=str(item.get("suggestion", "")).strip(),
                required_fix=self._normalize_bool(item.get("required_fix", True)),
                confidence=self._normalize_confidence(item.get("confidence", 0)),
                start_offset=item.get("start_offset") or location.get("start_offset"),
                end_offset=item.get("end_offset") or location.get("end_offset"),
                paragraph_index=item.get("paragraph_index") or location.get("paragraph_index"),
                page_no=item.get("page_no") or location.get("page_no"),
                anchor_text=str(item.get("anchor_text", "")).strip() or location.get("anchor_text"),
                highlight_color=str(item.get("highlight_color", "")).strip() or location.get("highlight_color"),
                conclusion=str(item.get("conclusion", "预审建议")).strip() or "预审建议",
                matched=True,
            )
        )

    def _add_compliance_item(self, pre_review: AiPreReview, item: dict, points_by_code: dict):
        point = points_by_code.get(str(item.get("point_code", "")).strip())
        dimension = str(item.get("dimension", "")).strip() or (point.dimension if point else "法规")
        db.session.add(
            AiPreReviewItem(
                pre_review_id=pre_review.id,
                compliance_point_id=point.id if point else None,
                item_type="compliance",
                point_code=str(item.get("point_code", "")).strip(),
                point_name=str(item.get("point_name", "")).strip(),
                dimension=dimension,
                section=str(item.get("section", "")).strip(),
                source_text=str(item.get("source_text", "")).strip(),
                problem=str(item.get("problem", "")).strip(),
                risk_level=self._normalize_risk(item.get("risk_level", point.risk_level_default if point else "中")),
                basis=str(item.get("basis", "")).strip(),
                suggestion=str(item.get("suggestion", "")).strip(),
                required_fix=self._normalize_bool(item.get("required_fix", point.required_fix_default if point else False)),
                confidence=self._normalize_confidence(item.get("confidence", 0)),
                anchor_text=str(item.get("anchor_text", "")).strip(),
                highlight_color=HIGHLIGHT_COLOR_MAP.get(dimension, HIGHLIGHT_COLOR_MAP["通用"]),
                conclusion=normalize_compliance_conclusion(item.get("conclusion", "需人工确认")),
                matched=self._normalize_bool(item.get("matched", False)),
            )
        )

    def _prepare_review_context(self, project: Project):
        current_file = FileService.get_current_main_file(project.id)
        if not current_file:
            raise ValueError("当前项目尚未上传主采购文件，无法执行 AI 初步评审。")
        parsed = self.ensure_parsed(current_file)
        if not parsed.text_content:
            raise ValueError("采购文件解析结果为空，无法执行 AI 初步评审。")

        diagnostics = ComplianceService.build_project_match_diagnostics(project)
        compliance_points = diagnostics["matched_points"]
        if not compliance_points:
            message = (
                self.NO_COMPLIANCE_POINTS_MESSAGE
                if diagnostics["enabled_total"] == 0
                else self.NO_APPLICABLE_COMPLIANCE_POINTS_MESSAGE
            )
            current_app.logger.warning(
                "[AI初审] 项目 %s（%s）未进入 AI 初步评审：%s，enabled_total=%s，matched_total=%s，matched_codes=%s",
                project.display_name,
                project.project_code,
                message,
                diagnostics["enabled_total"],
                diagnostics["matched_total"],
                diagnostics["matched_codes"],
            )
            raise ValueError(message)

        prompt_text = self._build_prompt_document_text(parsed.text_content)
        return current_file, parsed, diagnostics, compliance_points, prompt_text

    def _create_pre_review(self, project: Project, current_file: ProjectFile, user_id: int):
        pre_review = AiPreReview(
            project_id=project.id,
            file_id=current_file.id,
            status="处理中",
            llm_model=self.llm_client.model or "mock-pre-review-model",
            created_by=user_id,
        )
        db.session.add(pre_review)
        db.session.commit()
        return pre_review

    @staticmethod
    def _normalize_bool(value):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        return str(value).strip().lower() in {"1", "true", "yes", "y", "是"}

    @staticmethod
    def _normalize_confidence(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = 0.0
        return max(0.0, min(1.0, number))

    @staticmethod
    def _normalize_risk(value):
        risk = str(value or "中").strip()
        return risk if risk in {"高", "中", "低"} else "中"

    @staticmethod
    def _build_compliance_points_block(compliance_points: list[CompliancePoint]) -> str:
        if not compliance_points:
            return AiPreReviewService.NO_COMPLIANCE_POINTS_MESSAGE
        blocks = []
        for index, point in enumerate(compliance_points, start=1):
            blocks.append(
                "\n".join(
                    [
                        f"{index}. 编码：{point.point_code}",
                        f"   名称：{point.point_name}",
                        f"   维度：{point.dimension}",
                        f"   检查内容：{point.check_content}",
                        f"   审查关注点：{point.review_focus or '无'}",
                        f"   依据：{point.basis_reference or '依据不足，建议人工确认'}",
                        f"   提示：{point.prompt_hint or '无'}",
                        f"   默认必须整改：{'是' if point.required_fix_default else '否'}",
                    ]
                )
            )
        return "\n\n".join(blocks)

    @staticmethod
    def _build_event(event_type: str, message: str, **extra):
        payload = {"event": event_type, "message": message}
        payload.update(extra)
        return payload

    def _build_prompt_document_text(self, text: str) -> str:
        normalized = re.sub(r"\n{3,}", "\n\n", str(text or "")).strip()
        max_length = int(current_app.config.get("AI_PRE_REVIEW_MAX_TEXT_LENGTH", 6000) or 6000)
        if len(normalized) <= max_length:
            return normalized
        marker = f"\n\n[中间内容已截断，原文共 {len(normalized)} 字，系统保留首尾关键信息用于预审]\n\n"
        if max_length <= len(marker) + 100:
            compact_marker = f"...[内容已截断，原文共 {len(normalized)} 字]..."
            compact_budget = max(max_length - len(compact_marker), 20)
            head_length = max(int(compact_budget * 0.7), 10)
            tail_length = max(compact_budget - head_length, 10)
            return f"{normalized[:head_length]}{compact_marker}{normalized[-tail_length:]}"
        budget = max(max_length - len(marker), 200)
        head_length = max(int(budget * 0.65), 120)
        tail_length = max(budget - head_length, 80)
        head_text = normalized[:head_length].rstrip()
        tail_text = normalized[-tail_length:].lstrip()
        return f"{head_text}{marker}{tail_text}".strip()

    def _complete_compliance_reviews(self, result: dict, compliance_points: list[CompliancePoint]) -> dict:
        payload = dict(result or {})
        existing_reviews = payload.get("compliance_reviews", [])
        if not isinstance(existing_reviews, list):
            existing_reviews = []

        existing_codes = {
            str(item.get("point_code", "")).strip()
            for item in existing_reviews
            if isinstance(item, dict) and str(item.get("point_code", "")).strip()
        }
        for point in compliance_points:
            if point.point_code in existing_codes:
                continue
            existing_reviews.append(
                {
                    "point_code": point.point_code,
                    "point_name": point.point_name,
                    "dimension": point.dimension,
                    "matched": False,
                    "source_text": "",
                    "conclusion": "需人工确认",
                    "problem": "模型未返回该合规点结论，系统已自动补齐为需人工确认。",
                    "risk_level": point.risk_level_default,
                    "basis": point.basis_reference or "依据不足，建议人工确认",
                    "suggestion": point.prompt_hint or "建议人工核查该合规点是否已在文件中体现。",
                    "required_fix": False,
                    "confidence": 0.0,
                }
            )
        payload["compliance_reviews"] = existing_reviews
        return payload
