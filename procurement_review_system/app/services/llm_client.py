import json
import re
import time
from typing import Dict, List

import requests
from flask import current_app

from app.services.log_service import LogService


class LLMClient:
    """兼容 OpenAI 风格接口的通用客户端。"""

    def __init__(self):
        self.base_url = current_app.config.get("LLM_BASE_URL", "").rstrip("/")
        self.api_key = current_app.config.get("LLM_API_KEY", "")
        self.model = current_app.config.get("LLM_MODEL", "")
        self.timeout = current_app.config.get("LLM_TIMEOUT", 60)
        self.temperature = current_app.config.get("LLM_TEMPERATURE", 0.2)

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    @property
    def mock_enabled(self) -> bool:
        return bool(current_app.config.get("LLM_MOCK_ENABLED", True))

    def chat(self, system_prompt: str, user_prompt: str):
        if not self.enabled:
            if self.mock_enabled:
                content = json.dumps(self._mock_review_result(user_prompt), ensure_ascii=False)
                LogService.record_llm_call(
                    self.model or "mock-review-model",
                    user_prompt[:300],
                    content[:300],
                    True,
                    1,
                    error_message="未配置真实 LLM，已使用 mock 模式返回演示结果。",
                )
                return content
            raise RuntimeError("LLM 未配置，请在 config.ini 中配置 base_url、api_key 和 model，或开启 llm.mock_enabled=true。")

        payload = {
            "model": self.model,
            "temperature": self.temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        start = time.time()
        request_summary = user_prompt[:300]
        try:
            resp = requests.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            duration = int((time.time() - start) * 1000)
            LogService.record_llm_call(self.model, request_summary, str(content)[:300], True, duration)
            return content
        except Exception as exc:  # noqa: BLE001
            duration = int((time.time() - start) * 1000)
            LogService.record_llm_call(self.model, request_summary, "", False, duration, error_message=str(exc)[:500])
            raise

    def review_text(self, system_prompt: str, user_prompt: str):
        response_text = self.chat(system_prompt, user_prompt)
        return self.parse_json_response(response_text)

    def parse_json_response(self, text: str):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            repaired = self._extract_json_object(text)
            if repaired:
                return json.loads(repaired)
            raise ValueError("模型返回内容不是有效 JSON，自动修复失败。")

    def _extract_json_object(self, text: str):
        fenced = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
        if fenced:
            return fenced.group(1)
        match = re.search(r"(\{.*\})", text, re.S)
        if match:
            return match.group(1)
        return None

    def _mock_review_result(self, user_prompt: str) -> Dict[str, object]:
        snippets = self._extract_prompt_snippets(user_prompt)
        issues: List[Dict[str, object]] = []
        compliance_reviews: List[Dict[str, object]] = []
        compliance_points = self._extract_compliance_points(user_prompt)

        if any(keyword in user_prompt for keyword in ["保证金", "履约", "付款", "预算"]):
            issues.append(
                {
                    "issue_no": "1",
                    "dimension": "财务",
                    "section": snippets[0]["section"],
                    "source_text": snippets[0]["source_text"],
                    "problem": "文件中存在资金安排或付款条件表述不够明确的情况，可能导致后续履约和结算争议。",
                    "risk_level": "中",
                    "basis": "采购文件涉及预算控制、付款节点和保证金要求时，应确保金额、条件、退还路径表述完整；当前文本信息不足，建议人工确认。",
                    "suggestion": "补充预算约束、付款触发条件、保证金退还方式及违约责任描述。",
                    "required_fix": True,
                    "confidence": 0.78,
                }
            )

        if any(keyword in user_prompt for keyword in ["资格", "资质", "供应商", "投标"]):
            issues.append(
                {
                    "issue_no": str(len(issues) + 1),
                    "dimension": "法规",
                    "section": snippets[min(1, len(snippets) - 1)]["section"],
                    "source_text": snippets[min(1, len(snippets) - 1)]["source_text"],
                    "problem": "供应商资格条件或响应要求可能存在表述不清、范围过窄或限制竞争的风险。",
                    "risk_level": "高",
                    "basis": "采购文件中的资格条件应与采购需求直接相关，不宜设置明显超出项目实际需要的限制性条款；如依据不足，应建议人工核验。",
                    "suggestion": "逐项核查资格条件是否与项目履约能力直接相关，并删除缺乏必要性的限制性要求。",
                    "required_fix": True,
                    "confidence": 0.84,
                }
            )

        if any(keyword in user_prompt for keyword in ["验收", "审计", "合同", "发票"]):
            issues.append(
                {
                    "issue_no": str(len(issues) + 1),
                    "dimension": "审计",
                    "section": snippets[min(2, len(snippets) - 1)]["section"],
                    "source_text": snippets[min(2, len(snippets) - 1)]["source_text"],
                    "problem": "合同执行、验收留痕或审计支撑材料要求可能不完整，影响后续审计追踪。",
                    "risk_level": "中",
                    "basis": "采购文件应对验收标准、凭证留存和责任界面进行明确约定，以支持后续审计复核。",
                    "suggestion": "增加验收记录、资料归档、付款佐证和责任分工要求。",
                    "required_fix": True,
                    "confidence": 0.76,
                }
            )

        if not issues:
            issues.append(
                {
                    "issue_no": "1",
                    "dimension": "通用",
                    "section": snippets[0]["section"],
                    "source_text": snippets[0]["source_text"],
                    "problem": "文件整体结构基本完整，但部分条款表述较原则化，执行口径仍需进一步细化。",
                    "risk_level": "低",
                    "basis": "依据当前文本，暂未发现明显高风险冲突条款；但由于信息有限，建议结合正式招标控制要求人工复核。",
                    "suggestion": "补充关键定义、时间节点、责任划分和异常处理机制。",
                    "required_fix": False,
                    "confidence": 0.65,
                }
            )

        for point in compliance_points:
            conclusion = "通过"
            problem = "未发现明显偏离该合规点要求的表述。"
            matched = False
            risk_level = point.get("risk_level_default", "中")
            source_text = snippets[0]["source_text"]
            if point["dimension"] == "法规" and any(keyword in user_prompt for keyword in ["资格", "资质", "品牌", "供应商"]):
                conclusion = "不通过"
                matched = True
                risk_level = "高"
                problem = "资格或限制性条款存在倾向性风险。"
            elif point["dimension"] == "财务" and any(keyword in user_prompt for keyword in ["保证金", "付款", "预算", "结算"]):
                conclusion = "存疑"
                matched = True
                risk_level = "中"
                problem = "财务约束条款存在表述不清，需要补充明确。"
            elif point["dimension"] == "审计" and any(keyword in user_prompt for keyword in ["验收", "审计", "档案", "发票"]):
                conclusion = "存疑"
                matched = True
                risk_level = "中"
                problem = "审计留痕和验收资料要求可能不完整。"

            compliance_reviews.append(
                {
                    "point_code": point["point_code"],
                    "point_name": point["point_name"],
                    "dimension": point["dimension"],
                    "matched": matched,
                    "source_text": source_text,
                    "conclusion": conclusion,
                    "problem": problem,
                    "risk_level": risk_level,
                    "basis": point.get("basis_reference") or "依据不足，建议人工确认",
                    "suggestion": point.get("prompt_hint") or "建议结合制度要求进一步人工核验并优化表述。",
                    "required_fix": conclusion in {"不通过", "存疑"},
                    "confidence": 0.72 if conclusion == "通过" else 0.83,
                }
            )

        summary = "系统已使用内置 mock 模式完成演示评审，结果仅用于联调和流程验证。"
        return {"summary": summary, "issues": issues, "compliance_reviews": compliance_reviews}

    def _extract_prompt_snippets(self, user_prompt: str) -> List[Dict[str, str]]:
        lines = [line.strip() for line in user_prompt.splitlines() if line.strip()]
        document_lines = []
        collecting = False
        for line in lines:
            if line.startswith("待评审文本如下："):
                collecting = True
                continue
            if collecting:
                if line.startswith("请返回："):
                    break
                document_lines.append(line)

        if not document_lines:
            document_lines = ["采购文件正文未提供有效内容。"]

        snippets = []
        for index, line in enumerate(document_lines[:3], start=1):
            snippets.append(
                {
                    "section": "段落{0}".format(index),
                    "source_text": line[:120],
                }
            )
        return snippets

    def _extract_compliance_points(self, user_prompt: str) -> List[Dict[str, str]]:
        points = []
        collecting = False
        current: Dict[str, str] = {}
        for raw_line in user_prompt.splitlines():
            line = raw_line.rstrip()
            if line.startswith("合规点清单如下："):
                collecting = True
                continue
            if collecting and line.startswith("待评审文本如下："):
                break
            if not collecting:
                continue
            stripped = line.strip()
            if not stripped:
                continue
            if re.match(r"^\d+\.\s+编码：", stripped):
                if current.get("point_code"):
                    points.append(current)
                current = {"point_code": stripped.split("编码：", 1)[1].strip()}
            elif "：" in stripped and current:
                key, value = stripped.split("：", 1)
                field_map = {
                    "名称": "point_name",
                    "维度": "dimension",
                    "依据": "basis_reference",
                    "提示": "prompt_hint",
                    "默认风险等级": "risk_level_default",
                }
                mapped_key = field_map.get(key.strip())
                if mapped_key:
                    current[mapped_key] = value.strip()
        if current.get("point_code"):
            points.append(current)
        return points
