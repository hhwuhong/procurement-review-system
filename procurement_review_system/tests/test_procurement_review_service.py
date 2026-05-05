import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from flask import Flask

from app.services.procurement_review_service import (
    DEFAULT_PROCUREMENT_REVIEW_PROMPT,
    ProcurementReviewService,
)
from app.services.review_service import ReviewService


class FakeLLMClient:
    def __init__(self):
        self.calls = []

    def review_text(self, system_prompt: str, user_prompt: str, *, request_mode: str = "智能评审"):
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "request_mode": request_mode,
            }
        )
        return {"summary": "入口正常", "issues": [], "compliance_reviews": []}


class FakeProcurementReviewService:
    def __init__(self):
        self.calls = []

    def review_document(self, project, document_text, compliance_points, *, review_type="初审", file_name=""):
        self.calls.append(
            {
                "project": project,
                "document_text": document_text,
                "compliance_points": compliance_points,
                "review_type": review_type,
                "file_name": file_name,
            }
        )
        return {"summary": "旧入口正常", "issues": [], "compliance_reviews": []}


class ProcurementReviewServiceTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app_context = self.app.app_context()
        self.app_context.push()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.prompt_path = Path(self.temp_dir.name) / "procurement-review.prompt.txt"
        self.fake_llm = FakeLLMClient()

    def tearDown(self):
        self.temp_dir.cleanup()
        self.app_context.pop()

    def make_service(self, prompt_path=None):
        return ProcurementReviewService(
            llm_client=self.fake_llm,
            prompt_path=prompt_path or self.prompt_path,
            system_prompt="system",
        )

    def test_load_prompt_template_reads_config_file(self):
        self.prompt_path.write_text("自定义评审提示词：{采购需求文件内容}", encoding="utf-8")
        service = self.make_service()

        self.assertEqual(service.load_prompt_template(), "自定义评审提示词：{采购需求文件内容}")

    def test_load_prompt_template_falls_back_when_config_missing(self):
        service = self.make_service(prompt_path=Path(self.temp_dir.name) / "missing.prompt.txt")

        self.assertEqual(service.load_prompt_template(), DEFAULT_PROCUREMENT_REVIEW_PROMPT)

    def test_extract_project_name_from_document_text(self):
        text = "采购项目名称：智慧校园平台建设项目\n采购方式：公开招标\n其他内容"

        project_name = ProcurementReviewService.extract_project_name(text, file_name="fallback.docx")

        self.assertEqual(project_name, "智慧校园平台建设项目")

    def test_extract_procurement_method_from_document_text(self):
        text = "标题：办公设备采购需求\n招标方式：竞争性磋商\n采购内容：设备一批"

        procurement_method = ProcurementReviewService.extract_procurement_method(text)

        self.assertEqual(procurement_method, "竞争性磋商")

    def test_build_review_prompt_fills_document_text(self):
        self.prompt_path.write_text(
            "项目={采购项目名称}\n方式={采购方式}\n正文={采购需求文件内容}",
            encoding="utf-8",
        )
        service = self.make_service()
        project = SimpleNamespace(
            project_code="P-001",
            project_category="服务类",
            department="信息中心",
        )
        document_text = "项目名称：智慧校园平台建设项目\n采购方式：公开招标\n正文内容 ABC"

        prompt = service.build_review_prompt(project, document_text, [], file_name="fallback.docx")

        self.assertIn("项目=智慧校园平台建设项目", prompt)
        self.assertIn("方式=公开招标", prompt)
        self.assertIn("正文内容 ABC", prompt)
        self.assertNotIn("{采购需求文件内容}", prompt)

    def test_review_document_entry_returns_ai_result(self):
        self.prompt_path.write_text("正文={采购需求文件内容}", encoding="utf-8")
        service = self.make_service()
        project = SimpleNamespace(
            project_code="P-001",
            project_category="服务类",
            department="信息中心",
        )

        result = service.review_document(project, "项目：办公设备采购\n采购类型：询价", [], file_name="采购需求.docx")

        self.assertEqual(result["summary"], "入口正常")
        self.assertEqual(self.fake_llm.calls[0]["request_mode"], "AI评审")
        self.assertIn("办公设备采购", self.fake_llm.calls[0]["user_prompt"])

    def test_review_service_entry_delegates_to_procurement_review_module(self):
        fake_review_module = FakeProcurementReviewService()
        review_service = ReviewService.__new__(ReviewService)
        review_service.procurement_review_service = fake_review_module
        project = SimpleNamespace(project_code="P-001")

        result = review_service._invoke_review(
            project,
            "项目名称：办公设备采购",
            [],
            review_type="复审",
            file_name="办公设备采购.docx",
        )

        self.assertEqual(result["summary"], "旧入口正常")
        self.assertEqual(fake_review_module.calls[0]["review_type"], "复审")
        self.assertEqual(fake_review_module.calls[0]["file_name"], "办公设备采购.docx")


if __name__ == "__main__":
    unittest.main()
