from sqlalchemy import inspect, text

from app.extensions import db
from app.models import LLMConfig
from app.utils.crypto import encrypt_text, looks_like_encrypted_token


class SchemaService:
    """为非迁移模式下的 SQLite/MySQL 环境补齐新增字段。"""

    COLUMN_DEFINITIONS = {
        "projects": {
            "project_name": "VARCHAR(200)",
            "procurement_type": "VARCHAR(50) DEFAULT 'public_bidding'",
            "source_type": "VARCHAR(20) DEFAULT 'manual'",
            "source_data_id": "VARCHAR(100)",
            "category_level1": "VARCHAR(200)",
            "applicant": "VARCHAR(100)",
            "project_date": "DATETIME",
            "approval_ref_no": "VARCHAR(100)",
            "current_status": "VARCHAR(50) DEFAULT 'draft'",
            "current_node": "VARCHAR(50) DEFAULT '采购员'",
            "is_deleted": "BOOLEAN DEFAULT 0",
            "deleted_at": "DATETIME",
            "deleted_by": "INTEGER",
            "revision_assignee_id": "INTEGER",
        },
        "parsed_documents": {
            "paragraphs_json": "TEXT",
            "display_html": "TEXT",
        },
        "review_batches": {
            "compliance_total_count": "INTEGER DEFAULT 0",
            "compliance_pass_count": "INTEGER DEFAULT 0",
            "compliance_fail_count": "INTEGER DEFAULT 0",
            "compliance_doubt_count": "INTEGER DEFAULT 0",
            "compliance_unmentioned_count": "INTEGER DEFAULT 0",
        },
        "review_issues": {
            "start_offset": "INTEGER",
            "end_offset": "INTEGER",
            "paragraph_index": "INTEGER",
            "page_no": "INTEGER",
            "anchor_text": "VARCHAR(255)",
            "highlight_color": "VARCHAR(30)",
        },
        "review_assignments": {
            "ai_pre_review_id": "INTEGER",
        },
        "review_records": {
            "ai_item_id": "INTEGER",
            "review_dimension": "VARCHAR(20)",
            "reviewer_decision": "VARCHAR(20)",
            "reviewer_problem": "TEXT",
            "reviewer_basis": "TEXT",
            "reviewer_suggestion": "TEXT",
            "reviewer_required_fix": "BOOLEAN DEFAULT 0",
            "reviewer_comment": "TEXT",
            "final_risk_level": "VARCHAR(20)",
            "is_false_positive": "BOOLEAN DEFAULT 0",
            "is_new_issue": "BOOLEAN DEFAULT 0",
            "confirmed_at": "DATETIME",
        },
        "llm_configs": {
            "provider_name": "VARCHAR(100) DEFAULT '阿里云 DashScope Compatible'",
            "api_key_hint": "VARCHAR(32)",
            "timeout": "INTEGER DEFAULT 60",
            "max_tokens": "INTEGER DEFAULT 1000",
            "temperature": "FLOAT DEFAULT 0.2",
            "remarks": "TEXT",
            "created_by": "INTEGER",
            "updated_by": "INTEGER",
            "is_deleted": "BOOLEAN DEFAULT 0",
        },
    }

    @classmethod
    def ensure_schema_updates(cls):
        inspector = inspect(db.engine)
        existing_tables = set(inspector.get_table_names())
        for table_name, column_defs in cls.COLUMN_DEFINITIONS.items():
            if table_name not in existing_tables:
                continue
            existing_columns = {column["name"] for column in inspector.get_columns(table_name)}
            for column_name, column_sql in column_defs.items():
                if column_name in existing_columns:
                    continue
                db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql}"))
        if "projects" in existing_tables:
            db.session.execute(text("UPDATE projects SET project_name = name WHERE project_name IS NULL OR project_name = ''"))
            db.session.execute(
                text("UPDATE projects SET current_status = 'draft' WHERE current_status IS NULL OR current_status = ''")
            )
            db.session.execute(
                text("UPDATE projects SET current_node = '采购员' WHERE current_node IS NULL OR current_node = ''")
            )
            db.session.execute(
                text("UPDATE projects SET is_deleted = 0 WHERE is_deleted IS NULL")
            )
        if "llm_configs" in existing_tables:
            db.session.execute(text("UPDATE llm_configs SET provider_name = '阿里云 DashScope Compatible' WHERE provider_name IS NULL OR provider_name = ''"))
            db.session.execute(text("UPDATE llm_configs SET timeout = 60 WHERE timeout IS NULL OR timeout <= 0"))
            db.session.execute(text("UPDATE llm_configs SET max_tokens = 1000 WHERE max_tokens IS NULL OR max_tokens <= 0"))
            db.session.execute(text("UPDATE llm_configs SET temperature = 0.2 WHERE temperature IS NULL"))
            db.session.execute(text("UPDATE llm_configs SET is_deleted = 0 WHERE is_deleted IS NULL"))
            cls._migrate_llm_api_keys()
        db.session.commit()

    @classmethod
    def _migrate_llm_api_keys(cls):
        configs = LLMConfig.query.all()
        for item in configs:
            raw_value = item._api_key or ""
            if not raw_value:
                continue
            if looks_like_encrypted_token(raw_value):
                if not item.api_key_hint:
                    try:
                        plain = item.api_key
                    except Exception:  # noqa: BLE001
                        continue
                    item.api_key_hint = plain[:3] + "****" + plain[-4:] if len(plain) > 8 else "已配置"
                    db.session.add(item)
                continue
            plain = raw_value.strip()
            if not plain:
                continue
            item._api_key = encrypt_text(plain)
            item.api_key_hint = plain[:3] + "****" + plain[-4:] if len(plain) > 8 else "已配置"
            db.session.add(item)
