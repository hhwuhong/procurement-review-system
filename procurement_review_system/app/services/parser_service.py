import html
import json
import subprocess
from pathlib import Path

import openpyxl
import pdfplumber
from docx import Document

from app.extensions import db
from app.models import ParsedDocument, ProjectFile


class DocumentParser:
    """统一文档解析服务，尽量保留段落结构并生成展示 HTML。"""

    def __init__(self, max_text_length: int):
        self.max_text_length = max_text_length

    def parse(self, file_record: ProjectFile) -> ParsedDocument:
        ext = file_record.file_ext.lower()
        path = Path(file_record.file_path)
        warnings = []
        metadata = {"filename": file_record.original_filename, "size": path.stat().st_size}
        parser_name = "unknown"

        if ext == "docx":
            parser_name = "python-docx"
            paragraphs = self._parse_docx(path)
            if not paragraphs:
                paragraphs = self._parse_with_textutil(path)
                parser_name = "textutil-docx"
        elif ext == "doc":
            parser_name = "textutil-doc"
            paragraphs = self._parse_with_textutil(path)
        elif ext == "pdf":
            parser_name = "pdfplumber"
            paragraphs = self._parse_pdf(path)
            if not paragraphs:
                warnings.append("当前文件可能为扫描件，暂不支持 OCR")
        elif ext == "txt":
            parser_name = "text"
            paragraphs = self._parse_text(path.read_text(encoding="utf-8", errors="ignore"))
        elif ext == "xlsx":
            parser_name = "openpyxl"
            paragraphs = self._parse_xlsx(path)
        else:
            raise ValueError("当前文件格式暂不支持解析。")

        if not paragraphs:
            raise ValueError("未能从当前文件提取可用文本内容。")

        paragraphs, truncated = self._normalize_paragraphs(paragraphs)
        if truncated:
            warnings.append(f"文档内容过长，已按配置截断到前 {self.max_text_length} 个字符")

        full_text = "\n\n".join(item["text"] for item in paragraphs if item["text"])
        sections = self._split_sections(paragraphs)
        metadata["paragraph_count"] = len(paragraphs)
        metadata["page_count"] = max((item.get("page_no") or 0 for item in paragraphs), default=0)

        parsed = ParsedDocument.query.filter_by(project_file_id=file_record.id).first()
        if not parsed:
            parsed = ParsedDocument(project_file_id=file_record.id)
            db.session.add(parsed)
        parsed.text_content = full_text
        parsed.sections_json = json.dumps(sections, ensure_ascii=False)
        parsed.paragraphs_json = json.dumps(paragraphs, ensure_ascii=False)
        parsed.display_html = self._build_display_html(paragraphs)
        parsed.metadata_json = json.dumps(metadata, ensure_ascii=False)
        parsed.warnings_json = json.dumps(warnings, ensure_ascii=False)
        parsed.parser_name = parser_name
        parsed.is_scanned_hint = any("扫描件" in item for item in warnings)
        db.session.commit()
        return parsed

    def _parse_docx(self, path: Path) -> list[dict]:
        doc = Document(str(path))
        paragraphs = []
        for paragraph in doc.paragraphs:
            text = paragraph.text.strip()
            if text:
                paragraphs.append({"text": text, "page_no": None})
        return paragraphs

    def _parse_with_textutil(self, path: Path) -> list[dict]:
        try:
            proc = subprocess.run(
                ["textutil", "-convert", "txt", "-stdout", str(path)],
                capture_output=True,
                text=True,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ValueError(f"当前环境无法转换 {path.suffix} 文件，请确认系统支持 textutil：{exc}") from exc
        return self._parse_text(proc.stdout)

    def _parse_pdf(self, path: Path) -> list[dict]:
        paragraphs = []
        with pdfplumber.open(str(path)) as pdf:
            for page_no, page in enumerate(pdf.pages, start=1):
                page_text = page.extract_text() or ""
                for line in page_text.splitlines():
                    cleaned = line.strip()
                    if cleaned:
                        paragraphs.append({"text": cleaned, "page_no": page_no})
        return paragraphs

    def _parse_text(self, text: str) -> list[dict]:
        paragraphs = []
        for block in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            cleaned = block.strip()
            if cleaned:
                paragraphs.append({"text": cleaned, "page_no": None})
        return paragraphs

    def _parse_xlsx(self, path: Path) -> list[dict]:
        wb = openpyxl.load_workbook(str(path), data_only=True)
        paragraphs = []
        for sheet in wb.worksheets:
            paragraphs.append({"text": f"Sheet: {sheet.title}", "page_no": None})
            for row in sheet.iter_rows(values_only=True):
                row_values = [str(item).strip() for item in row if item is not None and str(item).strip()]
                if row_values:
                    paragraphs.append({"text": " | ".join(row_values), "page_no": None})
        return paragraphs

    def _normalize_paragraphs(self, paragraphs: list[dict]) -> tuple[list[dict], bool]:
        normalized = []
        current_offset = 0
        truncated = False

        for raw in paragraphs:
            text = str(raw.get("text", "")).strip()
            if not text:
                continue
            separator = 0 if not normalized else 2
            next_end = current_offset + separator + len(text)
            if next_end > self.max_text_length:
                remaining = self.max_text_length - current_offset - separator
                if remaining <= 0:
                    truncated = True
                    break
                text = text[:remaining].rstrip()
                truncated = True
                if not text:
                    break
                next_end = current_offset + separator + len(text)

            start_offset = current_offset + separator
            end_offset = start_offset + len(text)
            normalized.append(
                {
                    "paragraph_index": len(normalized) + 1,
                    "text": text,
                    "start_offset": start_offset,
                    "end_offset": end_offset,
                    "page_no": raw.get("page_no"),
                    "anchor_text": text[:80],
                }
            )
            current_offset = end_offset
            if truncated:
                break

        return normalized, truncated

    def _split_sections(self, paragraphs: list[dict]) -> list[dict]:
        sections = []
        for item in paragraphs[:100]:
            sections.append(
                {
                    "title": f"段落{item['paragraph_index']}",
                    "content": item["text"][:160],
                    "page_no": item.get("page_no"),
                }
            )
        return sections

    def _build_display_html(self, paragraphs: list[dict]) -> str:
        blocks = []
        for item in paragraphs:
            page_label = f'<span class="doc-page-no">P{item["page_no"]}</span>' if item.get("page_no") else ""
            blocks.append(
                (
                    f'<p class="doc-paragraph" id="paragraph-{item["paragraph_index"]}" '
                    f'data-paragraph-index="{item["paragraph_index"]}" '
                    f'data-start-offset="{item["start_offset"]}" '
                    f'data-end-offset="{item["end_offset"]}">{page_label}{html.escape(item["text"])}</p>'
                )
            )
        return "\n".join(blocks)
