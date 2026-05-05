from __future__ import annotations

from datetime import datetime

from werkzeug.security import generate_password_hash

from app.extensions import db
from app.utils.crypto import decrypt_text, encrypt_text


class TimestampMixin:
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class UserRole(db.Model):
    __tablename__ = "user_roles"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    role_id = db.Column(db.Integer, db.ForeignKey("roles.id"), nullable=False)


class Role(TimestampMixin, db.Model):
    __tablename__ = "roles"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    description = db.Column(db.String(255))


class User(TimestampMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(100), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    department = db.Column(db.String(100))
    phone = db.Column(db.String(30))
    email = db.Column(db.String(100))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    roles = db.relationship("Role", secondary="user_roles", backref=db.backref("users", lazy="dynamic"))

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password, method="pbkdf2:sha256")

    def has_role(self, role_name: str) -> bool:
        return any(role.name == role_name for role in self.roles)


class Project(TimestampMixin, db.Model):
    __tablename__ = "projects"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    project_name = db.Column(db.String(200), index=True)
    project_code = db.Column(db.String(100), unique=True, nullable=False, index=True)
    procurement_type = db.Column(db.String(50), default="public_bidding", nullable=False, index=True)
    source_type = db.Column(db.String(20), default="manual", nullable=False, index=True)
    source_data_id = db.Column(db.String(100), index=True)
    category_level1 = db.Column(db.String(200))
    applicant = db.Column(db.String(100))
    project_date = db.Column(db.DateTime, index=True)
    procurement_method = db.Column(db.String(100), nullable=False)
    project_category = db.Column(db.String(100), nullable=False)
    budget_amount = db.Column(db.Numeric(14, 2), default=0)
    department = db.Column(db.String(100), nullable=False)
    operator_name = db.Column(db.String(100), nullable=False)
    approval_ref_no = db.Column(db.String(100))
    contact_phone = db.Column(db.String(30))
    description = db.Column(db.Text)
    status = db.Column(db.String(50), nullable=False, default="草稿", index=True)
    current_status = db.Column(db.String(50), default="draft", nullable=False, index=True)
    current_node = db.Column(db.String(50), default="采购员", nullable=False)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)
    deleted_at = db.Column(db.DateTime)
    deleted_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    revision_assignee_id = db.Column(db.Integer, db.ForeignKey("users.id"))

    files = db.relationship("ProjectFile", backref="project", lazy=True, cascade="all, delete-orphan")
    review_batches = db.relationship("ReviewBatch", backref="project", lazy=True, cascade="all, delete-orphan")
    ai_pre_reviews = db.relationship("AiPreReview", backref="project", lazy=True, cascade="all, delete-orphan")
    import_logs = db.relationship("ProjectImportLog", backref="project", lazy=True)
    review_assignments = db.relationship("ReviewAssignment", backref="project", lazy=True, cascade="all, delete-orphan")
    review_records = db.relationship("ReviewRecord", backref="project", lazy=True, cascade="all, delete-orphan")
    workflow_logs = db.relationship("WorkflowLog", backref="project", lazy=True, cascade="all, delete-orphan")
    workflow_config = db.relationship("ProjectWorkflowConfig", backref="project", uselist=False, cascade="all, delete-orphan")
    internal_supplier_ext = db.relationship(
        "ProjectTypeInternalSupplierExt",
        backref="project",
        uselist=False,
        cascade="all, delete-orphan",
    )
    public_bidding_ext = db.relationship(
        "ProjectTypePublicBiddingExt",
        backref="project",
        uselist=False,
        cascade="all, delete-orphan",
    )
    ecommerce_ext = db.relationship(
        "ProjectTypeEcommerceExt",
        backref="project",
        uselist=False,
        cascade="all, delete-orphan",
    )

    @property
    def display_name(self) -> str:
        return self.project_name or self.name

    def sync_legacy_fields(self):
        if self.project_name:
            self.name = self.project_name
        else:
            self.project_name = self.name


