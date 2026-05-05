from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, func, or_

from app.extensions import db
from app.models import (
    Project,
    ProjectTypeEcommerceExt,
    ProjectTypeInternalSupplierExt,
    ProjectTypePublicBiddingExt,
    ReviewAssignment,
    WorkflowLog,
)
from app.services.log_service import LogService
from app.utils.constants import (
    PROCUREMENT_TYPE_LABELS,
    PROJECT_SOURCE_TYPES,
    WORKFLOW_NODE_LABELS,
    WORKFLOW_STATUS_LABELS,
    WORKFLOW_STATUS_UPDATE_LABELS,
    resolve_workflow_status_filter,
)


class ProjectService:
    DEFAULT_PER_PAGE = 20
    MIN_PER_PAGE = 1
    MAX_PER_PAGE = 500

    @staticmethod
    def normalize_per_page(per_page):
        try:
            per_page_value = int(per_page)
        except (TypeError, ValueError):
            return ProjectService.DEFAULT_PER_PAGE
        if per_page_value < ProjectService.MIN_PER_PAGE or per_page_value > ProjectService.MAX_PER_PAGE:
            return ProjectService.DEFAULT_PER_PAGE
        return per_page_value

    @staticmethod
    def create_project(data: dict, user_id: int, source_type: str = "manual", auto_commit: bool = True):
        existing_deleted = Project.query.filter_by(project_code=(data.get("project_code") or "").strip(), is_deleted=True).first()
        project = existing_deleted or Project(created_by=user_id)
        if existing_deleted:
            project.is_deleted = False
            project.deleted_at = None
            project.deleted_by = None
        else:
            active_existing = Project.query.filter_by(project_code=(data.get("project_code") or "").strip(), is_deleted=False).first()
            if active_existing:
                raise ValueError("项目编号已存在。")
        ProjectService._fill_project(project, data, source_type=source_type, is_new=True)
        project.created_by = project.created_by or user_id
        db.session.add(project)
        db.session.flush()
        ProjectService._save_extension_fields(project, data)
        if auto_commit:
            db.session.commit()
        return project

    @staticmethod
    def update_project(project: Project, data: dict, auto_commit: bool = True):
        source_type = data.get("source_type") or project.source_type or "manual"
        ProjectService._fill_project(project, data, source_type=source_type, is_new=False)
        ProjectService._save_extension_fields(project, data)
        if auto_commit:
            db.session.commit()
        return project

    @staticmethod
    def query_projects(filters: dict, page: int = 1, per_page: int = DEFAULT_PER_PAGE, user=None):
        include_deleted = str(filters.get("show_deleted", "")).lower() in {"1", "true", "on"}
        per_page = ProjectService.normalize_per_page(per_page)
        query = ProjectService.base_query(user=user, include_deleted=include_deleted)
        conditions = []
        if filters.get("keyword"):
            keyword = f"%{filters['keyword'].strip()}%"
            conditions.append(
                (Project.project_name.ilike(keyword))
                | (Project.name.ilike(keyword))
                | (Project.project_code.ilike(keyword))
            )
        if filters.get("status"):
            status_values = resolve_workflow_status_filter(filters["status"])
            if status_values:
                conditions.append(Project.current_status.in_(status_values))
        if filters.get("source_type"):
            conditions.append(Project.source_type == filters["source_type"])
        if filters.get("procurement_type"):
            conditions.append(Project.procurement_type == filters["procurement_type"])
        if filters.get("date_from"):
            conditions.append(func.date(Project.project_date) >= filters["date_from"])
        if filters.get("date_to"):
            conditions.append(func.date(Project.project_date) <= filters["date_to"])
        if conditions:
            query = query.filter(and_(*conditions))
        return query.order_by(func.coalesce(Project.project_date, Project.created_at).desc()).paginate(
            page=page,
            per_page=per_page,
            error_out=False,
        )

    @staticmethod
    def get_project_type_extension(project: Project):
        if project.procurement_type == "internal_supplier":
            return project.internal_supplier_ext
        if project.procurement_type == "public_bidding":
            return project.public_bidding_ext
        if project.procurement_type == "ecommerce":
            return project.ecommerce_ext
        return None

    @staticmethod
    def build_detail_sections(project: Project) -> list[dict]:
        common_section = {
            "title": "公共信息",
            "items": [
                ("项目编号", project.project_code),
                ("项目名称", project.display_name),
                ("采购类型", PROCUREMENT_TYPE_LABELS.get(project.procurement_type, project.procurement_type)),
                ("项目来源", PROJECT_SOURCE_TYPES.get(project.source_type, project.source_type)),
                ("一级目录名称", project.category_level1 or "-"),
                ("立项人/经办人", project.applicant or project.operator_name or "-"),
                ("立项时间/申请时间", project.project_date.strftime("%Y-%m-%d %H:%M") if project.project_date else "-"),
                ("采购方式", project.procurement_method or "-"),
                ("预算金额", project.budget_amount),
                ("申报部门", project.department or "-"),
                ("批复文号", project.approval_ref_no or "-"),
                ("当前状态", WORKFLOW_STATUS_LABELS.get(project.current_status, project.status)),
                ("当前处理节点", project.current_node or "-"),
            ],
        }
        ext = ProjectService.get_project_type_extension(project)
        sections = [common_section]
        if project.procurement_type == "internal_supplier" and ext:
            sections.append(
                {
                    "title": "库内供应商字段",
                    "items": [
                        ("供应商库名称", ext.supplier_pool_name or "-"),
                        ("备选供应商名称", ext.candidate_suppliers or "-"),
                        ("抽取结果", ext.selected_result or "-"),
                        ("谈判（询价）时间", ProjectService._fmt_datetime(ext.negotiation_time)),
                        ("验收日期", ProjectService._fmt_datetime(ext.acceptance_date)),
                        ("评审决议", ext.review_resolution or "-"),
                        ("验收结论", ext.acceptance_result or "-"),
                        ("合同签订时间", ProjectService._fmt_datetime(ext.contract_sign_time)),
                        ("采购内容", ext.purchase_content or "-"),
                    ],
                }
            )
        elif project.procurement_type == "public_bidding" and ext:
            sections.append(
                {
                    "title": "公开招标字段",
                    "items": [
                        ("标书评审日期", ProjectService._fmt_datetime(ext.bid_review_date)),
                        ("开标时间", ProjectService._fmt_datetime(ext.bid_opening_time)),
                        ("成交通知书发出日期", ProjectService._fmt_datetime(ext.notification_sent_date)),
                        ("合同签订截止日期", ProjectService._fmt_datetime(ext.contract_sign_deadline)),
                        ("合同签订时间", ProjectService._fmt_datetime(ext.contract_sign_time)),
                        ("成交供应商", ext.winning_supplier or "-"),
                        ("成交金额描述", ext.deal_amount_desc or "-"),
                    ],
                }
            )
        elif project.procurement_type == "ecommerce" and ext:
            sections.append(
                {
                    "title": "电商采购字段",
                    "items": [
                        ("电商申请单编号", ext.ecommerce_request_no or "-"),
                        ("采购申请日期", ProjectService._fmt_datetime(ext.request_date)),
                        ("验收完成日期", ProjectService._fmt_datetime(ext.acceptance_complete_date)),
                        ("总价（元）", ext.total_price_yuan),
                        ("订单编号", ext.order_no or "-"),
                    ],
                }
            )
        return sections

    @staticmethod
    def _apply_visibility(query, user):
        query = query.filter(Project.is_deleted.is_(False))
        if not user:
            return query
        if user.has_role("admin") or user.has_role("purchase_admin"):
            return query
        if user.has_role("purchaser"):
            return query.filter(or_(Project.created_by == user.id, Project.revision_assignee_id == user.id))
        if user.has_role("finance_reviewer"):
            return query.join(ReviewAssignment).filter(
                ReviewAssignment.reviewer_id == user.id,
                ReviewAssignment.review_role == "finance_reviewer",
            )
        if user.has_role("legal_reviewer"):
            return query.join(ReviewAssignment).filter(
                ReviewAssignment.reviewer_id == user.id,
                ReviewAssignment.review_role == "legal_reviewer",
            )
        if user.has_role("audit_reviewer"):
            return query.join(ReviewAssignment).filter(
                ReviewAssignment.reviewer_id == user.id,
                ReviewAssignment.review_role == "audit_reviewer",
            )
        return query

    @staticmethod
    def base_query(user=None, include_deleted: bool = False):
        query = Project.query
        if include_deleted:
            if user and (user.has_role("admin") or user.has_role("purchase_admin")):
                pass
            else:
                query = query.filter(Project.is_deleted.is_(False))
        else:
            query = query.filter(Project.is_deleted.is_(False))
        if user:
            if user.has_role("admin") or user.has_role("purchase_admin"):
                return query
            if user.has_role("purchaser"):
                return query.filter(or_(Project.created_by == user.id, Project.revision_assignee_id == user.id))
            if user.has_role("finance_reviewer"):
                return query.join(ReviewAssignment).filter(
                    ReviewAssignment.reviewer_id == user.id,
                    ReviewAssignment.review_role == "finance_reviewer",
                )
            if user.has_role("legal_reviewer"):
                return query.join(ReviewAssignment).filter(
                    ReviewAssignment.reviewer_id == user.id,
                    ReviewAssignment.review_role == "legal_reviewer",
                )
            if user.has_role("audit_reviewer"):
                return query.join(ReviewAssignment).filter(
                    ReviewAssignment.reviewer_id == user.id,
                    ReviewAssignment.review_role == "audit_reviewer",
                )
        return query

    @staticmethod
    def bulk_update_status(project_ids: list[int], target_status: str, operator_id: int, remark: str = ""):
        if not project_ids:
            raise ValueError("请选择至少一个项目。")
        if target_status not in WORKFLOW_STATUS_UPDATE_LABELS:
            raise ValueError("目标状态不合法。")

        projects = Project.query.filter(Project.id.in_(project_ids), Project.is_deleted.is_(False)).all()
        if not projects:
            raise ValueError("未找到可处理的项目。")

        success_count = 0
        failures = []
        found_ids = {item.id for item in projects}
        operator = None
        from app.models import User

        operator = User.query.get(operator_id)
        for project in projects:
            try:
                old_status = project.current_status
                project.current_status = target_status
                project.current_node = WORKFLOW_NODE_LABELS.get(target_status, project.current_node)
                project.status = WORKFLOW_STATUS_LABELS.get(target_status, target_status)
                db.session.add(
                    WorkflowLog(
                        project_id=project.id,
                        from_status=old_status,
                        to_status=target_status,
                        action="批量设置状态",
                        operator_id=operator_id,
                        operator_name=getattr(operator, "full_name", None) or getattr(operator, "username", None),
                        remarks=remark.strip(),
                    )
                )
                success_count += 1
            except Exception as exc:  # noqa: BLE001
                failures.append({"project_id": project.id, "reason": str(exc)})

        for missing_id in project_ids:
            if missing_id not in found_ids:
                failures.append({"project_id": missing_id, "reason": "项目不存在、已删除或不可操作"})

        db.session.commit()
        LogService.record_operation(
            user=operator,
            action_type="批量更新",
            module="项目管理",
            summary=f"批量设置项目状态为 {WORKFLOW_STATUS_UPDATE_LABELS.get(target_status, target_status)}，数量 {success_count}",
        )
        return {
            "success_count": success_count,
            "fail_count": len(failures),
            "failures": failures,
        }

    @staticmethod
    def delete_project(project_id: int, operator_id: int, remark: str = ""):
        from app.models import User

        project = Project.query.filter_by(id=project_id, is_deleted=False).first()
        if not project:
            raise ValueError("项目不存在或已删除。")
        operator = User.query.get(operator_id)
        old_status = project.current_status
        remark_text = remark.strip()
        project_label = f"{project.display_name}（{project.project_code}）" if project.project_code else project.display_name
        project.is_deleted = True
        project.deleted_at = datetime.utcnow()
        project.deleted_by = operator_id
        db.session.add(
            WorkflowLog(
                project_id=project.id,
                from_status=old_status,
                to_status=old_status,
                action="删除项目",
                operator_id=operator_id,
                operator_name=getattr(operator, "full_name", None) or getattr(operator, "username", None),
                remarks=remark_text or f"逻辑删除项目：{project_label}",
            )
        )
        db.session.commit()
        LogService.record_operation(
            user=operator,
            action_type="删除",
            module="项目管理",
            summary=f"删除项目成功：{project_label}" + (f"；备注：{remark_text}" if remark_text else ""),
        )
        return project

    @staticmethod
    def _fill_project(project: Project, data: dict, source_type: str, is_new: bool):
        action = data.get("form_action", "submit")
        if is_new:
            current_status = data.get("current_status") or ("draft" if action == "draft" else "pending_review")
        else:
            current_status = data.get("current_status") or project.current_status or "draft"
        project.project_name = (data.get("project_name") or data.get("name") or "").strip()
        project.name = project.project_name
        project.project_code = (data.get("project_code") or "").strip()
        project.procurement_type = (data.get("procurement_type") or "public_bidding").strip()
        project.source_type = source_type.strip()
        project.source_data_id = (data.get("source_data_id") or data.get("data_id") or "").strip()
        project.category_level1 = (data.get("category_level1") or "").strip()
        project.applicant = (data.get("applicant") or data.get("operator_name") or "").strip()
        project.project_date = ProjectService._parse_datetime(data.get("project_date") or data.get("request_date"))
        project.procurement_method = (data.get("procurement_method") or PROCUREMENT_TYPE_LABELS.get(project.procurement_type, "")).strip()
        project.project_category = (data.get("project_category") or data.get("category_level1") or "采购项目").strip()
        project.budget_amount = ProjectService._normalize_amount(data.get("budget_amount"))
        project.department = (data.get("department") or data.get("需求部门") or "").strip()
        project.approval_ref_no = (data.get("approval_ref_no") or "").strip()
        project.operator_name = (data.get("operator_name") or project.applicant or "").strip()
        project.contact_phone = (data.get("contact_phone") or "").strip()
        project.description = (data.get("description") or data.get("purchase_content") or "").strip()
        project.current_status = current_status
        project.current_node = data.get("current_node") or WORKFLOW_NODE_LABELS.get(current_status, "采购员")
        project.status = WORKFLOW_STATUS_LABELS.get(current_status, "草稿")
        project.sync_legacy_fields()
        if not project.project_name or not project.project_code:
            raise ValueError("项目名称和项目编号不能为空。")

    @staticmethod
    def _save_extension_fields(project: Project, data: dict):
        if project.procurement_type == "internal_supplier":
            ext = project.internal_supplier_ext or ProjectTypeInternalSupplierExt(project_id=project.id)
            ext.supplier_pool_name = (data.get("supplier_pool_name") or "").strip()
            ext.candidate_suppliers = (data.get("candidate_suppliers") or "").strip()
            ext.selected_result = (data.get("selected_result") or "").strip()
            ext.negotiation_time = ProjectService._parse_datetime(data.get("negotiation_time"))
            ext.acceptance_date = ProjectService._parse_datetime(data.get("acceptance_date"))
            ext.review_resolution = (data.get("review_resolution") or "").strip()
            ext.acceptance_result = (data.get("acceptance_result") or "").strip()
            ext.contract_sign_time = ProjectService._parse_datetime(data.get("contract_sign_time"))
            ext.purchase_content = (data.get("purchase_content") or "").strip()
            ext.draw_supplier_date = ProjectService._parse_datetime(data.get("draw_supplier_date"))
            db.session.add(ext)
        elif project.procurement_type == "public_bidding":
            ext = project.public_bidding_ext or ProjectTypePublicBiddingExt(project_id=project.id)
            ext.bid_review_date = ProjectService._parse_datetime(data.get("bid_review_date"))
            ext.bid_opening_time = ProjectService._parse_datetime(data.get("bid_opening_time"))
            ext.notification_sent_date = ProjectService._parse_datetime(data.get("notification_sent_date"))
            ext.contract_sign_deadline = ProjectService._parse_datetime(data.get("contract_sign_deadline"))
            ext.contract_sign_time = ProjectService._parse_datetime(data.get("contract_sign_time"))
            ext.winning_supplier = (data.get("winning_supplier") or "").strip()
            ext.deal_amount_desc = (data.get("deal_amount_desc") or "").strip()
            db.session.add(ext)
        elif project.procurement_type == "ecommerce":
            ext = project.ecommerce_ext or ProjectTypeEcommerceExt(project_id=project.id)
            ext.ecommerce_request_no = (data.get("ecommerce_request_no") or "").strip()
            ext.request_date = ProjectService._parse_datetime(data.get("request_date") or data.get("project_date"))
            ext.acceptance_complete_date = ProjectService._parse_datetime(data.get("acceptance_complete_date"))
            ext.total_price_yuan = ProjectService._normalize_amount(data.get("total_price_yuan"))
            ext.order_no = (data.get("order_no") or "").strip()
            db.session.add(ext)

    @staticmethod
    def _parse_datetime(value):
        if not value:
            return None
        if isinstance(value, datetime):
            return value
        text = str(value).strip()
        if not text:
            return None
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d",
            "%Y/%m/%d",
            "%Y/%m/%d %H:%M:%S",
        ):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def _normalize_amount(value):
        if value in (None, ""):
            return 0
        try:
            return float(value)
        except (TypeError, ValueError):
            text = str(value).replace(",", "").replace("万元", "").replace("元", "").strip()
            try:
                return float(text)
            except (TypeError, ValueError):
                return 0

    @staticmethod
    def _fmt_datetime(value):
        return value.strftime("%Y-%m-%d %H:%M") if value else "-"
