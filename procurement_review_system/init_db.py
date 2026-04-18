from app import create_app
from app.extensions import db
from app.models import CompliancePoint, Role, User, seed_default_roles
from app.services.project_service import ProjectService


def init_database():
    app = create_app()
    with app.app_context():
        db.drop_all()
        db.create_all()
        seed_default_roles()

        admin = User.query.filter_by(username="admin").first()
        if not admin:
            admin = User(
                username="admin",
                full_name="系统管理员",
                department="采购办",
                phone="13800000000",
                email="admin@example.com",
                is_active=True,
            )
            admin.set_password("Admin@123")
            admin.roles = Role.query.filter(Role.name.in_(["admin", "operator"])).all()
            db.session.add(admin)
            db.session.commit()

        operator = User.query.filter_by(username="operator").first()
        if not operator:
            operator = User(
                username="operator",
                full_name="采购经办示例",
                department="采购办",
                phone="13900000000",
                email="operator@example.com",
                is_active=True,
            )
            operator.set_password("Operator@123")
            operator.roles = Role.query.filter(Role.name.in_(["operator"])).all()
            db.session.add(operator)
            db.session.commit()

        dept_user = User.query.filter_by(username="deptuser").first()
        if not dept_user:
            dept_user = User(
                username="deptuser",
                full_name="责任部门示例",
                department="业务部门",
                phone="13700000000",
                email="dept@example.com",
                is_active=True,
            )
            dept_user.set_password("Dept@123")
            dept_user.roles = Role.query.filter(Role.name.in_(["dept_user"])).all()
            db.session.add(dept_user)
            db.session.commit()

        if not ProjectService.query_projects({}, 1, 1).items:
            ProjectService.create_project(
                {
                    "name": "办公设备采购示例项目",
                    "project_code": "XM-2026-001",
                    "procurement_method": "公开招标",
                    "project_category": "货物类",
                    "budget_amount": "500000",
                    "department": "信息中心",
                    "operator_name": "采购经办示例",
                    "contact_phone": "010-88886666",
                    "description": "用于演示系统主流程的示例采购项目。",
                    "status": "草稿",
                },
                operator.id,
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


if __name__ == "__main__":
    init_database()
