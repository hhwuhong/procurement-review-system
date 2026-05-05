import unittest
from types import SimpleNamespace

from flask import Flask

from app.services.ai_pre_review_service import AiPreReviewService


class AiPreReviewServiceTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config["AI_PRE_REVIEW_MAX_TEXT_LENGTH"] = 220
        self.app_context = self.app.app_context()
        self.app_context.push()
        self.service = AiPreReviewService.__new__(AiPreReviewService)

    def tearDown(self):
        self.app_context.pop()

    def test_build_prompt_document_text_truncates_long_text(self):
        text = "第一章项目概况\n" + ("A" * 150) + "\n第二章评审要求\n" + ("B" * 150)
        excerpt = self.service._build_prompt_document_text(text)
        self.assertTrue("中间内容已截断" in excerpt or "内容已截断" in excerpt)
        self.assertLess(len(excerpt), len(text))
        self.assertIn("第一章项目概况", excerpt)
        self.assertIn("BBBBBBBB", excerpt)

    def test_complete_compliance_reviews_backfills_missing_points(self):
        points = [
            SimpleNamespace(
                point_code="FIN-001",
                point_name="付款条款",
                dimension="财务",
                risk_level_default="中",
                basis_reference="依据不足，建议人工确认",
                prompt_hint="补充付款节点",
            ),
            SimpleNamespace(
                point_code="LAW-001",
                point_name="资格条件",
                dimension="法规",
                risk_level_default="高",
                basis_reference="依据不足，建议人工确认",
                prompt_hint="核对资格条件",
            ),
        ]
        payload = {
            "summary": "测试",
            "compliance_reviews": [
                {
                    "point_code": "FIN-001",
                    "point_name": "付款条款",
                    "dimension": "财务",
                    "matched": True,
                    "source_text": "付款条款原文",
                    "conclusion": "需人工确认",
                    "problem": "付款节点不清",
                    "risk_level": "中",
                    "basis": "依据不足，建议人工确认",
                    "suggestion": "补充付款节点",
                    "required_fix": True,
                    "confidence": 0.82,
                }
            ],
        }

        completed = self.service._complete_compliance_reviews(payload, points)

        self.assertEqual(len(completed["compliance_reviews"]), 2)
        law_item = next(item for item in completed["compliance_reviews"] if item["point_code"] == "LAW-001")
        self.assertEqual(law_item["conclusion"], "需人工确认")
        self.assertFalse(law_item["matched"])
        self.assertEqual(law_item["confidence"], 0.0)


if __name__ == "__main__":
    unittest.main()
