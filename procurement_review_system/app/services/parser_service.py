import json
from pathlib import Path

import openpyxl
import pdfplumber
from docx import Document

from app.extensions import db
from app.models import ParsedDocument, ProjectFile


class DocumentParser:
    """统一文档解析服务。"""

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
            text = self._parse_docx(path)
        elif ext == "pdf":
            parser_name = "pdfplumber"
            text = self._parse_pdf(path)
            if not text.strip():
                warnings.append("当前文件可能为扫描件，暂不支持 OCR")
        elif ext == "txt":
            parser_name = "text"
            text = path.read_text(encoding="utf-8", errors="ignore")
        elif ext == "xlsx":
            parser_name = "openpyxl"
            text = self._parse_xlsx(path)
        else:
            raise ValueError("当前文件格式暂不支持解析。")

        full_text = text.strip()
        if len(full_text) > self.max_text_length:
            warnings.append(f"文档内容过长，已按配置截断到前 {self.max_text_length} 个字符")
            full_text = full_text[: self.max_text_length]

        sections = self._split_sections(full_text)
        parsed = ParsedDocument.query.filter_by(project_file_id=file_record.id).first()
        if not parsed:
            parsed = ParsedDocument(project_file_id=file_record.id)
            db.session.add(parsed)
        parsed.text_content = full_text
        parsed.sections_json = json.dumps(sections, ensure_ascii=False)
        parsed.metadata_json = json.dumps(metadata, ensure_ascii=False)
        parsed.warnings_json = json.dumps(warnings, ensure_ascii=False)
        parsed.parser_name = parser_name
        parsed.is_scanned_hint = any("扫描件" in item for item in warnings)
        db.session.commit()
        return parsed

    def _parse_docx(self, path: Path) -> str:
        doc = Document(str(path))
        return "\n".join([paragraph.text for paragraph in doc.paragraphs if paragraph.text.strip()])

    def _parse_pdf(self, path: Path) -> str:
        texts = []
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                texts.append(page.extract_text() or "")
        return "\n".join(texts)

    def _parse_xlsx(self, path: Path) -> str:
        wb = openpyxl.load_workbook(str(path), data_only=True)
        lines = []
        for sheet in wb.worksheets:
            lines.append(f"Sheet: {sheet.title}")
            for row in sheet.iter_rows(values_only=True):
                row_values = [str(item) for item in row if item is not None and str(item).strip()]
                if row_values:
                    lines.append(" | ".join(row_values))
        return "\n".join(lines)

    def _split_sections(self, text: str) -> list[dict]:
        sections = []
        for idx, chunk in enumerate([item.strip() for item in text.split("\n") if item.strip()][:100], start=1):
            sections.append({"title": f"段落{idx}", "content": chunk})
        return sections
