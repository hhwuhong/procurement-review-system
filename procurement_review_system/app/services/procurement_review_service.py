from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from flask import current_app

from app.services.llm_client import LLMClient


DEFAULT_PROCUREMENT_REVIEW_PROMPT = """AI采购需求文件评审提示词
你是一名专业的采购文件评审专家，熟悉政府采购、企业采购、招投标合规审查、需求管理、技术规范评审和供应商公平竞争原则。
请根据我提供的采购需求文件内容，按照以下流程进行系统化评审。
评审目标是识别文件中的合规风险、需求不清、限制竞争、技术参数不合理、评分标准不公平、商务条款缺陷、验收标准不完整等问题，并提出可执行的修改建议。

一、评审输入
请评审以下采购需求文件：
【采购项目名称】
{采购项目名称}
【采购方式】
{采购方式}
【采购需求文件内容】
{采购需求文件内容}

二、评审流程
请按照以下步骤进行评审。
第一步：文件完整性审查
请检查采购需求文件是否包含以下必要内容：
    •   项目背景与采购目标
    •   采购范围与服务/货物/工程内容
    •   技术参数或服务要求
    •   商务要求
    •   交付时间、地点和方式
    •   验收标准和验收流程
    •   付款方式
    •   售后服务或运维要求
    •   供应商资格条件
    •   评分标准或评审办法
    •   合同主要条款
    •   风险责任和违约责任
请指出缺失项、表述不完整项，并说明可能造成的采购风险。

第二步：合规性审查
请重点检查文件中是否存在以下问题：
    •   是否存在违反公平竞争原则的条款
    •   是否存在指定品牌、型号、厂家、专利、技术路线的倾向性描述
    •   是否存在以不合理条件限制或排斥潜在供应商的内容
    •   是否存在资格条件设置过高、过细或与项目无关的问题
    •   是否存在要求供应商提供特定地区、特定行业、特定客户案例的不合理要求
    •   是否存在将非必要资质、证书、奖项作为强制条件的问题
    •   是否存在评分标准主观性过强、无法量化的问题
    •   是否存在技术参数明显指向特定产品或供应商的问题
请逐条列出需要修改的条款、对应合规点和修改建议，不要进行高 / 中 / 低风险分级。

第三步：采购需求合理性审查
请检查采购需求是否清晰、合理、可执行：
    •   采购目标是否明确
    •   需求描述是否完整
    •   技术指标是否与实际业务目标匹配
    •   参数是否过高、过低或缺乏依据
    •   是否存在“先进、优质、稳定、成熟、行业领先”等无法量化描述
    •   是否存在需求边界不清的问题
    •   是否存在交付成果不明确的问题
    •   是否存在验收依据不足的问题
    •   是否存在后续实施争议风险
请对不合理内容提出修改建议。

第四步：技术参数审查
请检查技术参数是否存在以下问题：
    •   参数是否具有唯一指向性
    •   是否存在非必要的尺寸、性能、配置、接口、架构限定
    •   是否要求特定软硬件环境但未说明业务必要性
    •   是否缺少“或优于”“或同等水平”等开放性表述
    •   是否缺少测试方法、证明材料或验收标准
    •   是否存在无法客观验证的技术要求
    •   是否存在多个参数组合后排斥大多数供应商的情况
请将问题参数整理为表格，包含：
    •   原文条款
    •   问题类型
    •   风险说明
    •   修改建议

第五步：商务条款审查
请检查商务要求是否合理：
    •   交付周期是否可实现
    •   付款条件是否清晰
    •   质保期或服务期是否合理
    •   售后响应时间是否可执行
    •   违约责任是否对等
    •   是否存在明显偏向采购人的单方责任条款
    •   是否存在供应商无法合理承担的无限责任
    •   是否明确知识产权、保密、安全、数据归属等事项
请指出商务风险，并提出优化建议。

第六步：评分标准审查
如文件包含评分办法，请重点审查：
    •   分值设置是否合理
    •   技术分、商务分、价格分比例是否适当
    •   评分项是否与采购需求直接相关
    •   是否存在重复评分
    •   是否存在以证书、奖项、案例数量等变相限制供应商的问题
    •   是否存在主观评分但缺少评分细则的问题
    •   是否存在“优秀、良好、一般”等模糊评分描述
    •   是否存在价格分计算方式不清或不合理的问题
请输出评分标准问题清单，并给出优化后的评分建议。

第七步：验收标准审查
请检查验收要求是否具备可操作性：
    •   是否明确验收主体
    •   是否明确验收时间
    •   是否明确验收依据
    •   是否明确验收流程
    •   是否明确验收材料
    •   是否明确不合格处理方式
    •   是否明确整改期限
    •   是否明确最终交付成果
请指出验收标准中的缺陷，并给出可量化、可执行的修改建议。

第八步：问题汇总与整改优先级
请将所有发现的问题进行汇总，并按照必须修改、建议修改、可优化分类。
输出格式如下：
序号
问题位置
问题类型
问题说明
修改建议

三、最终输出要求
请按照以下结构输出评审结果：
    •   总体评审结论
简要判断该采购需求文件是否基本可用，是否需要重大修改。
    •   主要风险摘要
用简洁语言概括最重要的3至5项风险。
    •   详细问题清单
使用表格列出需修改段落、对应合规点、问题说明和修改建议。
    •   重点条款修改建议
对必须修改或建议修改的条款给出建议改写文本。
    •   完整性补充建议
说明文件还应补充哪些内容。
    •   合规性优化建议
从公平竞争、参数设置、评分标准、供应商资格等方面提出优化建议。
    •   最终整改优先级
按“必须修改 / 建议修改 / 可优化”分类输出。

四、评审要求
请注意：
    •   不要泛泛而谈，必须结合原文具体条款进行分析。
    •   每个问题都要说明“为什么有风险”。
    •   修改建议要具体、可执行。
    •   对存在限制竞争嫌疑的内容要重点提示。
    •   对模糊表述要建议改为可量化、可验收的表述。
    •   不确定是否违规时，请标记为“疑似风险”，并说明需要采购人补充依据。
    •   不要直接替采购人确定违法结论，只做风险提示和专业评审建议。
    •   输出语言应正式、审慎、适合作为采购文件内部审查意见。

五、可选增强要求
如果文件内容较长，请先完成以下动作：
    •   先提取采购需求文件的结构目录。
    •   再识别采购对象类型：货物 / 服务 / 工程 / 信息化项目 / 运维项目 / 咨询服务 / 其他。
    •   然后按对应类型进行专项评审。
    •   最后输出完整评审报告。
请开始评审。"""


