"""候选输入的规范化与校验。

这里的规则故意保持严格：核心事实要么给出值，要么在 ``unknowns`` 中明确
标为未知，避免"没写"和"不知道"混在一起。候选人输入只被当作数据，绝不
会被执行或拼接成命令。
"""

from __future__ import annotations

import calendar
import datetime as _dt
import hashlib
import json
import math
import re
from typing import Any

from .errors import ValidationError
from .memory import (
    MEMORY_KIND,
    MEMORY_PREFIX,
    normalize_attributes,
    normalize_block,
    normalize_body,
    normalize_content,
    normalize_member_keys,
)

KINDS = frozenset(
    {
        "experience",
        "project",
        "basic",
        "education",
        "skill",
        "interest",
        "other",
        MEMORY_KIND,
    }
)
ENTRY_KINDS = frozenset({"experience", "project"})
PERSONAL_KINDS = frozenset(
    {"basic", "education", "skill", "interest", "other", MEMORY_KIND}
)
# 发现阶段可检索的类别：经历/项目和五类个人资料共用同一套"先按类别/关键词找
# ID，再精准查询"的机制；它只放宽可发现范围，不放宽任何视图或对外授权。
SEARCH_KINDS = frozenset(ENTRY_KINDS | PERSONAL_KINDS)
PREFIX_BY_KIND = {
    "experience": "exp",
    "project": "prj",
    "basic": "per",
    "education": "edu",
    "skill": "skl",
    "interest": "int",
    "other": "oth",
    MEMORY_KIND: MEMORY_PREFIX,
}
OPERATIONS = frozenset({"create", "update"})
SOURCE_TYPES = frozenset({"resume", "portfolio", "chat", "document", "demo"})
UNKNOWN_PATHS = frozenset(
    {
        "organization",
        "dates.start",
        "dates.end",
        "responsibilities",
        "personal_contribution",
        "team_results",
    }
)

ENTRY_ID_RE = re.compile(
    r"^(?:exp|prj|per|edu|skl|int|oth|mem)-[a-z0-9][a-z0-9-]{2,63}$"
)
CANDIDATE_ID_RE = re.compile(r"^cand-[a-z0-9][a-z0-9-]{2,63}$")
SOURCE_ID_RE = re.compile(r"^src-[a-z0-9][a-z0-9-]{2,63}$")
DATE_RE = re.compile(
    r"^(?P<year>\d{4})-(?P<month>0[1-9]|1[0-2])"
    r"(?:-(?P<day>0[1-9]|[12]\d|3[01]))?$"
)
LOCATOR_RE = re.compile(r"^[a-z][a-z0-9+.-]*://\S+$")

COMMON_CANDIDATE_KEYS = frozenset(
    {
        "candidate_id",
        "entry_id",
        "kind",
        "operation",
        "base_version",
        "submitted_by",
        "title",
        "sources",
    }
)
ENTRY_CANDIDATE_KEYS = COMMON_CANDIDATE_KEYS | frozenset(
    {
        "organization",
        "dates",
        "responsibilities",
        "personal_contribution",
        "team_results",
        "unknowns",
        "external",
    }
)
PERSONAL_CANDIDATE_KEYS = COMMON_CANDIDATE_KEYS | frozenset(
    {"summary", "attributes", "details", "dates", "unknowns"}
)
MEMORY_CREATE_KEYS = COMMON_CANDIDATE_KEYS | frozenset(
    {
        "summary",
        "collection",
        "topic",
        "status",
        "aliases",
        "body",
        "attributes",
        "member_keys",
        "unknowns",
    }
)
MEMORY_UPDATE_KEYS = (COMMON_CANDIDATE_KEYS - frozenset({"title"})) | frozenset({"patch"})
MEMORY_PATCH_KEYS = frozenset(
    {
        "fields",
        "attributes",
        "member_keys",
        "remove_members",
        "body_blocks",
        "add_blocks",
        "body",
    }
)
MEMORY_FIELD_KEYS = frozenset(
    {"title", "summary", "collection", "topic", "status", "aliases", "unknowns"}
)
SOURCE_KEYS = frozenset({"source_id", "type", "locator", "label"})
EXTERNAL_KEYS = frozenset({"summary", "highlights"})
ATTRIBUTE_KEYS = frozenset({"name", "value"})


