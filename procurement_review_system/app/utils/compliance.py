from __future__ import annotations

import re

from app.utils.constants import COMPLIANCE_PROCUREMENT_TYPE_OPTIONS, PROCUREMENT_TYPE_LABELS


GENERIC_SCOPE_TOKENS = {
    "",
    "全部",
    "通用",
    "不限",
    "全部适用",
    "全适用",
    "all",
    "any",
    "generic",
}

STANDARD_PROCUREMENT_SCOPE_VALUE = ",".join(COMPLIANCE_PROCUREMENT_TYPE_OPTIONS)
PROCUREMENT_TYPE_COMPACT_TO_CANONICAL = {
    re.sub(r"[\s\-_]+", "", label).lower(): canonical
    for canonical, label in PROCUREMENT_TYPE_LABELS.items()
}

PROCUREMENT_SCOPE_ALIASES = {
    "internal_supplier": {
        "internal_supplier",
        "internalsupplier",
        "库内供应商",
        "库内采购",
        "供应商库",
        "库内",
        "库内供应商采购",
    },
    "public_bidding": {
        "public_bidding",
        "publicbidding",
        "公开招标",
        "公开招标采购",
        "公招",
        "招标",
        "邀请招标",
        "竞争性谈判",
        "竞争性磋商",
        "单一来源",
        "询价采购",
    },
    "ecommerce": {
        "ecommerce",
        "electriccommerce",
        "电商采购",
        "电商",
        "网上商城",
        "商城采购",
        "电商平台",
    },
}

def normalize_text_token(value) -> str:
    if value is None:
        return ""
    text = str(value).replace("\u3000", " ").strip()
    text = re.sub(r"\s+", " ", text)
    return text


def normalize_text_compact(value) -> str:
    text = normalize_text_token(value)
    return re.sub(r"[\s\-_]+", "", text).lower()


def split_multi_value_field(value) -> list[str]:
    if isinstance(value, (list, tuple, set)):
        result = []
        seen = set()
        for item in value:
            for token in split_multi_value_field(item):
                compact = normalize_text_compact(token)
                if not token or compact in seen:
                    continue
                seen.add(compact)
                result.append(token)
        return result
    text = normalize_text_token(value)
    if not text:
        return []
    parts = re.split(r"[,\n\r;/|、，；]+", text)
    result = []
    seen = set()
    for part in parts:
        token = normalize_text_token(part)
        compact = normalize_text_compact(token)
        if not token or compact in seen:
            continue
        seen.add(compact)
        result.append(token)
    return result


def is_generic_scope(value) -> bool:
    compact = normalize_text_compact(value)
    return compact in {normalize_text_compact(item) for item in GENERIC_SCOPE_TOKENS}


def normalize_procurement_type(value) -> str:
    compact = normalize_text_compact(value)
    if not compact:
        return ""
    if compact in PROCUREMENT_TYPE_COMPACT_TO_CANONICAL:
        return PROCUREMENT_TYPE_COMPACT_TO_CANONICAL[compact]
    for canonical, aliases in PROCUREMENT_SCOPE_ALIASES.items():
        if compact in {normalize_text_compact(item) for item in aliases}:
            return canonical
    return compact


def map_procurement_type_to_display(value) -> str:
    canonical = normalize_procurement_type(value)
    return PROCUREMENT_TYPE_LABELS.get(canonical, "")


def map_imported_procurement_type(value) -> str:
    return map_procurement_type_to_display(value)


def split_standard_procurement_types(
    value,
    *,
    treat_empty_as_all: bool = True,
) -> tuple[list[str], dict[str, str], list[str]]:
    tokens = split_multi_value_field(value)
    if not tokens:
        labels = list(COMPLIANCE_PROCUREMENT_TYPE_OPTIONS) if treat_empty_as_all else []
        return labels, {}, []

    labels = []
    mappings = {}
    unknown_tokens = []
    seen = set()
    generic_selected = False

    for token in tokens:
        cleaned = normalize_text_token(token)
        if not cleaned:
            continue
        if is_generic_scope(cleaned):
            generic_selected = True
            mappings[cleaned] = STANDARD_PROCUREMENT_SCOPE_VALUE
            continue
        display = map_imported_procurement_type(cleaned)
        if not display:
            unknown_tokens.append(cleaned)
            continue
        mappings[cleaned] = display
        compact = normalize_text_compact(display)
        if compact in seen:
            continue
        seen.add(compact)
        labels.append(display)

    if generic_selected:
        labels = list(COMPLIANCE_PROCUREMENT_TYPE_OPTIONS)

    return labels, mappings, unknown_tokens


def normalize_procurement_scope(
    value,
    *,
    treat_empty_as_all: bool = True,
    strict: bool = False,
) -> dict:
    labels, mappings, unknown_tokens = split_standard_procurement_types(
        value,
        treat_empty_as_all=treat_empty_as_all,
    )
    if strict and unknown_tokens:
        raise ValueError(f"适用采购方式存在无法识别的值：{', '.join(unknown_tokens)}")
    return {
        "value": ",".join(labels),
        "labels": labels,
        "mappings": mappings,
        "unknown_tokens": unknown_tokens,
    }


def expand_procurement_scope(value) -> set[str]:
    labels, _, _ = split_standard_procurement_types(value, treat_empty_as_all=False)
    if not labels:
        return set()
    normalized = set()
    for label in labels:
        compact = normalize_text_compact(label)
        canonical = normalize_procurement_type(label)
        if compact:
            normalized.add(compact)
        if canonical in PROCUREMENT_SCOPE_ALIASES:
            normalized.add(canonical)
            normalized.update({normalize_text_compact(item) for item in PROCUREMENT_SCOPE_ALIASES[canonical]})
            normalized.add(normalize_text_compact(PROCUREMENT_TYPE_LABELS[canonical]))
    return normalized


def normalize_scope_field(value, *, procurement: bool = False) -> str:
    if procurement:
        return normalize_procurement_scope(value, treat_empty_as_all=True, strict=False)["value"]
    tokens = split_multi_value_field(value)
    if not tokens:
        return ""
    cleaned = []
    seen = set()
    for token in tokens:
        if is_generic_scope(token):
            return ""
        item = normalize_text_token(token)
        compact = normalize_text_compact(item)
        if compact in seen or not item:
            continue
        seen.add(compact)
        cleaned.append(item)
    return "，".join(cleaned)
