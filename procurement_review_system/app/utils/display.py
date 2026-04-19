from __future__ import annotations

from app.utils.constants import ROLE_LABELS


def get_role_label(role_name: str) -> str:
    return ROLE_LABELS.get(role_name, role_name)


def get_roles_text(roles) -> str:
    names = []
    for role in roles or []:
        role_name = getattr(role, "name", role)
        names.append(get_role_label(role_name))
    return "、".join(names)
