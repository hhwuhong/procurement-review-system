import unittest

from app.utils.constants import (
    PROJECT_STATUSES,
    WORKFLOW_STATUS_FILTER_LABELS,
    WORKFLOW_STATUS_UPDATE_LABELS,
    resolve_workflow_status_filter,
)


class WorkflowStatusSimplificationTestCase(unittest.TestCase):
    def test_project_status_dictionary_is_simplified_for_display(self):
        self.assertEqual(
            PROJECT_STATUSES,
            [
                "草稿",
                "待AI预审",
                "AI预审中",
                "AI预审失败",
                "待分派",
                "人工评审中",
                "待修改",
                "待确认",
                "已完成",
            ],
        )
        self.assertNotIn("财务评审中", PROJECT_STATUSES)
        self.assertNotIn("法规评审中", PROJECT_STATUSES)
        self.assertNotIn("审计评审中", PROJECT_STATUSES)
        self.assertNotIn("已归档", PROJECT_STATUSES)
        self.assertNotIn("退回修改", PROJECT_STATUSES)

    def test_filter_status_groups_internal_review_nodes(self):
        self.assertEqual(
            resolve_workflow_status_filter("reviewing"),
            {"finance_reviewing", "legal_reviewing", "audit_reviewing"},
        )
        self.assertEqual(
            resolve_workflow_status_filter("waiting_confirm"),
            {"waiting_audit_confirm", "waiting_admin_confirm"},
        )
        self.assertEqual(
            resolve_workflow_status_filter("completed"),
            {"completed", "reviewed", "archived"},
        )

    def test_bulk_update_options_exclude_transient_and_legacy_statuses(self):
        self.assertNotIn("ai_pre_reviewing", WORKFLOW_STATUS_UPDATE_LABELS)
        self.assertNotIn("finance_reviewing", WORKFLOW_STATUS_UPDATE_LABELS)
        self.assertNotIn("legal_reviewing", WORKFLOW_STATUS_UPDATE_LABELS)
        self.assertNotIn("audit_reviewing", WORKFLOW_STATUS_UPDATE_LABELS)
        self.assertNotIn("reviewed", WORKFLOW_STATUS_UPDATE_LABELS)
        self.assertNotIn("archived", WORKFLOW_STATUS_UPDATE_LABELS)
        self.assertNotIn("rejected", WORKFLOW_STATUS_UPDATE_LABELS)
        self.assertNotIn("waiting_audit_confirm", WORKFLOW_STATUS_UPDATE_LABELS)

    def test_filter_options_use_business_statuses(self):
        self.assertEqual(list(WORKFLOW_STATUS_FILTER_LABELS.values()), PROJECT_STATUSES)


if __name__ == "__main__":
    unittest.main()
