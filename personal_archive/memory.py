"""通用记忆：稳定的通用条目（模板、设备、清单、成员状态等）。

正式档案库原先的 ``other`` 是“摘要 + 扁平属性、整条回填”，无法承载正文、
嵌套属性和成员级局部更正。本模块在原有候选/审核/版本架构上增加 ``memory``
一类，并只做增量能力：

* 稳定 ID（``mem-...``）与版本历史沿用正式 store；
* ``body`` 保存原文/引用块，``attributes`` 保存任意嵌套属性；
* ``member_keys`` 声明哪些属性路径是“成员列表”及其身份字段；
* 更正以 patch 提交，只改提交的字段；成员列表按身份合并，未提交字段与
  未提交成员保留；删除成员必须显式 ``remove_members``。

它不替代 ``experience/project/other``，也不改变旧记录的格式与读法。所有
文本仍只是数据，不会被当作指令执行。
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from .errors import ValidationError

MEMORY_KIND = "memory"
MEMORY_PREFIX = "mem"
MEMORY_KINDS = frozenset({MEMORY_KIND})
BLOCK_TYPES = frozenset({"text", "ref"})
BLOCK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
MAX_BODY_BLOCKS = 200
MAX_TEXT = 50000
MAX_ATTRIBUTES_JSON = 100000
MAX_ATTRIBUTE_DEPTH = 10
MEMBER_KEYS_LIMIT = 10


def _text(value: Any, field: str, *, max_length: int = 2000, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} 必须是字符串")
    if not allow_empty:
        value = value.strip()
        if not value:
            raise ValidationError(f"{field} 不能为空")
    if len(value) > max_length:
        raise ValidationError(f"{field} 超过最大长度 {max_length}")
    if any((ord(ch) < 32 and ch not in "\n\t") or ord(ch) == 127 for ch in value):
        raise ValidationError(f"{field} 含控制字符")
    return value


def _optional_text(value: Any, field: str, *, max_length: int = 2000) -> str | None:
    if value is None:
        return None
    return _text(value, field, max_length=max_length)


def normalize_block(raw: Any, *, index: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValidationError(f"body.blocks[{index}] 必须是对象")
    block_id = _text(raw.get("block_id"), f"body.blocks[{index}].block_id", max_length=40)
    if not BLOCK_ID_RE.fullmatch(block_id):
        raise ValidationError(f"block_id 不合法: {block_id}")
    block_type = raw.get("type", "text")
    if block_type not in BLOCK_TYPES:
        raise ValidationError(f"不支持的 block 类型: {block_type}")
    if block_type == "text":
        text = raw.get("text")
        if not isinstance(text, str):
            raise ValidationError(f"文本块 {block_id} 的 text 必须是字符串")
        if len(text) > MAX_TEXT:
            raise ValidationError(f"文本块 {block_id} 超过最大长度 {MAX_TEXT}")
        fmt = raw.get("format", "markdown")
        if not isinstance(fmt, str) or not fmt.strip():
            raise ValidationError(f"文本块 {block_id} 的 format 不合法")
        return {"block_id": block_id, "type": "text", "format": fmt, "text": text}
    ref = raw.get("ref")
    if not isinstance(ref, dict):
        raise ValidationError(f"引用块 {block_id} 缺少 ref 对象")
    uri = _text(ref.get("uri"), f"引用块 {block_id}.ref.uri", max_length=500)
    if not re.match(r"^[a-z][a-z0-9+.-]*://\S+$", uri):
        raise ValidationError(f"引用块 {block_id}.ref.uri 必须是引用，不是原文")
    note = ref.get("note", "")
    if not isinstance(note, str):
        raise ValidationError(f"引用块 {block_id}.ref.note 必须是字符串")
    return {"block_id": block_id, "type": "ref", "ref": {"uri": uri, "note": note}}


def normalize_body(raw: Any) -> dict[str, Any]:
    if raw is None:
        return {"blocks": []}
    if not isinstance(raw, dict):
        raise ValidationError("body 必须是对象")
    extra = sorted(set(raw) - {"blocks"})
    if extra:
        raise ValidationError(f"body 含不支持的字段: {', '.join(extra)}")
    blocks = raw.get("blocks", [])
    if not isinstance(blocks, list):
        raise ValidationError("body.blocks 必须是数组")
    if len(blocks) > MAX_BODY_BLOCKS:
        raise ValidationError(f"body.blocks 最多 {MAX_BODY_BLOCKS} 块")
    normalized = [normalize_block(item, index=index) for index, item in enumerate(blocks)]
    seen: set[str] = set()
    for block in normalized:
        if block["block_id"] in seen:
            raise ValidationError(f"block_id 重复: {block['block_id']}")
        seen.add(block["block_id"])
    return {"blocks": normalized}


def _check_attribute_value(value: Any, *, field: str, depth: int) -> None:
    if depth > MAX_ATTRIBUTE_DEPTH:
        raise ValidationError(f"{field} 嵌套过深（最多 {MAX_ATTRIBUTE_DEPTH} 层）")
    if value is None or isinstance(value, (str, int, float, bool)):
        if isinstance(value, str) and len(value) > MAX_TEXT:
            raise ValidationError(f"{field} 字符串超过最大长度 {MAX_TEXT}")
        return
    if isinstance(value, dict):
        if len(value) > 100:
            raise ValidationError(f"{field} 对象字段过多（最多 100）")
        for key, item in value.items():
            if not isinstance(key, str) or not key.strip():
                raise ValidationError(f"{field} 的键必须是非空字符串")
            if any(mark in key for mark in ".[]"):
                raise ValidationError(f"{field} 的键不能包含 . [ ]：{key!r}")
            _check_attribute_value(item, field=f"{field}.{key}", depth=depth + 1)
        return
    if isinstance(value, list):
        if len(value) > MAX_BODY_BLOCKS:
            raise ValidationError(f"{field} 数组最多 {MAX_BODY_BLOCKS} 项")
        for index, item in enumerate(value):
            _check_attribute_value(item, field=f"{field}[{index}]", depth=depth + 1)
        return
    raise ValidationError(f"{field} 只支持 JSON 字符串/数字/布尔/null/对象/数组")


def normalize_attributes(raw: Any) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValidationError("attributes 必须是 JSON 对象")
    _check_attribute_value(raw, field="attributes", depth=0)
    text = json.dumps(raw, ensure_ascii=False, sort_keys=True)
    if len(text) > MAX_ATTRIBUTES_JSON:
        raise ValidationError(f"attributes 序列化后超过 {MAX_ATTRIBUTES_JSON} 字符")
    return copy.deepcopy(raw)


def normalize_member_keys(raw: Any) -> dict[str, list[str]]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValidationError("member_keys 必须是对象")
    result: dict[str, list[str]] = {}
    for path, keys in raw.items():
        path_text = _text(path, "member_keys 的路径", max_length=200)
        if any(not part for part in path_text.split(".")):
            raise ValidationError(f"member_keys 的路径不合法: {path_text}")
        if not isinstance(keys, list) or not keys:
            raise ValidationError(f"member_keys[{path_text}] 必须是非空数组")
        if len(keys) > MEMBER_KEYS_LIMIT:
            raise ValidationError(f"member_keys[{path_text}] 最多 {MEMBER_KEYS_LIMIT} 个字段")
        normalized: list[str] = []
        for key in keys:
            key_text = _text(key, f"member_keys[{path_text}][]", max_length=100)
            if key_text in normalized:
                raise ValidationError(f"member_keys[{path_text}] 字段重复: {key_text}")
            normalized.append(key_text)
        result[path_text] = normalized
    return result


def _path_parts(path: str) -> list[str]:
    parts = path.split(".")
    if not path or any(not part for part in parts):
        raise ValidationError(f"属性路径不合法: {path!r}")
    return parts


def get_path(data: Any, path: str) -> Any:
    current = data
    for part in _path_parts(path):
        if not isinstance(current, dict) or part not in current:
            return _MISSING
        current = current[part]
    return current


def set_path(data: dict[str, Any], path: str, value: Any) -> None:
    parts = _path_parts(path)
    current = data
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            child = {}
            current[part] = child
        current = child
    current[parts[-1]] = value


class _Missing:
    pass


_MISSING = _Missing()


def _member_identity(item: Any, keys: list[str], path: str) -> tuple[Any, ...]:
    if not isinstance(item, dict):
        raise ValidationError(f"{path} 的成员必须是对象")
    missing = [key for key in keys if key not in item]
    if missing:
        raise ValidationError(f"{path} 的成员缺少身份字段: {', '.join(missing)}")
    identity: list[Any] = []
    for key in keys:
        value = item[key]
        try:
            hash(value)
        except TypeError:
            raise ValidationError(f"{path} 的身份字段 {key} 必须是标量") from None
        identity.append(value)
    return tuple(identity)


def _merge_member_fields(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(old)
    for key, value in new.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge_member_fields(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def merge_members(
    existing: list[Any], incoming: list[Any], keys: list[str], path: str
) -> list[Any]:
    """按身份合并成员；未提交字段与未提交成员保留，新身份追加。"""

    if not isinstance(existing, list):
        raise ValidationError(f"{path} 的现有值不是数组")
    if not isinstance(incoming, list) or not incoming:
        raise ValidationError(f"补丁中的 {path} 必须是非空数组")
    index: dict[tuple[Any, ...], int] = {}
    for position, item in enumerate(existing):
        identity = _member_identity(item, keys, path)
        if identity in index:
            raise ValidationError(
                f"{path} 的现有成员身份不唯一（{item!r}）；请增加 member_keys"
            )
        index[identity] = position
    merged = copy.deepcopy(existing)
    seen: set[tuple[Any, ...]] = set()
    for item in incoming:
        identity = _member_identity(item, keys, path)
        if identity in seen:
            raise ValidationError(f"补丁中的 {path} 成员身份重复: {item!r}")
        seen.add(identity)
        position = index.get(identity)
        if position is None:
            merged.append(copy.deepcopy(item))
            continue
        merged[position] = _merge_member_fields(merged[position], item)
    return merged


def _deep_merge(
    existing: Any, incoming: Any, path: str, member_keys: dict[str, list[str]]
) -> Any:
    if isinstance(existing, dict) and isinstance(incoming, dict):
        result = copy.deepcopy(existing)
        for key, value in incoming.items():
            child_path = f"{path}.{key}"
            result[key] = _deep_merge(
                result.get(key, _MISSING) if key in result else _MISSING,
                value,
                child_path,
                member_keys,
            )
        return result
    if (
        isinstance(existing, list)
        and isinstance(incoming, list)
        and path in member_keys
    ):
        return merge_members(existing, incoming, member_keys[path], path)
    return copy.deepcopy(incoming)


def _remove_matching(
    existing: list[Any], selectors: list[dict[str, Any]], path: str, keys: list[str]
) -> list[Any]:
    if not isinstance(existing, list):
        raise ValidationError(f"{path} 不是数组，不能移除成员")
    kept: list[Any] = []
    removed = 0
    for item in existing:
        matched = isinstance(item, dict) and any(
            all(item.get(key) == selector[key] for key in keys)
            for selector in selectors
        )
        if matched:
            removed += 1
        else:
            kept.append(item)
    if removed == 0:
        raise ValidationError(f"未找到要移除的成员: {path}")
    return kept


def apply_patch(entry: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """把已验证的 patch 应用到 memory 条目，返回新内容（不改原对象）。"""

    content = {
        "title": entry.get("title"),
        "summary": entry.get("summary"),
        "collection": entry.get("collection"),
        "topic": entry.get("topic"),
        "status": entry.get("status"),
        "aliases": copy.deepcopy(entry.get("aliases") or []),
        "body": copy.deepcopy(entry.get("body") or {"blocks": []}),
        "attributes": copy.deepcopy(entry.get("attributes") or {}),
        "member_keys": copy.deepcopy(entry.get("member_keys") or {}),
        "unknowns": copy.deepcopy(entry.get("unknowns") or []),
    }
    fields = patch.get("fields") or {}
    for key in ("title", "summary", "collection", "topic", "status", "aliases", "unknowns"):
        if key in fields:
            content[key] = copy.deepcopy(fields[key])
    member_keys = content["member_keys"]
    for path, keys in (patch.get("member_keys") or {}).items():
        if path in member_keys and member_keys[path] != keys:
            raise ValidationError(
                f"不能修改已声明的成员身份键: {path}（现有 {member_keys[path]}）"
            )
        member_keys[path] = copy.deepcopy(keys)
    for key, value in (patch.get("attributes") or {}).items():
        content["attributes"][key] = _deep_merge(
            content["attributes"].get(key, _MISSING) if key in content["attributes"] else _MISSING,
            value,
            key,
            member_keys,
        )
    for path, selectors in (patch.get("remove_members") or {}).items():
        if path not in member_keys:
            raise ValidationError(f"不能移除未声明成员身份键的列表: {path}")
        keys = member_keys[path]
        for selector in selectors:
            if set(selector) != set(keys):
                raise ValidationError(
                    f"移除 {path} 的成员必须且只能使用身份字段: {', '.join(keys)}"
                )
        current = get_path(content["attributes"], path)
        if current is _MISSING:
            raise ValidationError(f"属性不存在，无法移除成员: {path}")
        set_path(
            content["attributes"],
            path,
            _remove_matching(current, selectors, path, keys),
        )
    if patch.get("body") is not None:
        content["body"] = copy.deepcopy(patch["body"])
    for block_id, text in (patch.get("body_blocks") or {}).items():
        block = next(
            (item for item in content["body"]["blocks"] if item.get("block_id") == block_id),
            None,
        )
        if block is None:
            raise ValidationError(f"正文块不存在: {block_id}")
        if block.get("type") != "text":
            raise ValidationError(f"只有文本块可以改文字: {block_id}")
        block["text"] = text
    existing_ids = {item["block_id"] for item in content["body"]["blocks"]}
    for block in patch.get("add_blocks") or []:
        if block["block_id"] in existing_ids:
            raise ValidationError(f"block_id 已存在: {block['block_id']}")
        content["body"]["blocks"].append(copy.deepcopy(block))
        existing_ids.add(block["block_id"])
    return content


def normalize_content(raw: dict[str, Any]) -> dict[str, Any]:
    """规范化并校验 memory 内容（create 与 patch 合并后的结果都走这里）。"""

    title = _text(raw.get("title"), "title", max_length=200)
    summary = _optional_text(raw.get("summary"), "summary", max_length=2000)
    collection = _optional_text(raw.get("collection"), "collection", max_length=200)
    topic = _optional_text(raw.get("topic"), "topic", max_length=200)
    status = _optional_text(raw.get("status"), "status", max_length=200)
    aliases_raw = raw.get("aliases", [])
    if not isinstance(aliases_raw, list):
        raise ValidationError("aliases 必须是字符串数组")
    aliases: list[str] = []
    for item in aliases_raw:
        text = _text(item, "aliases[]", max_length=100)
        if text not in aliases:
            aliases.append(text)
    if len(aliases) > 20:
        raise ValidationError("aliases 最多 20 项")
    body = normalize_body(raw.get("body"))
    attributes = normalize_attributes(raw.get("attributes"))
    member_keys = normalize_member_keys(raw.get("member_keys"))
    for path in member_keys:
        value = get_path(attributes, path)
        if value is _MISSING:
            raise ValidationError(f"member_keys 指向的属性不存在: {path}")
        if not isinstance(value, list) or not all(
            isinstance(item, dict) for item in value
        ):
            raise ValidationError(f"member_keys 指向的属性不是对象数组: {path}")
        seen: set[tuple[Any, ...]] = set()
        for item in value:
            identity = _member_identity(item, member_keys[path], path)
            if identity in seen:
                raise ValidationError(
                    f"{path} 的成员身份重复（{item!r}）；请调整 member_keys 或数据"
                )
            seen.add(identity)
    unknowns_raw = raw.get("unknowns", [])
    if not isinstance(unknowns_raw, list):
        raise ValidationError("unknowns 必须是字符串数组")
    unknowns: list[str] = []
    for item in unknowns_raw:
        text = _text(item, "unknowns[]", max_length=200)
        if text not in unknowns:
            unknowns.append(text)
    if len(unknowns) > 50:
        raise ValidationError("unknowns 最多 50 项")
    if not (summary or body.get("blocks") or attributes or aliases or unknowns):
        raise ValidationError(
            "memory 至少需要 summary、body、attributes、aliases 或 unknowns 之一"
        )
    return {
        "title": title,
        "summary": summary,
        "collection": collection,
        "topic": topic,
        "status": status,
        "aliases": aliases,
        "body": body,
        "attributes": attributes,
        "member_keys": member_keys,
        "unknowns": unknowns,
    }


def memory_availability(entry: dict[str, Any]) -> tuple[bool | None, str]:
    """Derive a batch/whole-object availability view from current fields.

    Explicit ``attributes.决策.整批可用`` wins. Otherwise a pending/partial/
    defective status is blocked; a completed/usable status is open. This is a
    view only: it never rewrites the record or the original text.
    """

    attributes = entry.get("attributes") or {}
    decision = attributes.get("决策") if isinstance(attributes, dict) else None
    if isinstance(decision, dict) and isinstance(decision.get("整批可用"), bool):
        return decision["整批可用"], "open" if decision["整批可用"] else "blocked"
    status = str(entry.get("status") or "")
    blocked = ("待", "未完成", "部分", "暂停", "受限", "不可", "异常", "细裂", "缺陷", "返工")
    open_markers = ("完成", "成功", "可用", "正常", "已定稿")
    if any(marker in status for marker in blocked):
        return False, "blocked"
    if any(marker in status for marker in open_markers):
        return True, "open"
    return None, "unknown"


def memory_text_parts(entry: dict[str, Any]) -> list[str]:
    """用于字面检索的文本片段。"""

    parts: list[str] = [
        str(entry.get("kind") or ""),
        str(entry.get("title") or ""),
        str(entry.get("summary") or ""),
        str(entry.get("collection") or ""),
        str(entry.get("topic") or ""),
        str(entry.get("status") or ""),
    ]
    parts.extend(str(item) for item in entry.get("aliases") or [])
    for block in (entry.get("body") or {}).get("blocks") or []:
        if block.get("type") == "text":
            parts.append(str(block.get("text") or ""))
        else:
            ref = block.get("ref") or {}
            parts.extend([str(ref.get("note") or ""), str(ref.get("uri") or "")])

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                parts.append(str(key))
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        else:
            parts.append(str(value))

    walk(entry.get("attributes") or {})
    return parts
