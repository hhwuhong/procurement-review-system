from __future__ import annotations

import json
from typing import Iterable

from app.extensions import db
from app.models import Project, ProjectWorkflowConfig, WorkflowConfig
from app.utils.constants import PROCUREMENT_TYPE_LABELS, REVIEW_ROLE_ORDER, ROLE_LABELS


class WorkflowConfigService:
    """采购类型默认流程和项目级流程配置。"""

    DEFAULT_ROLE_CONFIGS = {
        "internal_supplier": REVIEW_ROLE_ORDER,
        "public_bidding": REVIEW_ROLE_ORDER,
        "ecommerce": REVIEW_ROLE_ORDER,
    }

    @classmethod
    def ensure_defaults(cls):
        for procurement_type, label in PROCUREMENT_TYPE_LABELS.items():
            if WorkflowConfig.query.filter_by(procurement_type=procurement_type).first():
                continue
            db.session.add(
                WorkflowConfig(
                    procurement_type=procurement_type,
                    name=f"{label}流程",
                    enabled_review_roles=json.dumps(cls.DEFAULT_ROLE_CONFIGS.get(procurement_type, REVIEW_ROLE_ORDER), ensure_ascii=False),
                    require_audit_confirmation=False,
                    require_admin_final_confirm=True,
                )
            )
        for config in WorkflowConfig.query.all():
            if config.require_audit_confirmation:
                config.require_audit_confirmation = False
                db.session.add(config)
        db.session.commit()

    @classmethod
    def list_configs(cls) -> list[WorkflowConfig]:
        cls.ensure_defaults()
        configs = WorkflowConfig.query.all()
        config_map = {item.procurement_type: item for item in configs}
        return [config_map[item] for item in PROCUREMENT_TYPE_LABELS if item in config_map]

    @classmethod
    def get_for_procurement_type(cls, procurement_type: str) -> WorkflowConfig:
        cls.ensure_defaults()
        config = WorkflowConfig.query.filter_by(procurement_type=procurement_type).first()
        if config:
            return config
        label = PROCUREMENT_TYPE_LABELS.get(procurement_type, procurement_type or "默认")
        return WorkflowConfig(
            procurement_type=procurement_type or "public_bidding",
            name=f"{label}流程",
            enabled_review_roles=json.dumps(REVIEW_ROLE_ORDER, ensure_ascii=False),
            require_audit_confirmation=False,
            require_admin_final_confirm=True,
        )

    @classmethod
    def get_for_project(cls, project: Project):
        if getattr(project, "workflow_config", None):
            return project.workflow_config
        return cls.get_for_procurement_type(project.procurement_type)

    @classmethod
    def load_enabled_roles(cls, config) -> list[str]:
        return cls._normalize_roles(cls._loads_roles(config.enabled_review_roles))

    @classmethod
    def get_enabled_review_roles(cls, procurement_or_project) -> list[str]:
        if isinstance(procurement_or_project, Project):
            config = cls.get_for_project(procurement_or_project)
        else:
            config = cls.get_for_procurement_type(str(procurement_or_project or ""))
        return cls.load_enabled_roles(config)

    @classmethod
    def role_enabled(cls, project: Project, review_role: str) -> bool:
        return review_role in cls.get_enabled_review_roles(project)

    @classmethod
    def requires_audit_confirmation(cls, project: Project) -> bool:
        return False

    @classmethod
    def requires_admin_final_confirm(cls, project: Project) -> bool:
        return bool(cls.get_for_project(project).require_admin_final_confirm)

    @classmethod
    def save_config(cls, procurement_type: str, form_data, user_id: int | None = None) -> WorkflowConfig:
        if procurement_type not in PROCUREMENT_TYPE_LABELS:
            raise ValueError("采购类型不合法。")
        roles = cls._normalize_roles(form_data.getlist("enabled_review_roles"))
        if not roles:
            raise ValueError("至少需要保留一个专业评审角色。")

        config = WorkflowConfig.query.filter_by(procurement_type=procurement_type).first()
        if not config:
            config = WorkflowConfig(procurement_type=procurement_type, name=f"{PROCUREMENT_TYPE_LABELS[procurement_type]}流程")
        config.name = form_data.get("name", "").strip() or f"{PROCUREMENT_TYPE_LABELS[procurement_type]}流程"
        config.enabled_review_roles = json.dumps(roles, ensure_ascii=False)
        config.require_audit_confirmation = False
        config.require_admin_final_confirm = form_data.get("require_admin_final_confirm") == "on"
        config.remarks = form_data.get("remarks", "").strip()
        config.updated_by = user_id
        db.session.add(config)
        db.session.commit()
        return config

    @classmethod
    def save_project_config(cls, project: Project, form_data, user_id: int | None = None) -> ProjectWorkflowConfig:
        roles = cls._normalize_roles(form_data.getlist("enabled_review_roles"))
        if not roles:
            raise ValueError("至少需要保留一个专业评审角色。")

        config = project.workflow_config
        if not config:
            config = ProjectWorkflowConfig(project_id=project.id, name=f"{project.display_name}流程")
        config.name = form_data.get("name", "").strip() or f"{project.display_name}流程"
        config.enabled_review_roles = json.dumps(roles, ensure_ascii=False)
        config.require_admin_final_confirm = form_data.get("require_admin_final_confirm") == "on"
        config.remarks = form_data.get("remarks", "").strip()
        config.updated_by = user_id
        project.workflow_config = config
        db.session.add(config)
        db.session.commit()
        return config

    @classmethod
    def reset_project_config(cls, project: Project):
        if project.workflow_config:
            config = project.workflow_config
            project.workflow_config = None
            db.session.delete(config)
            db.session.commit()

    @classmethod
    def build_flow_nodes(cls, config, include_optional: bool = False) -> list[dict]:
        roles = cls.load_enabled_roles(config)
        nodes = [
            {"key": "start", "label": "开始", "kind": "fixed"},
            {"key": "submit_file", "label": "提交采购文件", "kind": "fixed"},
            {"key": "ai_pre_review", "label": "AI初步评审", "kind": "fixed"},
        ]
        review_roles = REVIEW_ROLE_ORDER if include_optional else roles
        nodes.append(
            {
                "key": "professional_review",
                "label": "专业并行评审",
                "kind": "parallel_group",
                "children": [
                    {
                        "key": role,
                        "label": ROLE_LABELS.get(role, role),
                        "kind": "review_role",
                        "enabled": role in roles,
                    }
                    for role in review_roles
                ],
            }
        )
        if config.require_admin_final_confirm or include_optional:
            nodes.append(
                {
                    "key": "admin_final_confirm",
                    "label": "采购管理员最终确认",
                    "kind": "confirm",
                    "enabled": bool(config.require_admin_final_confirm),
                }
            )
        nodes.append({"key": "end", "label": "结束", "kind": "fixed"})
        return nodes

    @staticmethod
    def is_project_override(config) -> bool:
        return isinstance(config, ProjectWorkflowConfig)

    @staticmethod
    def _loads_roles(raw_value: str) -> list[str]:
        try:
            value = json.loads(raw_value or "[]")
        except (TypeError, ValueError):
            value = []
        if isinstance(value, list):
            return [str(item) for item in value]
        return []

    @staticmethod
    def _normalize_roles(roles: Iterable[str]) -> list[str]:
        selected = set(roles or [])
        return [role for role in REVIEW_ROLE_ORDER if role in selected]
