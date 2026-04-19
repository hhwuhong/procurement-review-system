PROJECT_STATUSES = ["草稿", "待评审", "AI预审中", "AI预审失败", "待分派", "财务评审中", "法规评审中", "审计评审中", "待采购员修改", "待审计确认", "待采购管理员确认", "已评审", "已完成", "已归档", "退回修改"]
PROCUREMENT_METHODS = ["库内供应商", "公开招标", "电商采购", "邀请招标", "竞争性谈判", "竞争性磋商", "单一来源", "询价采购"]
RISK_LEVELS = ["高", "中", "低"]
RECTIFICATION_STATUSES = ["已整改", "部分整改", "不采纳", "无法整改"]
REVIEW_DIMENSIONS = ["财务", "法规", "审计", "通用"]
COMPLIANCE_DIMENSIONS = ["财务", "审计", "法规"]
COMPLIANCE_CONCLUSIONS = ["通过", "不通过", "存疑", "未提及"]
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

WORKFLOW_STATUS_LABELS = {
    "draft": "草稿",
    "pending_review": "待评审",
    "ai_pre_reviewing": "AI预审中",
    "ai_pre_review_failed": "AI预审失败",
    "pending_assignment": "待分派",
    "finance_reviewing": "财务评审中",
    "legal_reviewing": "法规评审中",
    "audit_reviewing": "审计评审中",
    "waiting_revision": "待采购员修改",
    "waiting_audit_confirm": "待审计确认",
    "waiting_admin_confirm": "待采购管理员确认",
    "reviewed": "已评审",
    "completed": "已完成",
    "archived": "已归档",
    "rejected": "退回修改",
}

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
    "reviewed",
    "completed",
    "archived",
    "rejected",
]

REVIEW_ROLE_TO_DIMENSION = {
    "finance_reviewer": "财务",
    "legal_reviewer": "法规",
    "audit_reviewer": "审计",
}

REVIEW_ROLE_ORDER = ["finance_reviewer", "legal_reviewer", "audit_reviewer"]
REVIEW_CONCLUSIONS = ["同意", "修改后通过", "退回修改"]
ASSIGNMENT_STATUSES = ["待处理", "已提交", "已完成"]
AUDIT_CONFIRM_CONCLUSIONS = ["同意", "不同意"]
REVIEWER_DECISIONS = ["确认", "修改", "驳回", "新增"]
AI_PRE_REVIEW_ITEM_TYPES = {
    "issue": "预审问题",
    "compliance": "合规点审查",
}