class ProjectFile(TimestampMixin, db.Model):
    __tablename__ = "project_files"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    file_name = db.Column(db.String(255), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    file_type = db.Column(db.String(50), nullable=False)  # main/attachment/revision
    file_ext = db.Column(db.String(20), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    version_no = db.Column(db.Integer, default=1, nullable=False)
    is_current = db.Column(db.Boolean, default=True, nullable=False)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    uploaded_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    remark = db.Column(db.String(255))

    parsed_document = db.relationship("ParsedDocument", backref="project_file", uselist=False, cascade="all, delete-orphan")


class ParsedDocument(TimestampMixin, db.Model):
    __tablename__ = "parsed_documents"
    id = db.Column(db.Integer, primary_key=True)
    project_file_id = db.Column(db.Integer, db.ForeignKey("project_files.id"), nullable=False, unique=True)
    text_content = db.Column(db.Text)
    sections_json = db.Column(db.Text)
    paragraphs_json = db.Column(db.Text)
    display_html = db.Column(db.Text)
    metadata_json = db.Column(db.Text)
    warnings_json = db.Column(db.Text)
    parser_name = db.Column(db.String(100))
    is_scanned_hint = db.Column(db.Boolean, default=False, nullable=False)


class ReviewBatch(TimestampMixin, db.Model):
    __tablename__ = "review_batches"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    project_file_id = db.Column(db.Integer, db.ForeignKey("project_files.id"), nullable=False)
    batch_no = db.Column(db.String(50), nullable=False, unique=True, index=True)
    review_type = db.Column(db.String(20), default="初审", nullable=False)
    source_batch_id = db.Column(db.Integer, db.ForeignKey("review_batches.id"))
    status = db.Column(db.String(50), default="处理中", nullable=False)
    summary = db.Column(db.Text)
    conclusion = db.Column(db.Text)
    total_issues = db.Column(db.Integer, default=0)
    high_risk_count = db.Column(db.Integer, default=0)
    medium_risk_count = db.Column(db.Integer, default=0)
    low_risk_count = db.Column(db.Integer, default=0)
    compliance_total_count = db.Column(db.Integer, default=0)
    compliance_pass_count = db.Column(db.Integer, default=0)
    compliance_fail_count = db.Column(db.Integer, default=0)
    compliance_doubt_count = db.Column(db.Integer, default=0)
    compliance_unmentioned_count = db.Column(db.Integer, default=0)
    error_message = db.Column(db.String(500))
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    project_file = db.relationship("ProjectFile", lazy="joined")
    issues = db.relationship("ReviewIssue", backref="review_batch", lazy=True, cascade="all, delete-orphan")
    compliance_results = db.relationship(
        "ComplianceReviewResult",
        backref="review_batch",
        lazy=True,
        cascade="all, delete-orphan",
    )
    source_batch = db.relationship("ReviewBatch", remote_side=[id], uselist=False)


class ReviewIssue(TimestampMixin, db.Model):
    __tablename__ = "review_issues"
    id = db.Column(db.Integer, primary_key=True)
    review_batch_id = db.Column(db.Integer, db.ForeignKey("review_batches.id"), nullable=False, index=True)
    issue_no = db.Column(db.String(50), nullable=False, index=True)
    dimension = db.Column(db.String(50), nullable=False, index=True)
    section = db.Column(db.String(255))
    source_text = db.Column(db.Text)
    start_offset = db.Column(db.Integer)
    end_offset = db.Column(db.Integer)
    paragraph_index = db.Column(db.Integer)
    page_no = db.Column(db.Integer)
    anchor_text = db.Column(db.String(255))
    highlight_color = db.Column(db.String(30))
    problem = db.Column(db.Text, nullable=False)
    risk_level = db.Column(db.String(20), nullable=False, index=True)
    basis = db.Column(db.Text)
    suggestion = db.Column(db.Text)
    required_fix = db.Column(db.Boolean, default=True, nullable=False)
    confidence = db.Column(db.Float, default=0.0)
    comparison_status = db.Column(db.String(20), default="待判定")

    rectifications = db.relationship("Rectification", backref="issue", lazy=True, cascade="all, delete-orphan")


class AiPreReview(TimestampMixin, db.Model):
    __tablename__ = "ai_pre_reviews"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    file_id = db.Column(db.Integer, db.ForeignKey("project_files.id"), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False, default="处理中", index=True)
    summary = db.Column(db.Text)
    overall_risk_level = db.Column(db.String(20))
    ai_suggestion = db.Column(db.Text)
    llm_model = db.Column(db.String(100))
    started_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    finished_at = db.Column(db.DateTime)
    error_message = db.Column(db.String(500))
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    file = db.relationship("ProjectFile", lazy="joined")
    items = db.relationship("AiPreReviewItem", backref="pre_review", lazy=True, cascade="all, delete-orphan")
    assignments = db.relationship("ReviewAssignment", backref="ai_pre_review", lazy=True)


class AiPreReviewItem(db.Model):
    __tablename__ = "ai_pre_review_items"
    id = db.Column(db.Integer, primary_key=True)
    pre_review_id = db.Column(db.Integer, db.ForeignKey("ai_pre_reviews.id"), nullable=False, index=True)
    compliance_point_id = db.Column(db.Integer, db.ForeignKey("compliance_points.id"), index=True)
    item_type = db.Column(db.String(20), nullable=False, default="issue", index=True)
    point_code = db.Column(db.String(50), index=True)
    point_name = db.Column(db.String(255))
    dimension = db.Column(db.String(20), nullable=False, index=True)
    section = db.Column(db.String(255))
    source_text = db.Column(db.Text)
    problem = db.Column(db.Text)
    risk_level = db.Column(db.String(20), index=True)
    basis = db.Column(db.Text)
    suggestion = db.Column(db.Text)
    required_fix = db.Column(db.Boolean, default=False, nullable=False)
    confidence = db.Column(db.Float, default=0.0)
    start_offset = db.Column(db.Integer)
    end_offset = db.Column(db.Integer)
    paragraph_index = db.Column(db.Integer)
    page_no = db.Column(db.Integer)
    anchor_text = db.Column(db.String(255))
    highlight_color = db.Column(db.String(30))
    conclusion = db.Column(db.String(30))
    matched = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    compliance_point = db.relationship("CompliancePoint", lazy="joined")


class ProjectImportLog(TimestampMixin, db.Model):
    __tablename__ = "project_import_logs"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), index=True)
    source_type = db.Column(db.String(20), nullable=False, index=True)
    procurement_type = db.Column(db.String(50), nullable=False, index=True)
    file_name = db.Column(db.String(255))
    import_status = db.Column(db.String(30), nullable=False, default="成功")
    total_count = db.Column(db.Integer, default=0, nullable=False)
    success_count = db.Column(db.Integer, default=0, nullable=False)
    fail_count = db.Column(db.Integer, default=0, nullable=False)
    error_details = db.Column(db.Text)
    raw_payload = db.Column(db.Text)
    imported_by = db.Column(db.Integer, db.ForeignKey("users.id"))


