from __future__ import annotations

from io import BytesIO
from typing import Optional

from flask import current_app
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from app.extensions import db
from app.models import CompliancePoint
from app.utils.compliance import (
    expand_procurement_scope,
    map_procurement_type_to_display,
    is_generic_scope,
    normalize_procurement_scope,
    normalize_procurement_type,
    normalize_scope_field,
    normalize_text_compact,
    normalize_text_token,
    split_standard_procurement_types,
    split_multi_value_field,
)
from app.utils.constants import COMPLIANCE_PROCUREMENT_TYPE_OPTIONS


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
        cls.repair_legacy_points(auto_enable_when_all_disabled=False)
        query = CompliancePoint.query
        if filters.get("keyword"):
            keyword = f"%{normalize_text_token(filters['keyword'])}%"
            query = query.filter(
                (CompliancePoint.point_code.ilike(keyword))
                | (CompliancePoint.point_name.ilike(keyword))
                | (CompliancePoint.check_content.ilike(keyword))
            )
        if filters.get("dimension"):
            query = query.filter_by(dimension=normalize_text_token(filters["dimension"]))
        if filters.get("enabled") in {"1", "0"}:
            query = query.filter_by(enabled=filters["enabled"] == "1")
        if filters.get("procurement_method"):
            value = filters["procurement_method"]
            query = query.filter(
                (CompliancePoint.applicable_procurement_type.is_(None))
                | (CompliancePoint.applicable_procurement_type == "")
                | (CompliancePoint.applicable_procurement_type.ilike(f"%{normalize_text_token(value)}%"))
            )
        return query.order_by(CompliancePoint.sort_no.asc(), CompliancePoint.id.asc())

    @staticmethod
    def get_procurement_type_options() -> list[str]:
        return list(COMPLIANCE_PROCUREMENT_TYPE_OPTIONS)

    @staticmethod
    def get_selected_procurement_types(value) -> list[str]:
        labels, _, _ = split_standard_procurement_types(value, treat_empty_as_all=False)
        return labels

    @classmethod
    def get_enabled_points(cls) -> list[CompliancePoint]:
        cls.repair_legacy_points(auto_enable_when_all_disabled=True)
        return (
            CompliancePoint.query.filter_by(enabled=True)
            .order_by(CompliancePoint.sort_no.asc(), CompliancePoint.id.asc())
            .all()
        )

    @classmethod
    def get_applicable_points(cls, project_or_procurement, project_category: Optional[str] = None) -> list[CompliancePoint]:
        diagnostics = cls.build_project_match_diagnostics(project_or_procurement, project_category)
        cls._log_diagnostics(diagnostics)
        return diagnostics["matched_points"]

    @classmethod
    def build_project_match_diagnostics(cls, project_or_procurement, project_category: Optional[str] = None) -> dict:
        procurement_type_raw, procurement_method_raw, project_category_raw, project_id = cls._extract_project_context(
            project_or_procurement,
            project_category,
        )
        enabled_points = cls.get_enabled_points()
        project_scope_tokens = cls._build_project_scope_tokens(procurement_type_raw, procurement_method_raw)
        normalized_procurement_type = normalize_procurement_type(procurement_type_raw or procurement_method_raw)
        normalized_project_category = normalize_text_compact(project_category_raw)

        generic_points = []
        procurement_matched = []
        final_points = []
        procurement_filtered = []
        category_filtered = []

        for point in enabled_points:
            procurement_match, is_generic = cls._match_procurement_scope(point, project_scope_tokens)
            if is_generic:
                generic_points.append(point)
            if not procurement_match:
                procurement_filtered.append(point.point_code or str(point.id))
                continue
            procurement_matched.append(point)
            if not cls._match_project_category(point, normalized_project_category):
                category_filtered.append(point.point_code or str(point.id))
                continue
            final_points.append(point)

        reason = ""
        if not final_points:
            if not enabled_points:
                reason = "系统中没有启用的合规点"
            elif not procurement_matched:
                reason = "没有匹配当前采购类型的启用合规点"
            else:
                reason = "采购类型命中后，项目类别过滤结果为空"

        return {
            "project_id": project_id,
            "procurement_type_raw": procurement_type_raw or "",
            "procurement_method_raw": procurement_method_raw or "",
            "project_category_raw": project_category_raw or "",
            "normalized_procurement_type": normalized_procurement_type,
            "normalized_project_category": normalized_project_category,
            "enabled_total": len(enabled_points),
            "generic_total": len(generic_points),
            "procurement_match_total": len(procurement_matched),
            "matched_total": len(final_points),
            "matched_points": final_points,
            "matched_codes": [point.point_code for point in final_points],
            "unmatched_reason": reason,
            "project_scope_tokens": sorted(project_scope_tokens),
            "procurement_filtered_codes": procurement_filtered[:20],
            "category_filtered_codes": category_filtered[:20],
        }

    @classmethod
    def get_point_statistics(cls) -> dict:
        cls.repair_legacy_points(auto_enable_when_all_disabled=False)
        total = CompliancePoint.query.count()
        enabled_total = CompliancePoint.query.filter_by(enabled=True).count()
        return {
            "total": total,
            "enabled_total": enabled_total,
            "disabled_total": max(total - enabled_total, 0),
        }

    @classmethod
    def repair_legacy_points(cls, auto_enable_when_all_disabled: bool = False) -> dict:
        points = CompliancePoint.query.order_by(CompliancePoint.id.asc()).all()
        changed = 0
        procurement_mappings = {}
        unknown_procurement_values = []
        for point in points:
            result = cls._normalize_point_fields(point)
            changed += result["changed"]
            for source, target in result["procurement_mappings"].items():
                procurement_mappings[source] = target
            unknown_procurement_values.extend(result["unknown_procurement_values"])
        enabled_total = sum(1 for item in points if item.enabled)
        if auto_enable_when_all_disabled and points and enabled_total == 0:
            for point in points:
                point.enabled = True
                changed += 1
            current_app.logger.warning("[合规点] 检测到所有合规点均未启用，已自动修复为启用状态。")
        if changed:
            db.session.commit()
        current_app.logger.info(
            "[合规点修复] total=%s changed=%s enabled_total=%s procurement_mappings=%s unknown_count=%s",
            len(points),
            changed,
            sum(1 for item in points if item.enabled),
            procurement_mappings,
            len(unknown_procurement_values),
        )
        if unknown_procurement_values:
            current_app.logger.warning("[合规点修复] 存在无法识别的适用采购方式：%s", unknown_procurement_values)
        return {
            "total": len(points),
            "changed": changed,
            "enabled_total": sum(1 for item in points if item.enabled),
            "procurement_mappings": procurement_mappings,
            "unknown_procurement_values": unknown_procurement_values,
            "unknown_procurement_total": len(unknown_procurement_values),
        }

    @classmethod
    def save_point(cls, form_data: dict, point: Optional[CompliancePoint] = None) -> CompliancePoint:
        point = point or CompliancePoint()
        point.point_code = normalize_text_token(form_data.get("point_code", ""))
        point.point_name = normalize_text_token(form_data.get("point_name", ""))
        point.dimension = normalize_text_token(form_data.get("dimension", ""))
        point.category = normalize_text_token(form_data.get("category", ""))
        point.applicable_procurement_type = cls._normalize_procurement_scope_input(
            form_data,
            required=True,
            strict=True,
            context=f"合规点 {point.point_code or '未命名'}",
        )
        point.applicable_project_type = normalize_scope_field(form_data.get("applicable_project_type", ""))
        point.check_content = normalize_text_token(form_data.get("check_content", ""))
        point.review_focus = normalize_text_token(form_data.get("review_focus", ""))
        point.basis_reference = normalize_text_token(form_data.get("basis_reference", ""))
        point.prompt_hint = normalize_text_token(form_data.get("prompt_hint", ""))
        point.risk_level_default = normalize_text_token(form_data.get("risk_level_default", "中")) or "中"
        point.required_fix_default = cls._normalize_bool(form_data.get("required_fix_default", True), default=True)
        point.keywords = normalize_scope_field(form_data.get("keywords", ""))
        point.sort_no = cls._normalize_sort_no(form_data.get("sort_no", 100))
        point.enabled = cls._normalize_bool(form_data.get("enabled", True), default=True)
        point.remarks = normalize_text_token(form_data.get("remarks", ""))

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
                "公开招标",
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
        headers = [normalize_text_token(item) if item is not None else "" for item in rows[0]]
        header_index = {name: idx for idx, name in enumerate(headers)}
        imported = 0

        for row_no, row in enumerate(rows[1:], start=2):
            if not row or not any(item is not None and normalize_text_token(item) for item in row):
                continue
            data = {}
            for header in cls.TEMPLATE_HEADERS:
                idx = header_index.get(header)
                value = row[idx] if idx is not None and idx < len(row) else ""
                data[header] = "" if value is None else normalize_text_token(value)
            if "enabled" not in data or not data["enabled"]:
                data["enabled"] = "是"
            point = CompliancePoint.query.filter_by(point_code=data["point_code"]).first()
            try:
                cls.save_point(data, point=point)
            except ValueError as exc:
                raise ValueError(f"第 {row_no} 行导入失败：{exc}") from exc
            imported += 1
        cls.repair_legacy_points(auto_enable_when_all_disabled=True)
        return imported

    @classmethod
    def _normalize_point_fields(cls, point: CompliancePoint) -> dict:
        changed = 0
        raw_procurement_value = normalize_text_token(point.applicable_procurement_type)
        procurement_result = normalize_procurement_scope(
            point.applicable_procurement_type,
            treat_empty_as_all=True,
            strict=False,
        )
        normalized_procurement_value = (
            raw_procurement_value
            if procurement_result["unknown_tokens"]
            else procurement_result["value"]
        )
        normalized_map = {
            "point_code": normalize_text_token(point.point_code),
            "point_name": normalize_text_token(point.point_name),
            "dimension": normalize_text_token(point.dimension),
            "category": normalize_text_token(point.category),
            "applicable_procurement_type": normalized_procurement_value,
            "applicable_project_type": normalize_scope_field(point.applicable_project_type),
            "check_content": normalize_text_token(point.check_content),
            "review_focus": normalize_text_token(point.review_focus),
            "basis_reference": normalize_text_token(point.basis_reference),
            "prompt_hint": normalize_text_token(point.prompt_hint),
            "keywords": normalize_scope_field(point.keywords),
            "remarks": normalize_text_token(point.remarks),
        }
        for field_name, normalized in normalized_map.items():
            if getattr(point, field_name) != normalized:
                setattr(point, field_name, normalized)
                changed += 1
        if point.enabled is None:
            point.enabled = True
            changed += 1
        if point.sort_no is None:
            point.sort_no = 100
            changed += 1
        if changed:
            db.session.add(point)
        unknown_values = [
            {
                "point_code": point.point_code,
                "raw_value": unknown,
            }
            for unknown in procurement_result["unknown_tokens"]
        ]
        return {
            "changed": changed,
            "procurement_mappings": procurement_result["mappings"],
            "unknown_procurement_values": unknown_values,
        }

    @classmethod
    def _build_project_scope_tokens(cls, procurement_type_raw, procurement_method_raw) -> set[str]:
        scope_tokens = set()
        normalized_display = map_procurement_type_to_display(procurement_type_raw)
        normalized_method_display = map_procurement_type_to_display(procurement_method_raw)
        for value in {procurement_type_raw, procurement_method_raw, normalized_display, normalized_method_display}:
            if not value:
                continue
            scope_tokens.update(expand_procurement_scope(value))
        return scope_tokens

    @classmethod
    def _extract_project_context(cls, project_or_procurement, project_category: Optional[str] = None):
        if hasattr(project_or_procurement, "procurement_type"):
            project = project_or_procurement
            return (
                getattr(project, "procurement_type", "") or "",
                getattr(project, "procurement_method", "") or "",
                getattr(project, "project_category", "") or project_category or "",
                getattr(project, "id", None),
            )
        return project_or_procurement or "", project_or_procurement or "", project_category or "", None

    @classmethod
    def _match_procurement_scope(cls, point: CompliancePoint, project_scope_tokens: set[str]) -> tuple[bool, bool]:
        tokens = split_multi_value_field(point.applicable_procurement_type)
        if not tokens:
            return True, True
        if any(is_generic_scope(token) for token in tokens):
            return True, True
        point_scope_tokens = set()
        for token in tokens:
            point_scope_tokens.update(expand_procurement_scope(token))
        return bool(point_scope_tokens & project_scope_tokens), False

    @classmethod
    def _match_project_category(cls, point: CompliancePoint, normalized_project_category: str) -> bool:
        tokens = split_multi_value_field(point.applicable_project_type)
        if not tokens or any(is_generic_scope(token) for token in tokens):
            return True
        if not normalized_project_category:
            return True
        return normalized_project_category in {normalize_text_compact(token) for token in tokens}

    @classmethod
    def _log_diagnostics(cls, diagnostics: dict) -> None:
        current_app.logger.info(
            "[合规点匹配] project_id=%s procurement_type=%s procurement_method=%s normalized=%s enabled_total=%s generic_total=%s procurement_match_total=%s matched_total=%s matched_codes=%s reason=%s",
            diagnostics["project_id"],
            diagnostics["procurement_type_raw"],
            diagnostics["procurement_method_raw"],
            diagnostics["normalized_procurement_type"],
            diagnostics["enabled_total"],
            diagnostics["generic_total"],
            diagnostics["procurement_match_total"],
            diagnostics["matched_total"],
            ",".join(diagnostics["matched_codes"][:20]),
            diagnostics["unmatched_reason"] or "-",
        )
        if diagnostics["matched_total"] == 0:
            current_app.logger.warning(
                "[合规点匹配] 未命中详情：project_id=%s scope_tokens=%s procurement_filtered=%s category_filtered=%s",
                diagnostics["project_id"],
                diagnostics["project_scope_tokens"],
                diagnostics["procurement_filtered_codes"],
                diagnostics["category_filtered_codes"],
            )

    @staticmethod
    def _normalize_bool(value, default: bool = False):
        if value is None or normalize_text_token(value) == "":
            return default
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        return normalize_text_token(value).lower() in {"1", "true", "yes", "y", "是", "启用"}

    @staticmethod
    def _normalize_sort_no(value) -> int:
        try:
            return int(value or 100)
        except (TypeError, ValueError):
            return 100

    @classmethod
    def _normalize_procurement_scope_input(
        cls,
        form_data,
        *,
        required: bool,
        strict: bool,
        context: str,
    ) -> str:
        values = []
        if hasattr(form_data, "getlist"):
            values = [normalize_text_token(item) for item in form_data.getlist("applicable_procurement_type") if normalize_text_token(item)]
        if not values:
            single_value = form_data.get("applicable_procurement_type", "")
            if single_value:
                values = split_multi_value_field(single_value)
        if required and not values:
            raise ValueError("请至少选择一个适用采购方式。")
        try:
            return normalize_procurement_scope(
                values,
                treat_empty_as_all=not required,
                strict=strict,
            )["value"]
        except ValueError as exc:
            raise ValueError(f"{context}：{exc}") from exc
