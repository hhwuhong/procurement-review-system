from __future__ import annotations

import html
import json
import re
from typing import Optional

from app.models import ParsedDocument
from app.utils.constants import HIGHLIGHT_COLOR_MAP


class AnnotationService:
    RISK_PRIORITY = {"高": 3, "中": 2, "低": 1}

    @classmethod
    def get_highlight_color(cls, dimension: str) -> str:
        return HIGHLIGHT_COLOR_MAP.get(dimension or "通用", HIGHLIGHT_COLOR_MAP["通用"])

    @classmethod
    def load_paragraphs(cls, parsed_document: ParsedDocument) -> list[dict]:
        try:
            return json.loads(parsed_document.paragraphs_json or "[]")
        except json.JSONDecodeError:
            return []

    @classmethod
    def resolve_issue_location(cls, parsed_document: ParsedDocument, payload: dict) -> dict:
        paragraphs = cls.load_paragraphs(parsed_document)
        full_text = parsed_document.text_content or ""
        source_text = str(payload.get("source_text", "")).strip()
        anchor_text = str(payload.get("anchor_text", "")).strip()
        best = cls._find_exact(full_text, paragraphs, source_text)
        if not best and anchor_text:
            best = cls._find_exact(full_text, paragraphs, anchor_text)
        if not best and source_text:
            best = cls._find_paragraph_match(paragraphs, source_text)
        if not best and anchor_text:
            best = cls._find_paragraph_match(paragraphs, anchor_text)
        if not best:
            keyword_source = source_text or anchor_text or str(payload.get("problem", "")).strip()
            best = cls._find_by_keywords(paragraphs, keyword_source)
        if not best:
            fallback_paragraph = paragraphs[0] if paragraphs else None
            best = {
                "start_offset": fallback_paragraph.get("start_offset") if fallback_paragraph else None,
                "end_offset": fallback_paragraph.get("end_offset") if fallback_paragraph else None,
                "paragraph_index": fallback_paragraph.get("paragraph_index") if fallback_paragraph else None,
                "page_no": fallback_paragraph.get("page_no") if fallback_paragraph else None,
                "anchor_text": (source_text[:80] or anchor_text[:80] or (fallback_paragraph.get("text", "")[:80] if fallback_paragraph else "")),
            }
        best["highlight_color"] = cls.get_highlight_color(str(payload.get("dimension", "")).strip())
        return best

    @classmethod
    def build_highlight_view(cls, parsed_document: ParsedDocument, issues: list) -> dict:
        paragraphs = cls.load_paragraphs(parsed_document)
        normalized_issues = [cls._issue_to_dict(issue) for issue in issues]
        grouped = cls._group_annotations(normalized_issues)
        html_blocks = []
        annotations = []
        annotation_id = 1

        for paragraph in paragraphs:
            segments = grouped.get(paragraph["paragraph_index"], [])
            paragraph_html, paragraph_annotations, annotation_id = cls._render_paragraph(
                paragraph,
                segments,
                annotation_id,
            )
            html_blocks.append(paragraph_html)
            annotations.extend(paragraph_annotations)

        return {
            "html": "\n".join(html_blocks),
            "annotations": annotations,
            "paragraphs": paragraphs,
        }

    @classmethod
    def _issue_to_dict(cls, issue) -> dict:
        return {
            "id": issue.id,
            "issue_no": getattr(issue, "issue_no", None) or str(issue.id),
            "dimension": getattr(issue, "dimension", "通用"),
            "section": getattr(issue, "section", ""),
            "source_text": issue.source_text or "",
            "problem": issue.problem,
            "risk_level": issue.risk_level,
            "basis": issue.basis or "",
            "suggestion": issue.suggestion or "",
            "required_fix": bool(issue.required_fix),
            "confidence": float(issue.confidence or 0),
            "start_offset": issue.start_offset,
            "end_offset": issue.end_offset,
            "paragraph_index": issue.paragraph_index,
            "page_no": issue.page_no,
            "anchor_text": issue.anchor_text or "",
            "highlight_color": issue.highlight_color or cls.get_highlight_color(issue.dimension),
        }

    @classmethod
    def _group_annotations(cls, issues: list[dict]) -> dict[int, list[dict]]:
        grouped: dict[int, list[dict]] = {}
        for issue in issues:
            paragraph_index = issue.get("paragraph_index")
            start_offset = issue.get("start_offset")
            end_offset = issue.get("end_offset")
            if not paragraph_index or start_offset is None or end_offset is None or end_offset <= start_offset:
                continue
            grouped.setdefault(paragraph_index, []).append(issue)

        merged: dict[int, list[dict]] = {}
        for paragraph_index, items in grouped.items():
            ordered = sorted(items, key=lambda item: (item["start_offset"], item["end_offset"]))
            blocks = []
            for item in ordered:
                if not blocks or item["start_offset"] > blocks[-1]["end_offset"]:
                    blocks.append(
                        {
                            "start_offset": item["start_offset"],
                            "end_offset": item["end_offset"],
                            "items": [item],
                        }
                    )
                else:
                    blocks[-1]["end_offset"] = max(blocks[-1]["end_offset"], item["end_offset"])
                    blocks[-1]["items"].append(item)
            merged[paragraph_index] = blocks
        return merged

    @classmethod
    def _render_paragraph(cls, paragraph: dict, segments: list[dict], annotation_id_start: int):
        text = paragraph["text"]
        relative_cursor = 0
        fragments = []
        annotations = []
        annotation_id = annotation_id_start
        paragraph_start = paragraph["start_offset"]
        paragraph_end = paragraph["end_offset"]

        for segment in segments:
            local_start = max(0, segment["start_offset"] - paragraph_start)
            local_end = min(len(text), segment["end_offset"] - paragraph_start)
            if local_start >= local_end:
                continue
            if relative_cursor < local_start:
                fragments.append(html.escape(text[relative_cursor:local_start]))
            ann_key = f"ann-{annotation_id}"
            primary = cls._select_primary(segment["items"])
            matched_text = text[local_start:local_end]
            fragments.append(
                f'<span id="{ann_key}" class="risk-highlight dim-{primary["dimension"]}" '
                f'data-annotation-id="{ann_key}" data-dimension="{primary["dimension"]}" '
                f'data-risk-level="{primary["risk_level"]}" '
                f'title="{html.escape(primary["problem"][:80])}">{html.escape(matched_text)}</span>'
            )
            annotations.append(
                {
                    "id": ann_key,
                    "paragraph_index": paragraph["paragraph_index"],
                    "page_no": paragraph.get("page_no"),
                    "display_text": matched_text,
                    "dimension": primary["dimension"],
                    "risk_level": primary["risk_level"],
                    "highlight_color": primary["highlight_color"],
                    "summary": primary["problem"],
                    "source_text": primary["source_text"] or matched_text,
                    "items": segment["items"],
                }
            )
            annotation_id += 1
            relative_cursor = local_end

        if relative_cursor < len(text):
            fragments.append(html.escape(text[relative_cursor:]))

        page_label = f'<span class="doc-page-no">P{paragraph["page_no"]}</span>' if paragraph.get("page_no") else ""
        paragraph_html = (
            f'<p class="doc-paragraph" id="paragraph-{paragraph["paragraph_index"]}" '
            f'data-paragraph-index="{paragraph["paragraph_index"]}" '
            f'data-start-offset="{paragraph_start}" data-end-offset="{paragraph_end}">'
            f"{page_label}{''.join(fragments)}</p>"
        )
        return paragraph_html, annotations, annotation_id

    @classmethod
    def _select_primary(cls, items: list[dict]) -> dict:
        return sorted(
            items,
            key=lambda item: (
                -cls.RISK_PRIORITY.get(item.get("risk_level", "低"), 0),
                item.get("dimension") != "法规",
                item.get("id", 0),
            ),
        )[0]

    @classmethod
    def _find_exact(cls, full_text: str, paragraphs: list[dict], text: str) -> Optional[dict]:
        if not text:
            return None
        needle = text.strip()
        start = full_text.find(needle)
        if start < 0:
            return None
        end = start + len(needle)
        paragraph = cls._match_paragraph(paragraphs, start, end)
        return {
            "start_offset": start,
            "end_offset": end,
            "paragraph_index": paragraph.get("paragraph_index") if paragraph else None,
            "page_no": paragraph.get("page_no") if paragraph else None,
            "anchor_text": needle[:80],
        }

    @classmethod
    def _find_paragraph_match(cls, paragraphs: list[dict], text: str) -> Optional[dict]:
        if not text:
            return None
        normalized_text = cls._normalize_space(text)
        for paragraph in paragraphs:
            haystack = cls._normalize_space(paragraph["text"])
            if normalized_text and normalized_text in haystack:
                return {
                    "start_offset": paragraph["start_offset"],
                    "end_offset": paragraph["end_offset"],
                    "paragraph_index": paragraph["paragraph_index"],
                    "page_no": paragraph.get("page_no"),
                    "anchor_text": paragraph["text"][:80],
                }
        return None

    @classmethod
    def _find_by_keywords(cls, paragraphs: list[dict], text: str) -> Optional[dict]:
        tokens = [item for item in re.split(r"[\s,，。；;：:、]+", text) if len(item) >= 3]
        tokens = sorted(set(tokens), key=len, reverse=True)[:5]
        if not tokens:
            return None
        best = None
        best_score = 0
        for paragraph in paragraphs:
            score = sum(1 for token in tokens if token in paragraph["text"])
            if score > best_score:
                best = paragraph
                best_score = score
        if not best or best_score == 0:
            return None
        return {
            "start_offset": best["start_offset"],
            "end_offset": best["end_offset"],
            "paragraph_index": best["paragraph_index"],
            "page_no": best.get("page_no"),
            "anchor_text": best["text"][:80],
        }

    @staticmethod
    def _normalize_space(text: str) -> str:
        return re.sub(r"\s+", "", text or "")

    @staticmethod
    def _match_paragraph(paragraphs: list[dict], start_offset: int, end_offset: int) -> Optional[dict]:
        for paragraph in paragraphs:
            if paragraph["start_offset"] <= start_offset < paragraph["end_offset"]:
                return paragraph
            if paragraph["start_offset"] < end_offset <= paragraph["end_offset"]:
                return paragraph
        return None
