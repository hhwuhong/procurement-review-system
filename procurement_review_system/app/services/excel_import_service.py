from __future__ import annotations

import json
from datetime import date, datetime
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font


class ExcelImportService:
    TEMPLATE_HEADERS = {
        "internal_supplier": [
            "data_id",
            "项目编号",
            "一级目录名称",
            "项目立项名称",
            "立项申请人",
            "立项日期",
            "抽取供应商日期",
            "谈判（询价）时间",
            "合同签订时间",
            "验收日期",
            "采购方式",
            "预算金额（万元）",
            "批复文号",
            "采购内容",
            "供应商库名称",
            "备选供应商名称（清单）",
            "抽取结果",
            "评审决议",
            "验收结论",
            "提交人",
            "提交时间",
            "更新时间",
        ],
        "public_bidding": [
            "data_id",
            "项目编号",
            "一级目录名称",
            "项目立项名称",
            "立项申请人",
            "立项日期",
            "标书评审日期",
            "成交通知书发出日期",
            "合同签订截止日期",
            "合同签订时间",
            "采购方式",
            "预算金额（万元）",
            "批复文号",
            "开标时间",
            "成交供应商",
            "成交金额（万元）、收费比例等",
            "提交人",
            "提交时间",
            "更新时间",
        ],
        "ecommerce": [
            "data_id",
            "电商申请单编号",
            "采购申请日期",
            "验收完成日期",
            "采购项目名称",
            "需求部门",
            "总价（元）",
            "经办人",
            "订单编号",
            "提交人",
            "提交时间",
            "更新时间",
        ],
    }

    @classmethod
    def export_template(cls, procurement_type: str) -> BytesIO:
        if procurement_type not in cls.TEMPLATE_HEADERS:
            raise ValueError("不支持的采购类型模板。")
        wb = Workbook()
        ws = wb.active
        ws.title = "导入模板"
        ws.append(cls.TEMPLATE_HEADERS[procurement_type])
        for cell in ws[1]:
            cell.font = Font(bold=True)
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return output

    @classmethod
    def parse_workbook(cls, file_storage, procurement_type: str) -> list[dict]:
        wb = load_workbook(file_storage, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [cls._cell_to_text(item) for item in rows[0]]
        required_headers = cls.TEMPLATE_HEADERS.get(procurement_type, [])
        missing_headers = [header for header in required_headers if header not in headers]
        if missing_headers:
            raise ValueError(f"Excel 缺少必要列：{', '.join(missing_headers)}")
        header_index = {header: idx for idx, header in enumerate(headers)}

        result = []
        for row_no, row in enumerate(rows[1:], start=2):
            if not row or not any(item is not None and str(item).strip() for item in row):
                continue
            data = {header: row[header_index[header]] if header in header_index and header_index[header] < len(row) else "" for header in headers}
            result.append(cls._map_row(procurement_type, data, row_no))
        return result

    @classmethod
    def _map_row(cls, procurement_type: str, row: dict, row_no: int) -> dict:
        if procurement_type == "internal_supplier":
            project_code = cls._cell_to_text(row.get("项目编号"))
            if not project_code:
                raise ValueError(f"第 {row_no} 行项目编号不能为空")
            return {
                "row_no": row_no,
                "data_id": cls._cell_to_text(row.get("data_id")),
                "project_code": project_code,
                "project_name": cls._cell_to_text(row.get("项目立项名称")),
                "procurement_type": procurement_type,
                "category_level1": cls._cell_to_text(row.get("一级目录名称")),
                "applicant": cls._cell_to_text(row.get("立项申请人")),
                "project_date": row.get("立项日期"),
                "draw_supplier_date": row.get("抽取供应商日期"),
                "negotiation_time": row.get("谈判（询价）时间"),
                "contract_sign_time": row.get("合同签订时间"),
                "acceptance_date": row.get("验收日期"),
                "procurement_method": cls._cell_to_text(row.get("采购方式")) or "库内供应商",
                "budget_amount": row.get("预算金额（万元）") or 0,
                "approval_ref_no": cls._cell_to_text(row.get("批复文号")),
                "purchase_content": cls._cell_to_text(row.get("采购内容")),
                "supplier_pool_name": cls._cell_to_text(row.get("供应商库名称")),
                "candidate_suppliers": cls._cell_to_text(row.get("备选供应商名称（清单）")),
                "selected_result": cls._cell_to_text(row.get("抽取结果")),
                "review_resolution": cls._cell_to_text(row.get("评审决议")),
                "acceptance_result": cls._cell_to_text(row.get("验收结论")),
                "operator_name": cls._cell_to_text(row.get("提交人")) or cls._cell_to_text(row.get("立项申请人")),
                "department": cls._cell_to_text(row.get("一级目录名称")),
                "description": cls._cell_to_text(row.get("采购内容")),
            }
        if procurement_type == "public_bidding":
            project_code = cls._cell_to_text(row.get("项目编号"))
            if not project_code:
                raise ValueError(f"第 {row_no} 行项目编号不能为空")
            return {
                "row_no": row_no,
                "data_id": cls._cell_to_text(row.get("data_id")),
                "project_code": project_code,
                "project_name": cls._cell_to_text(row.get("项目立项名称")),
                "procurement_type": procurement_type,
                "category_level1": cls._cell_to_text(row.get("一级目录名称")),
                "applicant": cls._cell_to_text(row.get("立项申请人")),
                "project_date": row.get("立项日期"),
                "bid_review_date": row.get("标书评审日期"),
                "notification_sent_date": row.get("成交通知书发出日期"),
                "contract_sign_deadline": row.get("合同签订截止日期"),
                "contract_sign_time": row.get("合同签订时间"),
                "procurement_method": cls._cell_to_text(row.get("采购方式")) or "公开招标",
                "budget_amount": row.get("预算金额（万元）") or 0,
                "approval_ref_no": cls._cell_to_text(row.get("批复文号")),
                "bid_opening_time": row.get("开标时间"),
                "winning_supplier": cls._cell_to_text(row.get("成交供应商")),
                "deal_amount_desc": cls._cell_to_text(row.get("成交金额（万元）、收费比例等")),
                "operator_name": cls._cell_to_text(row.get("提交人")) or cls._cell_to_text(row.get("立项申请人")),
                "department": cls._cell_to_text(row.get("一级目录名称")),
                "description": cls._cell_to_text(row.get("成交金额（万元）、收费比例等")),
            }
        if procurement_type == "ecommerce":
            project_code = cls._cell_to_text(row.get("电商申请单编号")) or cls._cell_to_text(row.get("data_id"))
            if not project_code:
                raise ValueError(f"第 {row_no} 行电商申请单编号不能为空")
            return {
                "row_no": row_no,
                "data_id": cls._cell_to_text(row.get("data_id")),
                "project_code": project_code,
                "project_name": cls._cell_to_text(row.get("采购项目名称")),
                "procurement_type": procurement_type,
                "applicant": cls._cell_to_text(row.get("经办人")),
                "project_date": row.get("采购申请日期"),
                "request_date": row.get("采购申请日期"),
                "acceptance_complete_date": row.get("验收完成日期"),
                "procurement_method": "电商采购",
                "budget_amount": row.get("总价（元）") or 0,
                "total_price_yuan": row.get("总价（元）") or 0,
                "department": cls._cell_to_text(row.get("需求部门")),
                "operator_name": cls._cell_to_text(row.get("经办人")) or cls._cell_to_text(row.get("提交人")),
                "ecommerce_request_no": cls._cell_to_text(row.get("电商申请单编号")),
                "order_no": cls._cell_to_text(row.get("订单编号")),
                "description": cls._cell_to_text(row.get("采购项目名称")),
            }
        raise ValueError("不支持的采购类型。")

    @staticmethod
    def dump_error_details(items: list[dict]) -> str:
        return json.dumps(ExcelImportService.to_json_safe(items), ensure_ascii=False, indent=2)

    @staticmethod
    def dump_json_payload(data) -> str:
        return json.dumps(ExcelImportService.to_json_safe(data), ensure_ascii=False)

    @staticmethod
    def to_json_safe(data):
        if isinstance(data, dict):
            return {key: ExcelImportService.to_json_safe(value) for key, value in data.items()}
        if isinstance(data, list):
            return [ExcelImportService.to_json_safe(item) for item in data]
        if isinstance(data, tuple):
            return [ExcelImportService.to_json_safe(item) for item in data]
        if isinstance(data, (datetime, date)):
            return data.isoformat(sep=" ")
        return data

    @staticmethod
    def _cell_to_text(value) -> str:
        return "" if value is None else str(value).strip()
