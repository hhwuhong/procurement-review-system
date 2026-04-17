from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font


class ExportService:
    @staticmethod
    def export_issues_to_excel(project, batch):
        wb = Workbook()
        ws = wb.active
        ws.title = "问题清单"
        headers = ["问题编号", "维度", "章节", "问题描述", "风险等级", "依据说明", "修改建议", "是否必须整改", "置信度", "整改状态"]
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)

        for issue in batch.issues:
            latest_rectification = issue.rectifications[-1] if issue.rectifications else None
            ws.append(
                [
                    issue.issue_no,
                    issue.dimension,
                    issue.section,
                    issue.problem,
                    issue.risk_level,
                    issue.basis,
                    issue.suggestion,
                    "是" if issue.required_fix else "否",
                    issue.confidence,
                    latest_rectification.status if latest_rectification else "未反馈",
                ]
            )
        meta = wb.create_sheet("项目概览")
        meta["A1"] = "项目名称"
        meta["B1"] = project.name
        meta["A2"] = "项目编号"
        meta["B2"] = project.project_code
        meta["A3"] = "评审批次"
        meta["B3"] = batch.batch_no
        meta["A4"] = "综合结论"
        meta["B4"] = batch.summary or ""
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return output