class ReviewAssignment(TimestampMixin, db.Model):
    __tablename__ = "review_assignments"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    ai_pre_review_id = db.Column(db.Integer, db.ForeignKey("ai_pre_reviews.id"), index=True)
    review_role = db.Column(db.String(50), nullable=False, index=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    reviewer_name = db.Column(db.String(100))
    assigned_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    status = db.Column(db.String(30), nullable=False, default="待处理", index=True)
    remarks = db.Column(db.Text)
    assigned_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    completed_at = db.Column(db.DateTime)

    review_records = db.relationship("ReviewRecord", backref="assignment", lazy=True)


class WorkflowConfig(TimestampMixin, db.Model):
    __tablename__ = "workflow_configs"
    id = db.Column(db.Integer, primary_key=True)
    procurement_type = db.Column(db.String(50), unique=True, nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    enabled_review_roles = db.Column(db.Text, nullable=False)
    require_audit_confirmation = db.Column(db.Boolean, default=True, nullable=False)
    require_admin_final_confirm = db.Column(db.Boolean, default=True, nullable=False)
    remarks = db.Column(db.Text)
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"))


class ProjectWorkflowConfig(TimestampMixin, db.Model):
    __tablename__ = "project_workflow_configs"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), unique=True, nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    enabled_review_roles = db.Column(db.Text, nullable=False)
    require_admin_final_confirm = db.Column(db.Boolean, default=True, nullable=False)
    remarks = db.Column(db.Text)
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"))


class ReviewRecord(TimestampMixin, db.Model):
    __tablename__ = "review_records"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    assignment_id = db.Column(db.Integer, db.ForeignKey("review_assignments.id"), index=True)
    ai_item_id = db.Column(db.Integer, db.ForeignKey("ai_pre_review_items.id"), index=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    review_role = db.Column(db.String(50), nullable=False, index=True)
    review_dimension = db.Column(db.String(20), index=True)
    record_type = db.Column(db.String(30), nullable=False, default="review", index=True)
    conclusion = db.Column(db.String(30), nullable=False, index=True)
    reviewer_decision = db.Column(db.String(20))
    reviewer_problem = db.Column(db.Text)
    reviewer_basis = db.Column(db.Text)
    reviewer_suggestion = db.Column(db.Text)
    reviewer_required_fix = db.Column(db.Boolean, default=False, nullable=False)
    reviewer_comment = db.Column(db.Text)
    final_risk_level = db.Column(db.String(20))
    is_false_positive = db.Column(db.Boolean, default=False, nullable=False)
    is_new_issue = db.Column(db.Boolean, default=False, nullable=False)
    problem_description = db.Column(db.Text)
    suggestion = db.Column(db.Text)
    attachment_remark = db.Column(db.Text)
    ai_summary = db.Column(db.Text)
    confirmed_at = db.Column(db.DateTime)
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    ai_item = db.relationship("AiPreReviewItem", lazy="joined")


class WorkflowLog(db.Model):
    __tablename__ = "workflow_logs"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    from_status = db.Column(db.String(50))
    to_status = db.Column(db.String(50), nullable=False)
    action = db.Column(db.String(100), nullable=False)
    operator_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    operator_name = db.Column(db.String(100))
    remarks = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class ProjectTypeInternalSupplierExt(TimestampMixin, db.Model):
    __tablename__ = "project_type_internal_supplier_ext"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, unique=True, index=True)
    supplier_pool_name = db.Column(db.String(255))
    candidate_suppliers = db.Column(db.Text)
    selected_result = db.Column(db.Text)
    negotiation_time = db.Column(db.DateTime)
    acceptance_date = db.Column(db.DateTime)
    review_resolution = db.Column(db.Text)
    acceptance_result = db.Column(db.Text)
    contract_sign_time = db.Column(db.DateTime)
    purchase_content = db.Column(db.Text)
    draw_supplier_date = db.Column(db.DateTime)


class ProjectTypePublicBiddingExt(TimestampMixin, db.Model):
    __tablename__ = "project_type_public_bidding_ext"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, unique=True, index=True)
    bid_review_date = db.Column(db.DateTime)
    bid_opening_time = db.Column(db.DateTime)
    notification_sent_date = db.Column(db.DateTime)
    contract_sign_deadline = db.Column(db.DateTime)
    contract_sign_time = db.Column(db.DateTime)
    winning_supplier = db.Column(db.String(255))
    deal_amount_desc = db.Column(db.String(255))


