from app import create_app
from app.extensions import db
from app.models import CompliancePoint, Project, Role, User, seed_default_roles
from app.services.project_service import ProjectService
from app.services.workflow_service import WorkflowService


def init_database():
    app = create_app()
    with app.app_context():
        db.drop_all()
        db.create_all()
        seed_default_roles()

        def ensure_user(username, full_name, role_names, password, department):
            user = User.query.filter_by(username=username).first()
            if not user:
                user = User(
                    username=username,
                    full_name=full_name,
                    department=department,
                    phone="13800000000",
                    email=f"{username}@example.com",
                    is_active=True,
                )
                user.set_password(password)
                user.roles = Role.query.filter(Role.name.in_(role_names)).all()
                db.session.add(user)
                db.session.commit()
            return user

        admin = ensure_user("admin", "系统管理员", ["admin", "purchase_admin"], "Admin@123", "采购办")
        purchaser = ensure_user("purchaser", "采购员示例", ["purchaser"], "Purchaser@123", "采购办")
        purchase_admin = ensure_user("purchaseadmin", "采购管理员示例", ["purchase_admin"], "PurchaseAdmin@123", "采购办")
        finance_reviewer = ensure_user("finance", "财务评审员示例", ["finance_reviewer"], "Finance@123", "财务部")
        legal_reviewer = ensure_user("legal", "法规评审员示例", ["legal_reviewer"], "Legal@123", "法规部")
        audit_reviewer = ensure_user("audit", "审计评审员示例", ["audit_reviewer"], "Audit@123", "审计部")

        if not ProjectService.query_projects({}, 1, 1, user=admin).items:
            sample_projects = [
                {
                    "project_name": "库内供应商办公耗材采购项目",
                    "project_code": "INT-2026-001",
                    "procurement_type": "internal_supplier",
                    "source_type": "manual",
                    "category_level1": "办公物资",
                    "applicant": "采购员示例",
                    "project_date": "2026-04-01 09:00",
                    "procurement_method": "库内供应商",
                    "project_category": "货物类",
                    "budget_amount": "18.5",
                    "department": "综合管理部",
                    "approval_ref_no": "批复-2026-INT-01",
                    "operator_name": "采购员示例",
                    "description": "用于演示库内供应商项目流程。",
                    "supplier_pool_name": "办公耗材供应商库",
                    "candidate_suppliers": "供应商A,供应商B,供应商C",
                    "selected_result": "供应商A",
                    "negotiation_time": "2026-04-03 10:00",
                    "acceptance_date": "2026-04-20 10:00",
                    "review_resolution": "通过",
                    "acceptance_result": "验收合格",
                    "contract_sign_time": "2026-04-05 15:00",
                    "purchase_content": "办公耗材及打印耗材采购",
                    "form_action": "submit",
                },
                {
                    "project_name": "信息化平台建设公开招标项目",
                    "project_code": "PUB-2026-001",
                    "procurement_type": "public_bidding",
                    "source_type": "excel",
                    "category_level1": "信息化建设",
                    "applicant": "采购员示例",
                    "project_date": "2026-03-18 09:30",
                    "procurement_method": "公开招标",
                    "project_category": "服务类",
                    "budget_amount": "320",
                    "department": "信息中心",
                    "approval_ref_no": "批复-2026-PUB-01",
                    "operator_name": "采购员示例",
                    "description": "用于演示公开招标项目流程。",
                    "bid_review_date": "2026-04-08 09:00",
                    "bid_opening_time": "2026-04-10 09:30",
                    "notification_sent_date": "2026-04-11 14:00",
                    "contract_sign_deadline": "2026-04-20 18:00",
                    "contract_sign_time": "2026-04-18 10:00",
                    "winning_supplier": "中标供应商甲",
                    "deal_amount_desc": "成交金额 298 万元，服务费 1.2%",
                    "form_action": "submit",
                },
                {
                    "project_name": "电商平台零星设备采购项目",
                    "project_code": "EC-2026-001",
                    "procurement_type": "ecommerce",
                    "source_type": "excel",
                    "applicant": "采购员示例",
                    "project_date": "2026-04-12 16:20",
                    "procurement_method": "电商采购",
                    "project_category": "货物类",
                    "budget_amount": "15800",
                    "department": "后勤保障部",
                    "operator_name": "采购员示例",
                    "description": "用于演示电商采购项目流程。",
                    "ecommerce_request_no": "ECREQ-2026-001",
                    "request_date": "2026-04-12 16:20",
                    "acceptance_complete_date": "2026-04-15 10:30",
                    "total_price_yuan": "15800",
                    "order_no": "ORDER-20260412-01",
                    "form_action": "submit",
                },
            ]
            for data in sample_projects:
                project = ProjectService.create_project(data, purchaser.id, source_type=data["source_type"])
                WorkflowService.initialize_project(project, purchaser, "初始化示例项目")
            sample_first = Project.query.filter_by(project_code="INT-2026-001").first()
            if sample_first:
                WorkflowService.submit_for_assignment(sample_first, purchase_admin, "进入分派")
                WorkflowService.assign_reviewers(
                    sample_first,
                    purchase_admin,
                    {
                        "finance_reviewer": finance_reviewer,
                        "legal_reviewer": legal_reviewer,
                        "audit_reviewer": audit_reviewer,
                    },
                    "初始化分派示例",
                )

        sample_points = [
            {
                "point_code": "LAW-001",
                "point_name": "资格条件不得设置排他性条款",
                "dimension": "法规",
                "category": "资格条件",
                "applicable_procurement_type": "公开招标,竞争性磋商",
                "applicable_project_type": "货物类,服务类",
                "check_content": "资格条件应与项目需求直接相关，不得设置明显排斥潜在供应商的限制性要求。",
                "review_focus": "关注特定品牌、资质、业绩门槛是否超出项目实际需要。",
                "basis_reference": "采购公平竞争和资格条件合理性的一般要求",
                "prompt_hint": "如存在限定品牌、地域、唯一资质等表述，应重点提示。",
                "risk_level_default": "高",
                "required_fix_default": True,
                "keywords": "资格,资质,品牌,供应商,业绩",
                "sort_no": 10,
                "enabled": True,
                "remarks": "初始化示例数据，可按单位制度自行维护",
            },
            {
                "point_code": "FIN-001",
                "point_name": "付款节点与保证金条款应清晰",
                "dimension": "财务",
                "category": "资金条款",
                "applicable_procurement_type": "",
                "applicable_project_type": "",
                "check_content": "应明确预算控制、付款条件、保证金收退方式和违约责任。",
                "review_focus": "关注付款时间、比例、触发条件、发票和结算说明。",
                "basis_reference": "财务支付和预算控制的一般管理要求",
                "prompt_hint": "若金额、比例、退还路径不清，应给出风险提示。",
                "risk_level_default": "中",
                "required_fix_default": True,
                "keywords": "付款,保证金,预算,结算,发票",
                "sort_no": 20,
                "enabled": True,
                "remarks": "初始化示例数据，可按单位制度自行维护",
            },
            {
                "point_code": "AUD-001",
                "point_name": "验收与审计留痕要求应完整",
                "dimension": "审计",
                "category": "履约验收",
                "applicable_procurement_type": "",
                "applicable_project_type": "",
                "check_content": "应明确验收依据、过程记录、资料归档和审计支撑材料要求。",
                "review_focus": "关注验收流程、档案留存、责任分工、付款佐证。",
                "basis_reference": "审计追溯和履约留痕的一般管理要求",
                "prompt_hint": "若仅原则性表述、缺少可执行留痕要求，应提示存疑。",
                "risk_level_default": "中",
                "required_fix_default": True,
                "keywords": "验收,审计,档案,留痕,资料",
                "sort_no": 30,
                "enabled": True,
                "remarks": "初始化示例数据，可按单位制度自行维护",
            },
        ]
        for item in sample_points:
            if not CompliancePoint.query.filter_by(point_code=item["point_code"]).first():
                db.session.add(CompliancePoint(**item))
        db.session.commit()
        print("数据库初始化完成。")
        print("管理员账号：admin / Admin@123")
        print("采购员账号：purchaser / Purchaser@123")
        print("采购管理员账号：purchaseadmin / PurchaseAdmin@123")
        print("财务评审员账号：finance / Finance@123")
        print("法规评审员账号：legal / Legal@123")
        print("审计评审员账号：audit / Audit@123")


if __name__ == "__main__":
    init_database()