def _reject_unknown_keys(obj: dict[str, Any], allowed: frozenset[str], where: str) -> None:
    extra = sorted(set(obj) - allowed)
    if extra:
        raise ValidationError(f"{where} 含不支持的字段: {', '.join(extra)}")


def _text(value: Any, field: str, *, max_length: int = 2000, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} 必须是字符串")
    text = value if allow_empty else value.strip()
    if not allow_empty and not text:
        raise ValidationError(f"{field} 不能为空")
    if len(text) > max_length:
        raise ValidationError(f"{field} 超过最大长度 {max_length}")
    if any((ord(ch) < 32 and ch not in "\n\t") or ord(ch) == 127 for ch in text):
        raise ValidationError(f"{field} 含控制字符")
    return text


def _optional_text(value: Any, field: str, *, max_length: int = 2000) -> str | None:
    if value is None:
        return None
    return _text(value, field, max_length=max_length)


def _id(value: Any, pattern: re.Pattern[str], field: str) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} 必须是字符串")
    value = value.strip()
    if not pattern.fullmatch(value):
        raise ValidationError(
            f"{field} 格式不合法（需要小写字母、数字和连字符，示例 "
            f"{'cand-demo-001' if field == 'candidate_id' else 'exp-demo-001'}）"
        )
    return value


def _parse_unknowns(value: Any) -> list[str]:
    if value is None:
        value = []
    if not isinstance(value, list):
        raise ValidationError("unknowns 必须是字符串数组")
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str) or item not in UNKNOWN_PATHS:
            allowed = ", ".join(sorted(UNKNOWN_PATHS))
            raise ValidationError(f"unknowns 含不支持的字段路径；允许值: {allowed}")
        if item in seen:
            raise ValidationError(f"unknowns 重复: {item}")
        seen.add(item)
        result.append(item)
    return result


def _require_unknown(unknowns: list[str], path: str) -> None:
    if path not in unknowns:
        raise ValidationError(f"缺少 {path}；如确实不知道，请把 {path} 放进 unknowns")


def _forbid_unknown(unknowns: list[str], path: str) -> None:
    if path in unknowns:
        raise ValidationError(f"{path} 已有值，不能同时标为未知")


def _parse_date(value: Any, field: str) -> tuple[str, _dt.date, _dt.date]:
    if not isinstance(value, str):
        raise ValidationError(f"{field} 必须是 YYYY-MM 或 YYYY-MM-DD 字符串")
    value = value.strip()
    match = DATE_RE.fullmatch(value)
    if not match:
        raise ValidationError(f"{field} 日期格式不合法: {value!r}")
    year = int(match.group("year"))
    month = int(match.group("month"))
    day_text = match.group("day")
    try:
        if day_text is None:
            first = _dt.date(year, month, 1)
            last = _dt.date(year, month, calendar.monthrange(year, month)[1])
        else:
            first = last = _dt.date(year, month, int(day_text))
    except ValueError as exc:
        raise ValidationError(f"{field} 不是有效日期: {value!r}") from exc
    return value, first, last


def _parse_date_range(raw: Any, unknowns: list[str]) -> dict[str, str | None]:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValidationError("dates 必须是对象")
    extra = sorted(set(raw) - {"start", "end"})
    if extra:
        raise ValidationError(f"dates 含不支持的字段: {', '.join(extra)}")

    start_raw = raw.get("start")
    end_raw = raw.get("end")

    if start_raw is None:
        _require_unknown(unknowns, "dates.start")
        start = None
        start_first = None
    else:
        _forbid_unknown(unknowns, "dates.start")
        start, start_first, _ = _parse_date(start_raw, "dates.start")

    if end_raw is None:
        _require_unknown(unknowns, "dates.end")
        end = None
        end_last = None
    else:
        _forbid_unknown(unknowns, "dates.end")
        end, _, end_last = _parse_date(end_raw, "dates.end")

    if start_first is not None and end_last is not None and start_first > end_last:
        raise ValidationError("dates.start 不能晚于 dates.end")

    return {"start": start, "end": end}


def _parse_text_list(
    value: Any,
    field: str,
    *,
    max_items: int = 50,
    max_length: int = 2000,
    require_unknown: list[str] | None = None,
) -> list[str]:
    if value is None:
        value = []
    if not isinstance(value, list):
        raise ValidationError(f"{field} 必须是字符串数组")
    if len(value) > max_items:
        raise ValidationError(f"{field} 最多 {max_items} 项")
    result: list[str] = []
    for index, item in enumerate(value):
        result.append(_text(item, f"{field}[{index}]", max_length=max_length))
    if require_unknown is not None:
        if result:
            _forbid_unknown(require_unknown, field)
        else:
            _require_unknown(require_unknown, field)
    return result


