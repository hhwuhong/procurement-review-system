from app import create_app
from app.extensions import db
from app.models import Role, User, seed_default_roles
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
        print("数据库初始化完成。")
        print("管理员账号：admin / Admin@123")


if __name__ == "__main__":
    init_database()
