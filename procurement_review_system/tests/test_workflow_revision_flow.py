import unittest
from datetime import datetime, timedelta

from flask import Flask

from app.extensions import db
from app.models import Project, ProjectFile, Role, User, WorkflowLog
from app.services.workflow_service import WorkflowService


class WorkflowRevisionFlowTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite://"
        self.app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
        db.init_app(self.app)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        admin_role = Role(name="admin", description="系统管理员")
        purchaser_role = Role(name="purchaser", description="采购员")
        self.admin = User(username="admin", full_name="管理员", password_hash="x", roles=[admin_role])
        self.purchaser = User(username="buyer", full_name="采购员", password_hash="x", roles=[purchaser_role])
        self.revision_purchaser = User(username="revision_buyer", full_name="修订采购员", password_hash="x", roles=[purchaser_role])
        db.session.add_all([admin_role, purchaser_role, self.admin, self.purchaser, self.revision_purchaser])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def _project(self):
        project = Project(
            name="测试项目",
            project_name="测试项目",
            project_code=f"P-{datetime.utcnow().timestamp()}",
            procurement_type="public_bidding",
            procurement_method="公开招标",
            project_category="服务类",
            department="采购部",
            operator_name="采购员",
            current_status="waiting_revision",
            status="待修改",
            current_node="采购员",
            created_by=self.purchaser.id,
        )
        db.session.add(project)
        db.session.commit()
        return project

    def test_admin_can_send_revision_to_purchaser(self):
        project = self._project()

        WorkflowService.send_revision_to_purchaser(project, self.admin, self.revision_purchaser.id, "请按意见修改")

        self.assertEqual(project.current_status, "waiting_revision")
        self.assertEqual(project.revision_assignee_id, self.revision_purchaser.id)
        log = WorkflowLog.query.filter_by(project_id=project.id, action="发送采购员修改").first()
        self.assertIsNotNone(log)
        self.assertEqual(log.operator_id, self.admin.id)
        self.assertIn("修订采购员", log.remarks)

    def test_purchaser_must_upload_current_revision_before_submit(self):
        project = self._project()
        request_log = WorkflowLog(
            project_id=project.id,
            from_status="audit_reviewing",
            to_status="waiting_revision",
            action="专业评审提交",
            operator_id=self.admin.id,
            operator_name=self.admin.full_name,
            created_at=datetime.utcnow(),
        )
        db.session.add(request_log)
        db.session.add(
            ProjectFile(
                project_id=project.id,
                file_name="main.docx",
                original_filename="main.docx",
                file_type="main",
                file_ext="docx",
                file_path="/tmp/main.docx",
                version_no=1,
                is_current=True,
                uploaded_by=self.purchaser.id,
            )
        )
        db.session.commit()

        with self.assertRaisesRegex(ValueError, "请先上传本轮修订版采购文件"):
            WorkflowService.submit_revision(project, self.purchaser, "已修改")

        WorkflowService.send_revision_to_purchaser(project, self.admin, self.revision_purchaser.id)

        ProjectFile.query.update({"is_current": False})
        db.session.add(
            ProjectFile(
                project_id=project.id,
                file_name="revision.docx",
                original_filename="revision.docx",
                file_type="revision",
                file_ext="docx",
                file_path="/tmp/revision.docx",
                version_no=2,
                is_current=True,
                uploaded_by=self.revision_purchaser.id,
                created_at=request_log.created_at + timedelta(seconds=1),
            )
        )
        db.session.commit()

        with self.assertRaisesRegex(ValueError, "仅被指定的采购员"):
            WorkflowService.submit_revision(project, self.purchaser, "已修改")

        WorkflowService.submit_revision(project, self.revision_purchaser, "已修改")

        self.assertEqual(project.current_status, "waiting_admin_confirm")


if __name__ == "__main__":
    unittest.main()
