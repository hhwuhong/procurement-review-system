PROCUREMENT_METHODS = ["库内供应商", "公开招标", "电商采购", "邀请招标", "竞争性谈判", "竞争性磋商", "单一来源", "询价采购"]
RISK_LEVELS = ["高", "中", "低"]
RECTIFICATION_STATUSES = ["已整改", "部分整改", "不采纳", "无法整改"]
REVIEW_DIMENSIONS = ["财务", "法规", "审计", "通用"]
COMPLIANCE_DIMENSIONS = ["财务", "审计", "法规"]
COMPLIANCE_CONCLUSIONS = ["符合要求", "建议修改", "建议补充", "需人工确认"]
COMPLIANCE_LEGACY_CONCLUSION_MAP = {
    "通过": "符合要求",
    "不通过": "建议修改",
    "未提及": "建议补充",
    "存疑": "需人工确认",
}
COMPLIANCE_CONCLUSION_LABELS = {
    **{item: item for item in COMPLIANCE_CONCLUSIONS},
    **COMPLIANCE_LEGACY_CONCLUSION_MAP,
}
COMPLIANCE_CONCLUSION_FILTER_GROUPS = {
    "符合要求": {"符合要求", "通过"},
    "建议修改": {"建议修改", "不通过"},
    "建议补充": {"建议补充", "未提及"},
    "需人工确认": {"需人工确认", "存疑"},
}
COMPLIANCE_CONCLUSION_HELP = {
    "符合要求": "文件已明确覆盖该合规点，AI 未发现明显偏离。",
    "建议修改": "文件已有相关表述，但存在明确缺陷、冲突或风险，应优先修改。",
    "建议补充": "未找到足以覆盖该合规点的内容，建议补充相关条款。",
    "需人工确认": "文本证据不足或条款边界不清，AI 不直接判断，需评审人员确认。",
}
HIGHLIGHT_FILTERS = ["全部", "财务", "审计", "法规"]
HIGHLIGHT_COLOR_MAP = {
    "财务": "#f59e0b",
    "审计": "#3b82f6",
    "法规": "#ef4444",
    "通用": "#6b7280",
}

ROLE_LABELS = {
    "admin": "系统管理员",
    "purchaser": "采购员",
    "purchase_admin": "采购管理员",
    "finance_reviewer": "财务评审员",
    "legal_reviewer": "法规评审员",
    "audit_reviewer": "审计评审员",
}

PROJECT_SOURCE_TYPES = {
    "manual": "手动录入",
    "excel": "Excel 导入",
    "jdy": "简道云",
}

PROCUREMENT_TYPE_LABELS = {
    "internal_supplier": "库内供应商",
    "public_bidding": "公开招标",
    "ecommerce": "电商采购",
}

PROCUREMENT_TYPE_OPTIONS = list(PROCUREMENT_TYPE_LABELS.keys())
COMPLIANCE_PROCUREMENT_TYPE_OPTIONS = list(PROCUREMENT_TYPE_LABELS.values())

WORKFLOW_ACTIVE_STATUS_LABELS = {
    "draft": "草稿",
    "pending_review": "待AI预审",
    "ai_pre_reviewing": "AI预审中",
    "ai_pre_review_failed": "AI预审失败",
    "pending_assignment": "待分派",
    "finance_reviewing": "人工评审中",
    "legal_reviewing": "人工评审中",
    "audit_reviewing": "人工评审中",
    "waiting_revision": "待修改",
    "waiting_audit_confirm": "待确认",
    "waiting_admin_confirm": "待确认",
    "completed": "已完成",
}

WORKFLOW_LEGACY_STATUS_LABELS = {
    "reviewed": "已完成",
    "archived": "已完成",
    "rejected": "待修改",
}

WORKFLOW_STATUS_LABELS = {
    **WORKFLOW_ACTIVE_STATUS_LABELS,
    **WORKFLOW_LEGACY_STATUS_LABELS,
}

WORKFLOW_STATUS_FILTER_LABELS = {
    "draft": "草稿",
    "pending_review": "待AI预审",
    "ai_pre_reviewing": "AI预审中",
    "ai_pre_review_failed": "AI预审失败",
    "pending_assignment": "待分派",
    "reviewing": "人工评审中",
    "waiting_revision": "待修改",
    "waiting_confirm": "待确认",
    "completed": "已完成",
}