class ProjectTypeEcommerceExt(TimestampMixin, db.Model):
    __tablename__ = "project_type_ecommerce_ext"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, unique=True, index=True)
    ecommerce_request_no = db.Column(db.String(100), index=True)
    request_date = db.Column(db.DateTime)
    acceptance_complete_date = db.Column(db.DateTime)
    total_price_yuan = db.Column(db.Numeric(14, 2), default=0)
    order_no = db.Column(db.String(100))


class JdySyncLog(db.Model):
    __tablename__ = "jdy_sync_logs"
    id = db.Column(db.Integer, primary_key=True)
    sync_type = db.Column(db.String(50), nullable=False)
    status = db.Column(db.String(30), nullable=False)
    message = db.Column(db.String(500))
    request_summary = db.Column(db.Text)
    response_summary = db.Column(db.Text)
    triggered_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class CompliancePoint(TimestampMixin, db.Model):
    __tablename__ = "compliance_points"
    id = db.Column(db.Integer, primary_key=True)
    point_code = db.Column(db.String(50), nullable=False, unique=True, index=True)
    point_name = db.Column(db.String(255), nullable=False)
    dimension = db.Column(db.String(20), nullable=False, index=True)
    category = db.Column(db.String(100))
    applicable_procurement_type = db.Column(db.String(100))
    applicable_project_type = db.Column(db.String(100))
    check_content = db.Column(db.Text, nullable=False)
    review_focus = db.Column(db.Text)
    basis_reference = db.Column(db.Text)
    prompt_hint = db.Column(db.Text)
    risk_level_default = db.Column(db.String(20), default="中", nullable=False)
    required_fix_default = db.Column(db.Boolean, default=True, nullable=False)
    keywords = db.Column(db.Text)
    sort_no = db.Column(db.Integer, default=100, nullable=False, index=True)
    enabled = db.Column(db.Boolean, default=True, nullable=False, index=True)
    remarks = db.Column(db.Text)

    review_results = db.relationship(
        "ComplianceReviewResult",
        backref="compliance_point",
        lazy=True,
        cascade="all, delete-orphan",
    )