class ProcurementReviewService:
    """采购需求文件 AI 评审模块。"""

    PROMPT_FILENAME = "procurement-review.prompt.txt"
    COMMON_PROCUREMENT_METHODS = (
        "公开招标",
        "邀请招标",
        "竞争性磋商",
        "竞争性谈判",
        "询价",
        "单一来源",
    )
    UNKNOWN_PROJECT_NAME = "未识别项目名称"
    UNKNOWN_PROCUREMENT_METHOD = "未识别采购方式"

    def __init__(
        self,
        *,
        llm_client: Optional[LLMClient] = None,
        prompt_path: Optional[str | Path] = None,
        system_prompt: Optional[str] = None,
    ):
        self.llm_client = llm_client or LLMClient()
        self.prompt_path = Path(prompt_path) if prompt_path else None
        self.system_prompt = system_prompt if system_prompt is not None else self._load_system_prompt()

    def review_document(
        self,
        project,
        document_text: str,
        compliance_points: list,
        *,
        review_type: str = "初审",
        file_name: str = "",
    ) -> dict:
        user_prompt = self.build_review_prompt(
            project,
            document_text,
            compliance_points,
            review_type=review_type,
            file_name=file_name,
        )
        request_mode = "AI复审" if review_type == "复审" else "AI评审"
        last_error = None
        for _ in range(2):
            try:
                return self.llm_client.review_text(self.system_prompt, user_prompt, request_mode=request_mode)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        raise RuntimeError(f"智能评审失败：{last_error}")

    def build_review_prompt(
        self,
        project,
        document_text: str,
        compliance_points: list,
        *,
        review_type: str = "初审",
        file_name: str = "",
    ) -> str:
        extracted = self.extract_review_inputs(document_text, file_name=file_name)
        rendered_review_prompt = self.render_prompt(self.load_prompt_template(), extracted)
        compatibility_prompt = self._build_compatibility_prompt(
            project,
            compliance_points,
            review_type=review_type,
            extracted=extracted,
        )
        return f"{rendered_review_prompt}\n\n{compatibility_prompt}".strip()

    def load_prompt_template(self) -> str:
        prompt_path = self._resolve_prompt_path()
        try:
            content = prompt_path.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            self._log_prompt_fallback(f"提示词配置文件不存在：{prompt_path}")
            return DEFAULT_PROCUREMENT_REVIEW_PROMPT
        except OSError as exc:
            self._log_prompt_fallback(f"提示词配置文件读取失败：{prompt_path}，错误：{exc}")
            return DEFAULT_PROCUREMENT_REVIEW_PROMPT
        if not content:
            self._log_prompt_fallback(f"提示词配置文件为空：{prompt_path}")
            return DEFAULT_PROCUREMENT_REVIEW_PROMPT
        return content

    def extract_review_inputs(self, document_text: str, *, file_name: str = "") -> dict:
        text = str(document_text or "")
        return {
            "采购项目名称": self.extract_project_name(text, file_name=file_name),
            "采购方式": self.extract_procurement_method(text),
            "采购需求文件内容": text,
        }

    @classmethod
    def extract_project_name(cls, document_text: str, *, file_name: str = "") -> str:
        text = cls._normalize_text(document_text)
        field_value = cls._extract_field_value(
            text,
            ("采购项目名称", "项目名称", "项目", "标题"),
        )
        if field_value:
            return field_value

        heading = cls._infer_project_name_from_heading(text)
        if heading:
            return heading

        filename_name = cls._infer_project_name_from_filename(file_name)
        if filename_name:
            return filename_name

        return cls.UNKNOWN_PROJECT_NAME

    @classmethod
    def extract_procurement_method(cls, document_text: str) -> str:
        text = cls._normalize_text(document_text)
        field_value = cls._extract_field_value(
            text,
            ("采购方式", "招标方式", "采购类型"),
        )
        method = cls._recognize_procurement_method(field_value)
        if method:
            return method
        method = cls._recognize_procurement_method(text)
        return method or cls.UNKNOWN_PROCUREMENT_METHOD

    @staticmethod
    def render_prompt(prompt_template: str, values: dict) -> str:
        rendered = prompt_template or DEFAULT_PROCUREMENT_REVIEW_PROMPT
        replacements = {
            "{采购项目名称}": values.get("采购项目名称", ""),
            "{采购方式}": values.get("采购方式", ""),
            "{采购需求文件内容}": values.get("采购需求文件内容", ""),
            "{填写项目名称}": values.get("采购项目名称", ""),
            "{公开招标 / 邀请招标 / 竞争性磋商 / 询价 / 单一来源 / 其他}": values.get("采购方式", ""),
            "{粘贴采购需求文件全文}": values.get("采购需求文件内容", ""),
        }
        for placeholder, value in replacements.items():
            rendered = rendered.replace(placeholder, str(value))
        return rendered

    @staticmethod
    def _normalize_text(document_text: str) -> str:
        return str(document_text or "").replace("\r\n", "\n").replace("\r", "\n")

    @classmethod
    def _extract_field_value(cls, text: str, labels: tuple[str, ...]) -> str:
        label_pattern = "|".join(re.escape(label) for label in labels)
        pattern = re.compile(
            rf"^\s*(?:【)?(?:{label_pattern})(?:】)?\s*[:：]\s*(?P<value>.+?)\s*$",
            re.M,
        )
        for match in pattern.finditer(text):
            value = cls._clean_extracted_value(match.group("value"))
            if value:
                return value
        standalone_pattern = re.compile(rf"^\s*(?:【)?(?:{label_pattern})(?:】)?\s*[:：]?\s*$")
        lines = text.splitlines()
        for index, line in enumerate(lines[:-1]):
            if not standalone_pattern.match(line):
                continue
            for next_line in lines[index + 1 : index + 4]:
                value = cls._clean_extracted_value(next_line)
                if value:
                    return value
        return ""

    @classmethod
    def _clean_extracted_value(cls, value: str) -> str:
        cleaned = str(value or "").strip().strip("【】[]()（）")
        cleaned = re.split(r"\s{2,}|\t", cleaned, maxsplit=1)[0].strip()
        return cleaned[:120]

    @classmethod
    def _infer_project_name_from_heading(cls, text: str) -> str:
        for line in [item.strip() for item in text.splitlines()[:12]]:
            if not line or len(line) > 120:
                continue
            if line in {"目录", "采购需求", "采购需求文件", "采购文件", "需求说明"}:
                continue
            if "项目编号" in line or "采购方式" in line or "采购类型" in line:
                continue
            if "项目" in line or "采购" in line:
                return cls._clean_extracted_value(line)
        return ""

    @staticmethod
    def _infer_project_name_from_filename(file_name: str) -> str:
        if not file_name:
            return ""
        name = Path(file_name).stem.strip()
        name = re.sub(r"[_\-]*(采购需求文件|采购需求书|需求文件|采购文件)$", "", name).strip("_- ")
        return name[:120]

    @classmethod
    def _recognize_procurement_method(cls, text: str) -> str:
        if not text:
            return ""
        for method in cls.COMMON_PROCUREMENT_METHODS:
            if method in text:
                return method
        return ""

    def _build_compatibility_prompt(
        self,
        project,
        compliance_points: list,
        *,
        review_type: str,
        extracted: dict,
    ) -> str:
        project_name = extracted.get("采购项目名称") or getattr(project, "display_name", "") or getattr(project, "name", "")
        procurement_method = extracted.get("采购方式") or getattr(project, "procurement_method", "")
        return f"""系统结构化输出要求：
当前系统需要继续沿用既有 AI 评审结果格式。请将上方采购需求文件评审结果映射为合法 JSON，并且只能输出 JSON，不要输出 Markdown、表格文本或额外解释。

评审类型：{review_type}
项目名称：{project_name}
项目编号：{getattr(project, "project_code", "")}
采购方式：{procurement_method}
项目类别：{getattr(project, "project_category", "")}
申报部门：{getattr(project, "department", "")}

合规点清单如下：
{self._build_compliance_points_block(compliance_points)}

JSON 顶层结构必须包含：
- summary: string
- issues: array
- compliance_reviews: array

issues 中每个对象必须包含：
- issue_no
- dimension
- section
- source_text
- problem
- basis
- suggestion
- required_fix
- confidence

compliance_reviews 中每个对象必须包含：
- point_code
- point_name
- dimension
- matched
- source_text
- conclusion
- problem
- basis
- suggestion
- required_fix
- confidence

字段取值要求：
- issue.dimension 仅允许：财务、法规、审计、通用。
- compliance_reviews.dimension 仅允许：财务、法规、审计。
- conclusion 仅允许：符合要求、建议修改、建议补充、需人工确认。
- conclusion 判定边界：
  - 符合要求：文件已明确覆盖该合规点，AI 未发现明显偏离或缺失。
  - 建议修改：文件已有相关表述，但存在明确缺陷、冲突、限制性或执行问题。
  - 建议补充：未找到足以覆盖该合规点的内容，应补充相关条款。
  - 需人工确认：文本证据不足、表述边界不清或需结合外部材料判断。
- 如果某合规点在文档中完全未覆盖，可返回 matched=false、conclusion=建议补充。
- 如果未发现明显问题，也必须返回 summary，并让 issues 返回空数组；仍需对每个合规点给出 compliance_reviews 结果。
- 不要输出或判断高、中、低风险等级；如接口兼容字段必须存在，统一填“中”。"""

    @staticmethod
    def _build_compliance_points_block(compliance_points: list) -> str:
        if not compliance_points:
            return "当前项目未匹配到启用的合规点，请先按通用规则审查，并将 compliance_reviews 返回空数组。"
        blocks = []
        for index, point in enumerate(compliance_points, start=1):
            blocks.append(
                "\n".join(
                    [
                        f"{index}. 编码：{point.point_code}",
                        f"   名称：{point.point_name}",
                        f"   维度：{point.dimension}",
                        f"   分类：{point.category or '未分类'}",
                        f"   适用采购方式：{point.applicable_procurement_type or '全部'}",
                        f"   适用项目类别：{point.applicable_project_type or '全部'}",
                        f"   检查内容：{point.check_content}",
                        f"   审查关注点：{point.review_focus or '无'}",
                        f"   依据：{point.basis_reference or '依据不足，建议人工确认'}",
                        f"   提示：{point.prompt_hint or '无'}",
                        f"   默认必须整改：{'是' if point.required_fix_default else '否'}",
                        f"   关键词：{point.keywords or '无'}",
                    ]
                )
            )
        return "\n\n".join(blocks)

    def _resolve_prompt_path(self) -> Path:
        if self.prompt_path:
            return self.prompt_path
        return Path(current_app.root_path) / "prompts" / self.PROMPT_FILENAME

    @staticmethod
    def _load_system_prompt() -> str:
        prompt_path = Path(current_app.root_path) / "prompts" / "review_system_prompt.txt"
        try:
            content = prompt_path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            current_app.logger.warning(
                "[采购文件AI评审] 系统提示词读取失败：%s，使用内置 JSON 输出约束。错误：%s",
                prompt_path,
                exc,
            )
            return "你是采购文件智能评审系统中的专业审查员。输出必须为中文，且只能输出合法 JSON。"
        if not content:
            current_app.logger.warning(
                "[采购文件AI评审] 系统提示词为空：%s，使用内置 JSON 输出约束。",
                prompt_path,
            )
            return "你是采购文件智能评审系统中的专业审查员。输出必须为中文，且只能输出合法 JSON。"
        return content

    @staticmethod
    def _log_prompt_fallback(message: str) -> None:
        current_app.logger.warning("[采购文件AI评审] %s，使用内置默认提示词。", message)