def _parse_free_unknowns(value: Any) -> list[str]:
    if value is None:
        value = []
    if not isinstance(value, list):
        raise ValidationError("unknowns 必须是字符串数组")
    if len(value) > 50:
        raise ValidationError("unknowns 最多 50 项")
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = _text(item, "unknowns[]", max_length=200)
        if text in seen:
            raise ValidationError(f"unknowns 重复: {text}")
        seen.add(text)
        result.append(text)
    return result


def _parse_attributes(value: Any) -> list[dict[str, str]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationError("attributes 必须是对象数组")
    if len(value) > 40:
        raise ValidationError("attributes 最多 40 项")
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        where = f"attributes[{index}]"
        if not isinstance(item, dict):
            raise ValidationError(f"{where} 必须是对象")
        _reject_unknown_keys(item, ATTRIBUTE_KEYS, where)
        name = _text(item.get("name"), f"{where}.name", max_length=100)
        if name in seen:
            raise ValidationError(f"attributes 名称重复: {name}")
        seen.add(name)
        result.append(
            {
                "name": name,
                "value": _text(item.get("value"), f"{where}.value", max_length=2000),
            }
        )
    return result


def _parse_sources(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list) or not value:
        raise ValidationError("sources 至少需要一个来源引用")
    if len(value) > 20:
        raise ValidationError("sources 最多 20 项")
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        where = f"sources[{index}]"
        if not isinstance(item, dict):
            raise ValidationError(f"{where} 必须是对象")
        _reject_unknown_keys(item, SOURCE_KEYS, where)
        source_id = _id(item.get("source_id"), SOURCE_ID_RE, f"{where}.source_id")
        if source_id in seen:
            raise ValidationError(f"source_id 在候选内重复: {source_id}")
        seen.add(source_id)
        source_type = item.get("type")
        if not isinstance(source_type, str) or source_type not in SOURCE_TYPES:
            raise ValidationError(
                f"{where}.type 不合法；允许值: {', '.join(sorted(SOURCE_TYPES))}"
            )
        locator = _text(item.get("locator"), f"{where}.locator", max_length=500)
        if not LOCATOR_RE.fullmatch(locator):
            raise ValidationError(
                f"{where}.locator 必须是可追溯的引用（如 demo://resume/2024#role），"
                "不能是原文内容"
            )
        source = {"source_id": source_id, "type": source_type, "locator": locator}
        label = _optional_text(item.get("label"), f"{where}.label", max_length=100)
        if label is not None:
            source["label"] = label
        result.append(source)
    return result


MILESTONE_TYPES = frozenset({
    "立项", "重大决策", "阶段验收", "事实更正", "交付", "发布", "重大阻塞", "恢复", "暂停", "阶段收尾", "结项",
})


def normalize_project_milestone(raw: Any) -> dict[str, Any]:
    """只接收一个已发生节点及其证据；节点不承载个人归因或对外文案。"""
    if not isinstance(raw, dict):
        raise ValidationError("项目节点必须是 JSON 对象")
    _reject_unknown_keys(raw, {"entry_id", "title", "key", "type", "date", "fact", "source",
                               "supersedes", "related_projects", "decision", "responsibility"}, "项目节点")
    entry_id = _id(raw.get("entry_id"), ENTRY_ID_RE, "entry_id")
    if not entry_id.startswith("prj-"):
        raise ValidationError("项目节点只接受 prj- 开头的项目 ID")
    event_type = raw.get("type")
    if not isinstance(event_type, str) or event_type not in MILESTONE_TYPES:
        raise ValidationError("不支持的项目节点类型，可用：" + "、".join(sorted(MILESTONE_TYPES)))
    date = raw.get("date")
    if date is not None:
        date, earliest, _ = _parse_date(date, "date")
        if earliest > _dt.date.today():
            raise ValidationError("节点日期尚未到达，请在实际发生后记录")
    extra = {}
    if "responsibility" in raw:
        owners = raw["responsibility"]
        if not isinstance(owners, dict):
            raise ValidationError("responsibility 须分别指定产品与项目、代码实现的负责人")
        _reject_unknown_keys(owners, {"product_project", "code"}, "项目职责")
        extra["responsibility"] = {
            k: _text(owners.get(k), f"responsibility.{k}", max_length=100)
            for k in ("product_project", "code")
        }
    if "decision" in raw:
        decision = raw["decision"]
        if not isinstance(decision, dict):
            raise ValidationError("decision 须为产品决策对象")
        fields = ("reason", "result")
        _reject_unknown_keys(decision, {*fields, "roles", "scope"}, "项目判断")
        extra["decision"] = {
            field: _text(decision.get(field), f"decision.{field}", max_length=1500)
            for field in fields
        }
        if "roles" in decision:
            extra["decision"]["roles"] = _text(decision["roles"], "decision.roles", max_length=1500)
        if "scope" in decision:
            if decision["scope"] not in ("product_project", "code"):
                raise ValidationError("decision.scope 须为 product_project 或 code")
            extra["decision"]["scope"] = decision["scope"]
    if "supersedes" in raw:
        extra["supersedes"] = _text(raw["supersedes"], "supersedes", max_length=120)
    if event_type == "事实更正" and "supersedes" not in extra:
        raise ValidationError("事实更正须指明被取代的节点键")
    if "related_projects" in raw:
        relations = raw["related_projects"]
        if not isinstance(relations, list):
            raise ValidationError("related_projects 须为项目引用列表")
        extra["related_projects"] = []
        for relation in relations:
            if not isinstance(relation, dict):
                raise ValidationError("关联项目须含 id 和 reason")
            _reject_unknown_keys(relation, {"id", "reason", "basis", "mode"}, "关联项目")
            other = _id(relation.get("id"), ENTRY_ID_RE, "related project")
            if not other.startswith("prj-") or other == entry_id:
                raise ValidationError("关联目标须为另一项目")
            ref = {"id": other, "reason": _text(relation.get("reason"), "reason")}
            if "mode" in relation:
                if relation["mode"] not in ("background", "dependency"):
                    raise ValidationError("关联方式须为 background 或 dependency")
                ref["mode"] = relation["mode"]
            if "basis" in relation:
                basis = _parse_text_list(relation["basis"], "basis", max_length=120)
                if not basis or ref.get("mode") == "background" or len(set(basis)) != len(basis):
                    raise ValidationError("关键依据须是非空、不重复的节点键。背景链接不能包含依据")
                ref["basis"] = basis
            elif ref.get("mode") == "dependency":
                raise ValidationError("关键依赖须指定 basis 节点键")
            extra["related_projects"].append(ref)
    return {
        **extra,
        "entry_id": entry_id,
        "title": _text(raw.get("title"), "title", max_length=200),
        "key": _text(raw.get("key"), "key", max_length=120),
        "type": event_type,
        "date": date,
        "fact": _text(raw.get("fact"), "fact", max_length=1500),
        "source": _parse_sources([raw.get("source")])[0],
    }


def normalize_metric(raw: Any) -> dict:
    """指标候选通过现有 review 审批，不能由普通节点冒充实测。"""
    if not isinstance(raw, dict):
        raise ValidationError("指标候选须为对象")
    _reject_unknown_keys(raw, {"entry_id", "candidate_id", "base_version", "key", "source",
                               "metric", "supersedes", "revoke"}, "指标候选")
    project = _id(raw.get("entry_id"), ENTRY_ID_RE, "entry_id")
    version = raw.get("base_version")
    if not project.startswith("prj-") or type(version) is not int or version < 1:
        raise ValidationError("请指定项目和正整数 base_version")
    payload = {"key": _text(raw.get("key"), "key", max_length=120),
               "sources": _parse_sources([raw.get("source")])}
    if "supersedes" in raw:
        payload["supersedes"] = _text(raw["supersedes"], "supersedes", max_length=120)
    if "revoke" in raw:
        if raw["revoke"] is not True or "supersedes" not in payload or "metric" in raw:
            raise ValidationError("撤销须指向原指标，不能同时填入新值")
        payload["revoke"] = True
    else:
        metric = raw.get("metric")
        if not isinstance(metric, dict) or metric.get("kind") not in ("actual", "target"):
            raise ValidationError("metric.kind 须为实测 actual 或目标 target")
        keys = ("kind", "name", "period", "unit", "value")
        _reject_unknown_keys(metric, set(keys), "指标")
        value = metric.get("value")
        if type(value) is int or (type(value) is float and math.isfinite(value)):
            metric = {**metric, "value": str(value)}
        payload["metric"] = {k: _text(metric.get(k), k, max_length=160) for k in keys}
    return {"candidate_id": _id(raw.get("candidate_id"), CANDIDATE_ID_RE, "candidate_id"),
            "entry_id": project, "kind": "project", "base_version": version,
            "operation": "metric", "submitted_by": "agent", "payload": payload}


def normalize_closeout_draft(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValidationError("收尾草稿 draft 必须是对象")
    _reject_unknown_keys(value, {"summary", "contributions", "sources"}, "收尾草稿")
    items = value.get("contributions", [])
    if not isinstance(items, list):
        raise ValidationError("contributions 必须是有来源的个人贡献数组")
    contributions = []
    for item in items:
        if not isinstance(item, dict):
            raise ValidationError("个人贡献须提供 fact 和 source")
        _reject_unknown_keys(item, {"fact", "source"}, "个人贡献")
        contributions.append({"fact": _text(item.get("fact"), "fact"),
                              "source": _parse_sources([item.get("source")])[0]})
    sources = _parse_sources(value["sources"]) if "sources" in value else []
    return {"summary": _optional_text(value.get("summary"), "summary", max_length=4000), "sources": sources,
            "contributions": contributions}


def _parse_external(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValidationError("external 必须是对象")
    if value.get("scope") == "job_resume":
        _reject_unknown_keys(value, {"scope", "items"}, "简历授权")
        rows = value.get("items")
        if not isinstance(rows, list) or not rows:
            raise ValidationError("简历授权须逐项列出事实及依据")
        items = []
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValidationError("简历条目须为对象")
            _reject_unknown_keys(row, {"key", "title", "facts", "basis"}, "简历条目")
            key = _id(row.get("key"), re.compile(r"[a-z][a-z0-9-]{1,63}"), "简历条目编号")
            if key in seen:
                raise ValidationError("简历条目编号重复")
            seen.add(key)
            basis = _parse_text_list(row.get("basis"), "basis", max_items=40, max_length=120)
            if not basis:
                raise ValidationError("简历条目需要关联项目节点")
            items.append({"key":key, "title":_text(row.get("title"), "title", max_length=180),
                          "facts":_text(row.get("facts"), "facts"), "basis":basis})
        return {"scope":"job_resume", "items":items}
    _reject_unknown_keys(value, EXTERNAL_KEYS, "external")
    summary = _optional_text(value.get("summary"), "external.summary", max_length=2000)
    highlights = _parse_text_list(
        value.get("highlights", []),
        "external.highlights",
        max_items=20,
        max_length=500,
    )
    if not summary and not highlights:
        raise ValidationError("external 至少需要 summary 或 highlights 中的一项")
    return {"summary": summary, "highlights": highlights}


def _normalize_memory_fields(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValidationError("patch.fields 必须是对象")
    _reject_unknown_keys(raw, MEMORY_FIELD_KEYS, "patch.fields")
    fields: dict[str, Any] = {}
    if "title" in raw:
        fields["title"] = _text(raw["title"], "patch.fields.title", max_length=200)
    for field in ("summary", "collection", "topic", "status"):
        if field in raw:
            fields[field] = _optional_text(
                raw[field], f"patch.fields.{field}", max_length=2000
            )
    if "aliases" in raw:
        fields["aliases"] = _parse_text_list(
            raw["aliases"], "patch.fields.aliases", max_items=20, max_length=100
        )
    if "unknowns" in raw:
        fields["unknowns"] = _parse_free_unknowns(raw["unknowns"])
    if not fields:
        raise ValidationError("patch.fields 至少需要一项")
    return fields


def _normalize_remove_members(raw: Any) -> dict[str, list[dict[str, Any]]]:
    if not isinstance(raw, dict) or not raw:
        raise ValidationError("patch.remove_members 必须是对象")
    result: dict[str, list[dict[str, Any]]] = {}
    for path, selectors in raw.items():
        path_text = _text(path, "patch.remove_members 的路径", max_length=200)
        if not isinstance(selectors, list) or not selectors:
            raise ValidationError(f"patch.remove_members[{path_text}] 必须是非空数组")
        normalized: list[dict[str, Any]] = []
        for index, selector in enumerate(selectors):
            if not isinstance(selector, dict) or not selector:
                raise ValidationError(
                    f"patch.remove_members[{path_text}][{index}] 必须是非空对象"
                )
            item: dict[str, Any] = {}
            for key, value in selector.items():
                if not isinstance(key, str) or not key:
                    raise ValidationError(f"patch.remove_members[{path_text}] 的键不合法")
                if isinstance(value, (dict, list)):
                    raise ValidationError(
                        f"patch.remove_members[{path_text}].{key} 必须是标量"
                    )
                item[key] = value
            normalized.append(item)
        result[path_text] = normalized
    return result


def _normalize_memory_patch(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValidationError("memory update 必须提供 patch 对象")
    _reject_unknown_keys(raw, MEMORY_PATCH_KEYS, "patch")
    patch: dict[str, Any] = {}
    if "fields" in raw:
        patch["fields"] = _normalize_memory_fields(raw["fields"])
    if "attributes" in raw:
        patch["attributes"] = normalize_attributes(raw["attributes"])
    if "member_keys" in raw:
        patch["member_keys"] = normalize_member_keys(raw["member_keys"])
    if "remove_members" in raw:
        patch["remove_members"] = _normalize_remove_members(raw["remove_members"])
    if "body" in raw:
        patch["body"] = normalize_body(raw["body"])
    if "body_blocks" in raw:
        if not isinstance(raw["body_blocks"], dict) or not raw["body_blocks"]:
            raise ValidationError("patch.body_blocks 必须是非空对象")
        blocks: dict[str, str] = {}
        for block_id, text in raw["body_blocks"].items():
            if not isinstance(block_id, str) or not re.fullmatch(
                r"[A-Za-z0-9_-]{1,40}", block_id
            ):
                raise ValidationError(f"body_blocks 的 block_id 不合法: {block_id!r}")
            blocks[block_id] = _text(
                text, f"patch.body_blocks[{block_id}]", max_length=50000, allow_empty=True
            )
        patch["body_blocks"] = blocks
    if "add_blocks" in raw:
        if not isinstance(raw["add_blocks"], list) or not raw["add_blocks"]:
            raise ValidationError("patch.add_blocks 必须是非空数组")
        patch["add_blocks"] = [
            normalize_block(item, index=index)
            for index, item in enumerate(raw["add_blocks"])
        ]
    if ("body" in raw) and ({"body_blocks", "add_blocks"} & set(raw)):
        raise ValidationError("patch.body 不能与 body_blocks/add_blocks 同时使用")
    if not patch:
        raise ValidationError("memory update 的 patch 不能为空")
    return patch


def _normalize_memory_candidate(
    raw: dict[str, Any],
    *,
    candidate_id: str,
    entry_id: str,
    operation: str,
    base_version: Any,
    submitted_by: str,
) -> dict[str, Any]:
    allowed = MEMORY_CREATE_KEYS if operation == "create" else MEMORY_UPDATE_KEYS
    _reject_unknown_keys(raw, allowed, "候选顶层")
    sources = _parse_sources(raw.get("sources"))
    if operation == "create":
        content = normalize_content(
            {
                "title": raw.get("title"),
                "summary": raw.get("summary"),
                "collection": raw.get("collection"),
                "topic": raw.get("topic"),
                "status": raw.get("status"),
                "aliases": raw.get("aliases"),
                "body": raw.get("body"),
                "attributes": raw.get("attributes"),
                "member_keys": raw.get("member_keys"),
                "unknowns": raw.get("unknowns"),
            }
        )
        payload = {"content": content, "sources": sources}
    else:
        if "patch" not in raw:
            raise ValidationError("memory update 候选必须提供 patch")
        payload = {"patch": _normalize_memory_patch(raw["patch"]), "sources": sources}
    return {
        "candidate_id": candidate_id,
        "entry_id": entry_id,
        "kind": MEMORY_KIND,
        "operation": operation,
        "base_version": base_version,
        "submitted_by": submitted_by,
        "payload": payload,
    }


def normalize_candidate(raw: Any) -> dict[str, Any]:
    """校验并规范化候选。返回不含服务器生成字段的稳定结构。"""

    if not isinstance(raw, dict):
        raise ValidationError("候选必须是 JSON 对象")

    candidate_id = _id(raw.get("candidate_id"), CANDIDATE_ID_RE, "candidate_id")
    entry_id = _id(raw.get("entry_id"), ENTRY_ID_RE, "entry_id")
    kind = raw.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValidationError(f"kind 必须是 {', '.join(sorted(KINDS))} 之一")

    expected_prefix = PREFIX_BY_KIND[kind] + "-"
    if not entry_id.startswith(expected_prefix):
        raise ValidationError(
            f"{kind} 的 entry_id 必须以 {expected_prefix} 开头"
        )

    if kind in ENTRY_KINDS:
        _reject_unknown_keys(raw, ENTRY_CANDIDATE_KEYS, "候选顶层")
    elif kind != MEMORY_KIND:
        _reject_unknown_keys(raw, PERSONAL_CANDIDATE_KEYS, "候选顶层")

    operation = raw.get("operation")
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise ValidationError(
            f"operation 必须是 {', '.join(sorted(OPERATIONS))} 之一"
        )
    base_version = raw.get("base_version")
    if operation == "create":
        if base_version is not None:
            raise ValidationError("create 候选不能设置非 null 的 base_version")
    else:
        if (
            not isinstance(base_version, int)
            or isinstance(base_version, bool)
            or base_version < 1
        ):
            raise ValidationError("update 候选必须提供大于等于 1 的 base_version")

    submitted_by = _text(
        raw.get("submitted_by", "agent"), "submitted_by", max_length=100
    )
    if kind == MEMORY_KIND:
        return _normalize_memory_candidate(
            raw,
            candidate_id=candidate_id,
            entry_id=entry_id,
            operation=operation,
            base_version=base_version,
            submitted_by=submitted_by,
        )
    title = _text(raw.get("title"), "title", max_length=200)
    sources = _parse_sources(raw.get("sources"))

    if kind in PERSONAL_KINDS:
        summary = _optional_text(raw.get("summary"), "summary", max_length=2000)
        attributes = _parse_attributes(raw.get("attributes"))
        details = _parse_text_list(
            raw.get("details"),
            "details",
            max_items=50,
            max_length=2000,
        )
        unknowns = _parse_free_unknowns(raw.get("unknowns", []))
        dates_raw = raw.get("dates")
        dates = (
            None
            if dates_raw is None
            else _parse_date_range(dates_raw, unknowns)
        )
        if not (summary or attributes or details or unknowns):
            raise ValidationError(
                "个人记录至少需要 summary、attributes、details 或 unknowns 之一"
            )
        return {
            "candidate_id": candidate_id,
            "entry_id": entry_id,
            "kind": kind,
            "operation": operation,
            "base_version": base_version,
            "submitted_by": submitted_by,
            "payload": {
                "title": title,
                "summary": summary,
                "attributes": attributes,
                "details": details,
                "dates": dates,
                "unknowns": unknowns,
                "sources": sources,
            },
        }

    unknowns = _parse_unknowns(raw.get("unknowns", []))
    organization = _optional_text(
        raw.get("organization"), "organization", max_length=200
    )
    if organization is None:
        _require_unknown(unknowns, "organization")
    else:
        _forbid_unknown(unknowns, "organization")

    dates = _parse_date_range(raw.get("dates"), unknowns)
    responsibilities = _parse_text_list(
        raw.get("responsibilities"),
        "responsibilities",
        require_unknown=unknowns,
    )
    personal_contribution = _parse_text_list(
        raw.get("personal_contribution"),
        "personal_contribution",
        require_unknown=unknowns,
    )
    team_results = _parse_text_list(
        raw.get("team_results"),
        "team_results",
        require_unknown=unknowns,
    )
    external = _parse_external(raw.get("external"))
    if (external or {}).get("scope") == "job_resume" and (kind != "project" or operation != "update"):
        raise ValidationError("按节点限定简历用途仅适用于已有项目")

    return {
        "candidate_id": candidate_id,
        "entry_id": entry_id,
        "kind": kind,
        "operation": operation,
        "base_version": base_version,
        "submitted_by": submitted_by,
        "payload": {
            "title": title,
            "organization": organization,
            "dates": dates,
            "responsibilities": responsibilities,
            "personal_contribution": personal_contribution,
            "team_results": team_results,
            "unknowns": unknowns,
            "sources": sources,
            "external": external,
        },
    }


def candidate_fingerprint(candidate: dict[str, Any]) -> str:
    """对规范化候选做稳定指纹，用于区分幂等重试与内容冲突。"""

    canonical = json.dumps(
        candidate,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def normalize_reviewer(value: Any) -> str:
    return _text(value, "reviewer", max_length=100)