class ComplianceReviewResult(db.Model):
    __tablename__ = "compliance_review_results"
    id = db.Column(db.Integer, primary_key=True)
    review_batch_id = db.Column(db.Integer, db.ForeignKey("review_batches.id"), nullable=False, index=True)
    compliance_point_id = db.Column(db.Integer, db.ForeignKey("compliance_points.id"), nullable=False, index=True)
    point_code = db.Column(db.String(50), nullable=False, index=True)
    point_name = db.Column(db.String(255), nullable=False)
    dimension = db.Column(db.String(20), nullable=False, index=True)
    matched = db.Column(db.Boolean, default=False, nullable=False)
    source_text = db.Column(db.Text)
    conclusion = db.Column(db.String(20), nullable=False, index=True)
    problem = db.Column(db.Text)
    risk_level = db.Column(db.String(20), index=True)
    basis = db.Column(db.Text)
    suggestion = db.Column(db.Text)
    required_fix = db.Column(db.Boolean, default=False, nullable=False)
    confidence = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class Rectification(TimestampMixin, db.Model):
    __tablename__ = "rectifications"
    id = db.Column(db.Integer, primary_key=True)
    issue_id = db.Column(db.Integer, db.ForeignKey("review_issues.id"), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False)
    description = db.Column(db.Text, nullable=False)
    submitted_by = db.Column(db.Integer, db.ForeignKey("users.id"))


class LLMConfig(TimestampMixin, db.Model):
    __tablename__ = "llm_configs"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True, index=True)
    provider_name = db.Column(db.String(100), default="阿里云 DashScope Compatible")
    base_url = db.Column(db.String(255), nullable=False)
    _api_key = db.Column("api_key", db.Text, nullable=False)
    api_key_hint = db.Column(db.String(32))
    model = db.Column(db.String(100), nullable=False)
    enabled = db.Column(db.Boolean, default=False, nullable=False, index=True)
    timeout = db.Column(db.Integer, default=60)
    max_tokens = db.Column(db.Integer, default=1000)
    temperature = db.Column(db.Float, default=0.2)
    remarks = db.Column(db.Text)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)

    @property
    def masked_api_key(self) -> str:
        if not self.api_key_hint:
            return "未配置"
        return self.api_key_hint

    @property
    def api_key(self) -> str:
        return decrypt_text(self._api_key)

    @api_key.setter
    def api_key(self, value: str) -> None:
        raw = (value or "").strip()
        if not raw:
            self._api_key = ""
            self.api_key_hint = None
            return
        self._api_key = encrypt_text(raw)
        self.api_key_hint = raw[:3] + "****" + raw[-4:] if len(raw) > 8 else "已配置"


class OperationLog(db.Model):
    __tablename__ = "operation_logs"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    username = db.Column(db.String(100))
    action_type = db.Column(db.String(50), nullable=False)
    module = db.Column(db.String(50), nullable=False)
    summary = db.Column(db.String(255), nullable=False)
    ip_address = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class LLMCallLog(db.Model):
    __tablename__ = "llm_call_logs"
    id = db.Column(db.Integer, primary_key=True)
    model_name = db.Column(db.String(100))
    request_summary = db.Column(db.Text)
    response_summary = db.Column(db.Text)
    success = db.Column(db.Boolean, default=False, nullable=False)
    error_message = db.Column(db.String(500))
    duration_ms = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


def seed_default_roles():
    default_roles = {
        "admin": "系统超级管理员",
        "purchaser": "采购员",
        "purchase_admin": "采购管理员",
        "finance_reviewer": "财务评审员",
        "legal_reviewer": "法规评审员",
        "audit_reviewer": "审计评审员",
    }
    for name, desc in default_roles.items():
        role = Role.query.filter_by(name=name).first()
        if not role:
            db.session.add(Role(name=name, description=desc))
    db.session.commit()
