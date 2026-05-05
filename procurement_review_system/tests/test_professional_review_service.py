import unittest
from types import SimpleNamespace

from app.services.professional_review_service import ProfessionalReviewService


class ProfessionalReviewServiceTests(unittest.TestCase):
    def test_build_review_draft_prefills_manual_review_fields(self):
        item = SimpleNamespace(
            id=10,
            item_type="issue",
            dimension="财务",
            risk_level="高",
            required_fix=True,
            point_name="付款条款",
            point_code="FIN-001",
            section="合同条款",
            source_text="合同签订后付款",
            problem="付款节点不清晰",
            basis="依据采购管理办法",
            suggestion="明确付款节点和验收条件",
        )
        pre_review = SimpleNamespace(
            summary="AI 摘要",
            items=[item],
        )

        draft = ProfessionalReviewService.build_review_draft(pre_review, "财务")

        self.assertEqual(draft["conclusion"], "修改后通过")
        self.assertEqual(draft["final_risk_level"], "中")
        self.assertIn("对应合规点：付款条款", draft["problem_description"])
        self.assertIn("需修改段落：合同签订后付款", draft["problem_description"])
        self.assertIn("付款节点不清晰", draft["problem_description"])
        self.assertIn("明确付款节点", draft["suggestion"])
        self.assertEqual(draft["item_drafts"][10]["decision"], "确认")
        self.assertEqual(draft["item_drafts"][10]["problem"], "付款节点不清晰")


if __name__ == "__main__":
    unittest.main()
