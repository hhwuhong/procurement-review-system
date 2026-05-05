from __future__ import annotations

import re
import subprocess
from pathlib import Path

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from flask import current_app

from app.models import ParsedDocument, ProjectFile
from app.services.annotation_service import AnnotationService


class LocalDocumentViewerService:
    OFFICE_APPS = ["Microsoft Word"]
    WPS_APPS = ["WPS Office", "WPS Writer", "WPS文字", "Kingsoft Office", "Kingsoft Writer"]

    @classmethod
    def build_parsed_text_docx(cls, file_record: ProjectFile, parsed_document: ParsedDocument) -> Path:
        document = Document()
        document.add_heading(file_record.original_filename or "采购文件解析正文", level=1)
        cls._add_meta(document, file_record, "解析正文")
        document.add_heading("完整解析正文", level=2)

        paragraphs = cls._load_paragraphs(parsed_document)
        for paragraph in paragraphs:
            doc_paragraph = document.add_paragraph()
            if paragraph.get("page_no"):
                page_run = doc_paragraph.add_run(f"P{paragraph['page_no']} ")
                page_run.bold = True
            doc_paragraph.add_run(cls._xml_safe_text(paragraph.get("text", "")))

        return cls._save_document(document, file_record, "parsed")

    @classmethod
    def build_highlight_docx(
        cls,
        file_record: ProjectFile,
        parsed_document: ParsedDocument,
        issues: list,
        *,
        title: str = "采购文件高亮文本",
    ) -> Path:
        document = Document()
        document.add_heading(title, level=1)
        cls._add_meta(document, file_record, "高亮文本")
        document.add_paragraph("以下正文基于上传文件完整解析文本生成，高亮处为 AI 或人工评审定位到的需修改段落。")
        document.add_heading("完整高亮正文", level=2)

        paragraphs = cls._load_paragraphs(parsed_document)
        grouped = cls._build_grouped_annotations(issues)
        for paragraph in paragraphs:
            cls._add_highlighted_paragraph(document, paragraph, grouped.get(paragraph.get("paragraph_index"), []))

        if issues:
            document.add_heading("高亮问题清单", level=2)
            for index, issue in enumerate(issues, start=1):
                problem = getattr(issue, "problem", "") or "-"
                suggestion = getattr(issue, "suggestion", "") or "-"
                dimension = getattr(issue, "dimension", "通用")
                document.add_paragraph(f"{index}. [{dimension}] {problem}")
                document.add_paragraph(f"修改建议：{suggestion}")

        return cls._save_document(document, file_record, "highlight")

    @classmethod
    def open_preferred(cls, file_path: Path) -> dict:
        path = Path(file_path)
        if not path.exists():
            return {"opened": False, "app": "", "mode": "fallback", "message": "本地查看文件不存在，已使用网页查看。"}

        for app_name in cls.OFFICE_APPS:
            if cls._open_with_app(app_name, path):
                return {"opened": True, "app": app_name, "mode": "office", "message": f"已用 {app_name} 打开本地文件。"}

        for app_name in cls.WPS_APPS:
            if cls._open_with_app(app_name, path):
                return {"opened": True, "app": app_name, "mode": "wps", "message": f"已用 {app_name} 打开本地文件。"}

        return {"opened": False, "app": "", "mode": "fallback", "message": "未检测到可用的本地 Office 或 WPS，已使用网页查看。"}

    @classmethod
    def _add_meta(cls, document: Document, file_record: ProjectFile, view_type: str):
        document.add_paragraph(f"查看类型：{view_type}")
        document.add_paragraph(f"文件版本：V{file_record.version_no}")
        document.add_paragraph(f"文件类型：{file_record.file_ext}")

    @classmethod
    def _load_paragraphs(cls, parsed_document: ParsedDocument) -> list[dict]:
        paragraphs = AnnotationService.load_paragraphs(parsed_document)
        if paragraphs:
            return paragraphs
        text = parsed_document.text_content or ""
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        return [
            {"paragraph_index": index, "text": item, "start_offset": 0, "end_offset": len(item), "page_no": None}
            for index, item in enumerate([line for line in normalized.splitlines() if line.strip()], start=1)
        ]

    @classmethod
    def _build_grouped_annotations(cls, issues: list) -> dict[int, list[dict]]:
        normalized = [AnnotationService._issue_to_dict(issue) for issue in issues]
        return AnnotationService._group_annotations(normalized)

    @classmethod
    def _add_highlighted_paragraph(cls, document: Document, paragraph: dict, segments: list[dict]):
        text = cls._xml_safe_text(paragraph.get("text", ""))
        doc_paragraph = document.add_paragraph()
        if paragraph.get("page_no"):
            page_run = doc_paragraph.add_run(f"P{paragraph['page_no']} ")
            page_run.bold = True

        if not segments:
            doc_paragraph.add_run(text)
            return

        paragraph_start = paragraph.get("start_offset") or 0
        cursor = 0
        for segment in segments:
            local_start = max(0, int(segment["start_offset"]) - paragraph_start)
            local_end = min(len(text), int(segment["end_offset"]) - paragraph_start)
            if local_start >= local_end:
                continue
            if cursor < local_start:
                doc_paragraph.add_run(text[cursor:local_start])
            primary = AnnotationService._select_primary(segment["items"])
            run = doc_paragraph.add_run(text[local_start:local_end])
            run.font.highlight_color = cls._word_highlight_color(primary.get("dimension", "通用"))
            cursor = local_end

        if cursor < len(text):
            doc_paragraph.add_run(text[cursor:])

    @staticmethod
    def _word_highlight_color(dimension: str):
        if dimension == "法规":
            return WD_COLOR_INDEX.PINK
        if dimension == "审计":
            return WD_COLOR_INDEX.TURQUOISE
        if dimension == "财务":
            return WD_COLOR_INDEX.YELLOW
        return WD_COLOR_INDEX.GRAY_25

    @classmethod
    def _save_document(cls, document: Document, file_record: ProjectFile, suffix: str) -> Path:
        output_dir = Path(current_app.instance_path) / "viewer_exports"
        output_dir.mkdir(parents=True, exist_ok=True)
        safe_stem = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", Path(file_record.original_filename or "document").stem)
        output_path = output_dir / f"{file_record.id}_{file_record.version_no}_{suffix}_{safe_stem}.docx"
        document.save(str(output_path))
        return output_path

    @staticmethod
    def _xml_safe_text(value) -> str:
        text = str(value or "")
        return "".join(
            char
            for char in text
            if char in {"\t", "\n", "\r"} or ord(char) >= 32
        )

    @staticmethod
    def _open_with_app(app_name: str, file_path: Path) -> bool:
        try:
            proc = subprocess.run(
                ["open", "-a", app_name, str(file_path)],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            return proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
