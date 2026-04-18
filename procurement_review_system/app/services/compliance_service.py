from __future__ import annotations

from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from app.extensions import db
from app.models import CompliancePoint


class ComplianceService:
    TEMPLATE_HEADERS = [
        "point_code",
        "point_name",
        "dimension",
        "category",
        "applicable_procurement_type",
        "applicable_project_type",
        "check_content",
        "review_focus",
        "basis_reference",
        "prompt_hint",
        "risk_level_default",
        "required_fix_default",
        "keywords",
        "sort_no",
        "enabled",
        "remarks",
    ]

    @classmethod
    def query_points(cls, filters: dict):
        query = CompliancePoint.query
        if filters.get("keyword"):
            keyword = f"%{filters['keyword'].strip()}%"
            query = query.filter(
                (CompliancePoint.point_code.ilike(keyword))
                | (CompliancePoint.point_name.ilike(keyword))
                | (CompliancePoint.check_content.ilike(keyword))
            )
        if filters.get("dimension"):
            query = query.filter_by(dimension=filters["dimension"])
        if filters.get("enabled") in {"1", "0"}:
            query = query.filter_by(enabled=filters["enabled"] == "1")
        if filters.get("procurement_method"):
            value = filters["procurement_method"].strip()
            query = query.filter(
                (CompliancePoint.applicable_procurement_type.is_(None))
                | (CompliancePoint.applicable_procurement_type == "")
                | (CompliancePoint.applicable_procurement_type.ilike(f"%{value}%"))
            )
        return query.order_by(CompliancePoint.sort_no.asc(), CompliancePoint.id.asc())

    @classmethod
    def get_applicable_points(cls, procurement_method: str, project_category: str) -> list[CompliancePoint]:
        points = (
            CompliancePoint.query.filter_by(enabled=True)
            .order_by(CompliancePoint.sort_no.asc(), CompliancePoint.id.asc())
            .all()
        )
        result = []
        for point in points:
            if point.applicable_procurement_type and procurement_method not in point.applicable_procurement_type:
                continue
            if point.applicable_project_type and project_category not in point.applicable_project_type:
                continue
            result.append(point)
        return result

    @classmethod
    def save_point(cls, form_data: dict, point: CompliancePoint | None = None) -> CompliancePoint:
        point = point or CompliancePoint()
        point.point_code = form_data.get("point_code", "").strip()
        point.point_name = form_data.get("point_name", "").strip()
        point.dimension = form_data.get("dimension", "").strip()
        point.category = form_data.get("category", "").strip()
        point.applicable_procurement_type = form_data.get("applicable_procurement_type", "").strip()
        point.applicable_project_type = form_data.get("applicable_project_type", "").strip()
        point.check_content = form_data.get("check_content", "").strip()
        point.review_focus = form_data.get("review_focus", "").strip()
        point.basis_reference = form_data.get("basis_reference", "").strip()
        point.prompt_hint = form_data.get("prompt_hint", "").strip()
        point.risk_level_default = form_data.get("risk_level_default", "中").strip() or "中"
        point.required_fix_default = cls._normalize_bool(form_data.get("required_fix_default", True))
        point.keywords = form_data.get("keywords", "").strip()
        point.sort_no = int(form_data.get("sort_no", 100) or 100)
        point.enabled = cls._normalize_bool(form_data.get("enabled", True))
        point.remarks = form_data.get("remarks", "").strip()

        if not point.point_code or not point.point_name or not point.dimension or not point.check_content:
            raise ValueError("合规点编码、名称、维度、检查内容不能为空。")

        exists = CompliancePoint.query.filter_by(point_code=point.point_code).first()
        if exists and exists.id != point.id:
            raise ValueError("合规点编码已存在，请更换。")

        db.session.add(point)
        db.session.commit()
        return point

    @classmethod
    def delete_point(cls, point: CompliancePoint):
        db.session.delete(point)
        db.session.commit()

    @classmethod
    def export_import_template(cls) -> BytesIO:
        wb = Workbook()
        ws = wb.active
        ws.title = "合规点模板"
        ws.append(cls.TEMPLATE_HEADERS)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        ws.append(
            [
                "LAW-001",
                "资格条件不得设置排他性条款",
                "法规",
                "资格条件",
                "公开招标,竞争性磋商",
                "货物类",
                "资格条件应与项目需求直接相关，不得排他性限制供应商。",
                "关注特定品牌、资质、业绩门槛是否超出必要范围。",
                "采购公平竞争相关制度要求",
                "重点检查是否限制潜在供应商公平参与。",
                "高",
                "是",
                "资格,资质,供应商,品牌",
                10,
                "是",
                "示例数据，可按制度要求调整",
            ]
        )
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return output

    @classmethod
    def import_from_excel(cls, file_storage) -> int:
        wb = load_workbook(file_storage, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return 0
        headers = [str(item).strip() if item is not None else "" for item in rows[0]]
        header_index = {name: idx for idx, name in enumerate(headers)}
        imported = 0

        for row in rows[1:]:
            if not row or not any(item is not None and str(item).strip() for item in row):
                continue
            data = {}
            for header in cls.TEMPLATE_HEADERS:
                idx = header_index.get(header)
                value = row[idx] if idx is not None and idx < len(row) else ""
                data[header] = "" if value is None else str(value).strip()
            point = CompliancePoint.query.filter_by(point_code=data["point_code"]).first()
            cls.save_point(data, point=point)
            imported += 1
        return imported

    @staticmethod
    def _normalize_bool(value):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        return str(value).strip().lower() in {"1", "true", "yes", "y", "是", "启用"}
