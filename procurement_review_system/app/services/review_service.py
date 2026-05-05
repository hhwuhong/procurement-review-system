import json
from typing import Optional

from flask import current_app

from app.extensions import db
from app.models import (
    ComplianceReviewResult,
    ParsedDocument,
    Project,
    ProjectFile,
    ReviewBatch,
    ReviewIssue,
)
from app.services.annotation_service import AnnotationService
from app.services.comparison_service import compare_reviews
from app.services.compliance_service import ComplianceService
from app.services.file_service import FileService
from app.services.parser_service import DocumentParser
from app.services.procurement_review_service import ProcurementReviewService
from app.utils.constants import normalize_compliance_conclusion


class ReviewService:
    def __init__(self):
        self.parser = DocumentParser(current_app.config["DOCUMENT_MAX_TEXT_LENGTH"])
        self.procurement_review_service = ProcurementReviewService()

    def ensure_parsed(self, file_record: ProjectFile) -> ParsedDocument:
        if file_record.parsed_document and file_record.parsed_document.text_content:
            warnings = json.loads(file_record.parsed_document.warnings_json or "[]")
            if not any("截断" in str(item) for item in warnings):
                return file_record.parsed_document
        return self.parser.parse(file_record)

    def start_review(self, project: Project, user_id: int, review_type: str = "初审", source_batch_id: Optional[int] = None):
        current_file = FileService.get_current_main_file(project.id)
        if not current_file:
            raise ValueError("当前项目尚未上传主采购文件。")
        parsed = self.ensure_parsed(current_file)
        if not parsed.text_content:
            raise ValueError("解析文本为空，无法发起评审。")
        compliance_points = ComplianceService.get_applicable_points(project)

        batch = ReviewBatch(
            project_id=project.id,
            project_file_id=current_file.id,
            batch_no=self._build_batch_no(project.id, review_type),
            review_type=review_type,
            source_batch_id=source_batch_id,
            status="处理中",
            created_by=user_id,
        )
        db.session.add(batch)
        db.session.commit()

        try:
            result = self._invoke_review(
                project,
                parsed.text_content,
                compliance_points,
                review_type=review_type,
                file_name=current_file.original_filename,
            )
            self._persist_result(batch, parsed, result, compliance_points)
            batch.status = "成功"
            if review_type == "复审":
                previous = db.session.get(ReviewBatch, source_batch_id) if source_batch_id else None
                if previous:
                    compare_reviews(previous, batch)
            db.session.commit()
        except Exception as exc:  # noqa: BLE001
            batch.status = "失败"
            batch.error_message = str(exc)[:500]
            db.session.commit()
            raise
        return batch

    def _invoke_review(
        self,
        project: Project,
        text: str,
        compliance_points: list,
        *,
        review_type: str = "初审",
        file_name: str = "",
    ):
        return self.procurement_review_service.review_document(
            project,
            text,
            compliance_points,
            review_type=review_type,
            file_name=file_name,
        )

    def _persist_result(self, batch: ReviewBatch, parsed: ParsedDocument, result: dict, compliance_points: list):
        batch.summary = str(result.get("summary", "")).strip()
        batch.conclusion = str(result.get("summary", "")).strip()
        issues = result.get("issues", [])
        if not isinstance(issues, list):
            raise ValueError("模型返回的 issues 字段格式错误，必须为数组。")

        high = medium = low = 0
        for index, item in enumerate(issues, start=1):
            risk_level = str(item.get("risk_level", "中")).strip()
            if risk_level not in {"高", "中", "低"}:
                risk_level = "中"
            dimension = str(item.get("dimension", "通用")).strip()
            if dimension not in {"财务", "法规", "审计", "通用"}:
                dimension = "通用"
            location = AnnotationService.resolve_issue_location(parsed, item)
            issue = ReviewIssue(
                review_batch_id=batch.id,
                issue_no=f"{batch.batch_no}-{index:03d}",
                dimension=dimension,
                section=str(item.get("section", "")).strip(),
                source_text=str(item.get("source_text", "")).strip(),
                start_offset=location.get("start_offset"),
                end_offset=location.get("end_offset"),
                paragraph_index=location.get("paragraph_index"),
                page_no=location.get("page_no"),
                anchor_text=location.get("anchor_text"),
                highlight_color=location.get("highlight_color"),
                problem=str(item.get("problem", "")).strip(),
                risk_level=risk_level,
                basis=str(item.get("basis", "")).strip(),
                suggestion=str(item.get("suggestion", "")).strip(),
                required_fix=self._normalize_bool(item.get("required_fix", True)),
                confidence=self._normalize_confidence(item.get("confidence", 0)),
                comparison_status="待判定",
            )
            if risk_level == "高":
                high += 1
            elif risk_level == "中":
                medium += 1
            else:
                low += 1
            db.session.add(issue)
        batch.total_issues = len(issues)
        batch.high_risk_count = high
        batch.medium_risk_count = medium
        batch.low_risk_count = low

        self._persist_compliance_reviews(batch, result.get("compliance_reviews", []), compliance_points)

    def _build_batch_no(self, project_id: int, review_type: str) -> str:
        prefix = "FS" if review_type == "复审" else "CS"
        count = ReviewBatch.query.filter_by(project_id=project_id).count() + 1
        return f"{prefix}-{project_id:04d}-{count:02d}"

    @staticmethod
    def _normalize_bool(value):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        if isinstance(value, str):
            return value.strip().lower() in {"true", "1", "yes", "y", "是"}
        return bool(value)

    @staticmethod
    def _normalize_confidence(value):
        try:
            confidence = float(value)
        except (TypeError, ValueError):
            confidence = 0.0
        return max(0.0, min(1.0, confidence))

    @staticmethod
    def preview_parsed_document(file_record: ProjectFile):
        parsed = file_record.parsed_document
        if not parsed:
            return None
        return {
            "text": parsed.text_content,
            "sections": json.loads(parsed.sections_json or "[]"),
            "paragraphs": json.loads(parsed.paragraphs_json or "[]"),
            "html": parsed.display_html or "",
            "metadata": json.loads(parsed.metadata_json or "{}"),
            "warnings": json.loads(parsed.warnings_json or "[]"),
        }

    def _persist_compliance_reviews(self, batch: ReviewBatch, reviews, compliance_points: list):
        if not isinstance(reviews, list):
            reviews = []

        points_by_code = {point.point_code: point for point in compliance_points}
        review_map = {}
        for item in reviews:
            point_code = str(item.get("point_code", "")).strip()
            if point_code and point_code in points_by_code and point_code not in review_map:
                review_map[point_code] = item

        stats = {"符合要求": 0, "建议修改": 0, "需人工确认": 0, "建议补充": 0}
        for point in compliance_points:
            item = review_map.get(point.point_code, {})
            conclusion = normalize_compliance_conclusion(item.get("conclusion", "需人工确认"))
            risk_level = str(item.get("risk_level", point.risk_level_default or "中")).strip()
            if risk_level not in {"高", "中", "低"}:
                risk_level = point.risk_level_default or "中"

            result = ComplianceReviewResult(
                review_batch_id=batch.id,
                compliance_point_id=point.id,
                point_code=point.point_code,
                point_name=point.point_name,
                dimension=point.dimension,
                matched=self._normalize_bool(item.get("matched", False)),
                source_text=str(item.get("source_text", "")).strip(),
                conclusion=conclusion,
                problem=str(item.get("problem", "")).strip(),
                risk_level=risk_level,
                basis=str(item.get("basis", "")).strip(),
                suggestion=str(item.get("suggestion", "")).strip(),
                required_fix=self._normalize_bool(item.get("required_fix", point.required_fix_default)),
                confidence=self._normalize_confidence(item.get("confidence", 0)),
            )
            db.session.add(result)
            stats[conclusion] += 1

        batch.compliance_total_count = len(compliance_points)
        batch.compliance_pass_count = stats["符合要求"]
        batch.compliance_fail_count = stats["建议修改"]
        batch.compliance_doubt_count = stats["需人工确认"]
        batch.compliance_unmentioned_count = stats["建议补充"]