WORKFLOW_STATUS_FILTER_GROUPS = {
    "draft": {"draft"},
    "pending_review": {"pending_review"},
    "ai_pre_reviewing": {"ai_pre_reviewing"},
    "ai_pre_review_failed": {"ai_pre_review_failed"},
    "pending_assignment": {"pending_assignment"},
    "reviewing": {"finance_reviewing", "legal_reviewing", "audit_reviewing"},
    "waiting_revision": {"waiting_revision", "rejected"},
    "waiting_confirm": {"waiting_audit_confirm", "waiting_admin_confirm"},
    "completed": {"completed", "reviewed", "archived"},
}

WORKFLOW_STATUS_UPDATE_LABELS = {
    "draft": "草稿",
    "pending_review": "待AI预审",
    "ai_pre_review_failed": "AI预审失败",
    "pending_assignment": "待分派",
    "waiting_revision": "待修改",
    "waiting_admin_confirm": "待最终确认",
    "completed": "已完成",
}

PROJECT_STATUSES = list(WORKFLOW_STATUS_FILTER_LABELS.values())

WORKFLOW_NODE_LABELS = {
    "draft": "采购员",
    "pending_review": "采购管理员",
    "ai_pre_reviewing": "AI预审",
    "ai_pre_review_failed": "采购管理员",
    "pending_assignment": "采购管理员",
    "finance_reviewing": "财务评审员",
    "legal_reviewing": "法规评审员",
    "audit_reviewing": "审计评审员",
    "waiting_revision": "采购员",
    "waiting_audit_confirm": "审计评审员",
    "waiting_admin_confirm": "采购管理员",
    "reviewed": "已结束",
    "completed": "已结束",
    "archived": "已结束",
    "rejected": "采购员",
}

WORKFLOW_STATUS_SEQUENCE = [
    "draft",
    "pending_review",
    "ai_pre_reviewing",
    "ai_pre_review_failed",
    "pending_assignment",
    "finance_reviewing",
    "legal_reviewing",
    "audit_reviewing",
    "waiting_revision",
    "waiting_audit_confirm",
    "waiting_admin_confirm",
    "completed",
]


def resolve_workflow_status_filter(status_key: str) -> set[str]:
    if not status_key:
        return set()
    if status_key in WORKFLOW_STATUS_FILTER_GROUPS:
        return WORKFLOW_STATUS_FILTER_GROUPS[status_key]
    if status_key in WORKFLOW_STATUS_LABELS:
        return {status_key}
    return set()


def normalize_compliance_conclusion(value: str) -> str:
    conclusion = str(value or "").strip()
    if conclusion in COMPLIANCE_CONCLUSIONS:
        return conclusion
    if conclusion in COMPLIANCE_LEGACY_CONCLUSION_MAP:
        return COMPLIANCE_LEGACY_CONCLUSION_MAP[conclusion]
    return "需人工确认"


def resolve_compliance_conclusion_filter(conclusion: str) -> set[str]:
    normalized = normalize_compliance_conclusion(conclusion)
    return COMPLIANCE_CONCLUSION_FILTER_GROUPS.get(normalized, {normalized})

REVIEW_ROLE_TO_DIMENSION = {
    "finance_reviewer": "财务",
    "legal_reviewer": "法规",
    "audit_reviewer": "审计",
}

REVIEW_ROLE_ORDER = ["finance_reviewer", "legal_reviewer", "audit_reviewer"]
REVIEW_ROLE_STATUS_MAP = {
    "finance_reviewer": "finance_reviewing",
    "legal_reviewer": "legal_reviewing",
    "audit_reviewer": "audit_reviewing",
}
REVIEW_CONCLUSIONS = ["同意", "修改后通过", "退回修改"]
ASSIGNMENT_STATUSES = ["待处理", "已提交", "已完成"]
AUDIT_CONFIRM_CONCLUSIONS = ["同意", "不同意"]
REVIEWER_DECISIONS = ["确认", "修改", "驳回", "新增"]
AI_PRE_REVIEW_ITEM_TYPES = {
    "issue": "预审问题",
    "compliance": "合规点审查",
}
