from sqlalchemy import inspect, text

from app.extensions import db


class SchemaService:
    """为非迁移模式下的 SQLite/MySQL 环境补齐新增字段。"""

    COLUMN_DEFINITIONS = {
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
        db.session.commit()
