import unittest

from flask import Flask
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.models import Project, WorkflowConfig
from app.services.workflow_config_service import WorkflowConfigService


class WorkflowConfigServiceTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite://"
        self.app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
        db.init_app(self.app)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_ensure_defaults_creates_configs_for_all_procurement_types(self):
        WorkflowConfigService.ensure_defaults()

        configs = WorkflowConfigService.list_configs()

        self.assertEqual(len(configs), 3)
        self.assertEqual(WorkflowConfig.query.count(), 3)
        self.assertEqual(
            WorkflowConfigService.get_enabled_review_roles("public_bidding"),
            ["finance_reviewer", "legal_reviewer", "audit_reviewer"],
        )
        self.assertFalse(WorkflowConfigService.requires_audit_confirmation(Project(procurement_type="public_bidding")))

    def test_save_config_ignores_removed_audit_confirmation_node(self):
        form = MultiDict(
            [
                ("procurement_type", "ecommerce"),
                ("name", "电商简化流程"),
                ("enabled_review_roles", "finance_reviewer"),
                ("require_audit_confirmation", "on"),
            ]
        )

        config = WorkflowConfigService.save_config("ecommerce", form, user_id=1)

        self.assertFalse(config.require_audit_confirmation)
        self.assertEqual(WorkflowConfigService.get_enabled_review_roles("ecommerce"), ["finance_reviewer"])

    def test_save_config_updates_enabled_roles(self):
        form = MultiDict(
            [
                ("procurement_type", "ecommerce"),
                ("name", "电商简化流程"),
                ("enabled_review_roles", "finance_reviewer"),
                ("enabled_review_roles", "audit_reviewer"),
                ("require_admin_final_confirm", "on"),
            ]
        )

        config = WorkflowConfigService.save_config("ecommerce", form, user_id=1)

        self.assertEqual(config.name, "电商简化流程")
        self.assertEqual(
            WorkflowConfigService.get_enabled_review_roles("ecommerce"),
            ["finance_reviewer", "audit_reviewer"],
        )
        self.assertFalse(config.require_audit_confirmation)
        self.assertTrue(config.require_admin_final_confirm)

    def test_project_config_overrides_procurement_type_default(self):
        WorkflowConfigService.ensure_defaults()
        project = Project(
            name="测试项目",
            project_name="测试项目",
            project_code="P-001",
            procurement_type="public_bidding",
            procurement_method="公开招标",
            project_category="服务类",
            department="采购部",
            operator_name="采购员",
        )
        db.session.add(project)
        db.session.commit()
        form = MultiDict(
            [
                ("name", "单项目流程"),
                ("enabled_review_roles", "legal_reviewer"),
            ]
        )

        WorkflowConfigService.save_project_config(project, form, user_id=1)

        self.assertEqual(WorkflowConfigService.get_enabled_review_roles(project), ["legal_reviewer"])
        self.assertFalse(WorkflowConfigService.requires_admin_final_confirm(project))
        self.assertTrue(WorkflowConfigService.is_project_override(WorkflowConfigService.get_for_project(project)))

    def test_flow_nodes_render_professional_roles_as_parallel_group(self):
        form = MultiDict(
            [
                ("procurement_type", "ecommerce"),
                ("name", "电商流程"),
                ("enabled_review_roles", "finance_reviewer"),
                ("enabled_review_roles", "audit_reviewer"),
                ("require_admin_final_confirm", "on"),
            ]
        )
        config = WorkflowConfigService.save_config("ecommerce", form, user_id=1)

        nodes = WorkflowConfigService.build_flow_nodes(config)

        professional_node = next(item for item in nodes if item["key"] == "professional_review")
        self.assertEqual(professional_node["kind"], "parallel_group")
        self.assertEqual(
            [item["key"] for item in professional_node["children"]],
            ["finance_reviewer", "audit_reviewer"],
        )
        self.assertIn("admin_final_confirm", [item["key"] for item in nodes])

    def test_editable_flow_nodes_include_hidden_optional_nodes_for_dynamic_preview(self):
        form = MultiDict(
            [
                ("procurement_type", "ecommerce"),
                ("name", "电商流程"),
                ("enabled_review_roles", "finance_reviewer"),
            ]
        )
        config = WorkflowConfigService.save_config("ecommerce", form, user_id=1)

        nodes = WorkflowConfigService.build_flow_nodes(config, include_optional=True)

        professional_node = next(item for item in nodes if item["key"] == "professional_review")
        self.assertEqual([item["key"] for item in professional_node["children"]], ["finance_reviewer", "legal_reviewer", "audit_reviewer"])
        self.assertEqual([item["enabled"] for item in professional_node["children"]], [True, False, False])
        admin_node = next(item for item in nodes if item["key"] == "admin_final_confirm")
        self.assertFalse(admin_node["enabled"])


if __name__ == "__main__":
    unittest.main()
