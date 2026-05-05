from __future__ import annotations

from app.models import AiPreReview, AiPreReviewItem, Project
from app.services.annotation_service import AnnotationService


class ProfessionalReviewService:
    """专业评审页辅助信息生成。"""

    @staticmethod
    def build_review_draft(pre_review: AiPreReview | None, dimension: str) -> dict:
        if not pre_review:
            return {
                "conclusion": "",
                "final_risk_level": "",
                "problem_description": "",
                "suggestion": "",
                "reviewer_comment": "",
                "ai_summary": "",
                "item_drafts": {},
            }

        issue_items = [
            item
            for item in pre_review.items
            if item.item_type == "issue" and item.dimension == dimension
        ]
        required_count = sum(1 for item in issue_items if item.required_fix)
        risk_level = "中" if issue_items else "低"

        if issue_items:
            conclusion = "修改后通过" if required_count else "同意"
            problem_lines = []
            suggestion_lines = []
            for index, item in enumerate(issue_items[:8], start=1):
                title = item.point_name or item.point_code or item.section or f"{dimension}问题{index}"
                source = item.source_text or item.section or "未定位原文段落"
                problem_lines.append(f"{index}. 对应合规点：{title}\n需修改段落：{source}\n确认意见：{item.problem or '需结合采购文件原文进一步核实。'}")
                suggestion_lines.append(f"{index}. {item.suggestion or '建议结合 AI 初审意见和文件原文完善相关条款。'}")
            problem_description = "\n".join(problem_lines)
            suggestion = "\n".join(suggestion_lines)
        else:
            conclusion = "同意"
            problem_description = f"经 AI 初步评审，暂未发现{dimension}维度需要重点整改的问题。"
            suggestion = "建议按现有采购文件继续办理，人工复核如发现新增问题可补充修改意见。"

        ai_summary = (
            f"AI 初步评审摘要：{pre_review.summary or '暂无摘要'}\n"
            f"{dimension}维度共识别 {len(issue_items)} 条需修改内容。"
        )
        item_drafts = {
            item.id: {
                "decision": "确认",
                "problem": item.problem or "",
                "basis": item.basis or "",
                "suggestion": item.suggestion or "",
                "risk_level": item.risk_level or "",
                "required_fix": item.required_fix,
            }
            for item in issue_items
        }
        return {
            "conclusion": conclusion,
            "final_risk_level": risk_level,
            "problem_description": problem_description,
            "suggestion": suggestion,
            "reviewer_comment": "以上内容由 AI 初步评审意见自动生成，请专业评审员结合采购文件原文复核后修改确认。",
            "ai_summary": ai_summary,
            "item_drafts": item_drafts,
        }

    @staticmethod
    def find_approved_clause_references(project: Project, ai_items: list[AiPreReviewItem], limit_per_item: int = 2) -> dict[int, list[dict]]:
        if not ai_items:
            return {}

        references = {item.id: [] for item in ai_items}
        approved_projects = (
            Project.query.filter(
                Project.is_deleted.is_(False),
                Project.id != project.id,
                Project.current_status.in_(["completed", "reviewed", "archived"]),
            )
            .order_by(Project.project_date.desc(), Project.created_at.desc())
            .limit(30)
            .all()
        )

        for approved_project in approved_projects:
            current_files = [
                file
                for file in approved_project.files
                if file.is_current and not file.is_deleted and file.parsed_document
            ]
            for file_record in current_files:
                paragraphs = AnnotationService.load_paragraphs(file_record.parsed_document)
                if not paragraphs:
                    continue
                for item in ai_items:
                    if len(references[item.id]) >= limit_per_item:
                        continue
                    matched = ProfessionalReviewService._find_reference_paragraph(item, paragraphs)
                    if not matched:
                        continue
                    references[item.id].append(
                        {
                            "project_name": approved_project.display_name,
                            "project_code": approved_project.project_code,
                            "file_name": file_record.original_filename,
                            "paragraph_index": matched.get("paragraph_index"),
                            "text": matched.get("text", ""),
                        }
                    )
        return references

    @staticmethod
    def _find_reference_paragraph(item: AiPreReviewItem, paragraphs: list[dict]) -> dict | None:
        terms = ProfessionalReviewService._build_search_terms(item)
        if not terms:
            return None
        for paragraph in paragraphs:
            text = paragraph.get("text", "")
            if not text:
                continue
            if any(term and term in text for term in terms):
                return paragraph
        return None

    @staticmethod
    def _build_search_terms(item: AiPreReviewItem) -> list[str]:
        candidates = [
            item.point_code,
            item.point_name,
            item.anchor_text,
            item.section,
        ]
        if item.source_text and len(item.source_text.strip()) >= 12:
            candidates.append(item.source_text.strip()[:40])
        terms = []
        for candidate in candidates:
            text = str(candidate or "").strip()
            if len(text) >= 3 and text not in terms:
                terms.append(text)
        return terms
