"""本机项目身份、持续授权与文档检查点。与项目版本、审核及对外授权分离。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .errors import ConflictError, ValidationError
from .store import atomic_write_text
from .util import utcnow

SCOPE = "internal_milestones"


def _text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise ValidationError("项目绑定字段必须是非空短文本")
    return value.strip()


def _path(store):
    return store.home / "project-bindings.json"


def load(store):
    if not hasattr(store, "home"):  # 内存存储不随库持久化授权
        return {}
    path = _path(store)
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if (payload["format"] != 1 or payload["home"] != str(store.home.resolve())
                or not isinstance(payload["projects"], dict)):
            raise ValueError
        for pid, row in payload["projects"].items():
            if (not pid.startswith("prj-") or type(row["active"]) is not bool
                    or row["scope"] != SCOPE or not Path(row["root"]).is_absolute()
                    or not isinstance(row["aliases"], list) or not isinstance(row["files"], list)
                    or not row["files"] or not row["authorization"]):
                raise ValueError
        return payload["projects"]
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise ConflictError("项目绑定无效或来自其他库，暂停自动记录") from exc


def _save(store, projects):
    payload = dict(format=1, home=str(store.home.resolve()), projects=projects)
    atomic_write_text(_path(store), json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def _names(pid, row):
    names = [pid, *row["aliases"], Path(row["root"]).name, row["root"]]
    return {s.replace("\\", "/").rstrip("/").casefold() for s in names}


def match_names(projects, keyword):
    if not keyword:
        return set()
    needle = keyword.replace("\\", "/").rstrip("/").casefold()
    return {pid for pid, row in projects.items() if needle in _names(pid, row)}


def _root(value):
    root = Path(_text(value))
    if not root.is_absolute() or not root.is_dir() or root == root.parent:
        raise ValidationError("工作区须为已有项目的绝对目录")
    return root.resolve(strict=True)


def _document(root, name):
    rel = Path(_text(name))
    if (rel.anchor or ".." in rel.parts or rel.suffix.lower() != ".md"
            or any(p.startswith(".") or ":" in p for p in rel.parts)
            or rel.parts[0].lower() in {"data", "openknowledge", "_local"}):
        raise ValidationError("只允许项目内明确指定的 Markdown 证据")
    path = root / rel
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 8_000_000:
        raise ValidationError("证据缺失、为链接或过大")
    return path


def _snapshot(row):
    root = _root(row["root"])
    if root != Path(row["root"]):
        raise ConflictError("项目目录实际指向已变化")
    return {name: hashlib.sha256(_document(root, name).read_bytes()).hexdigest()
            for name in row["files"]}


def bind(store, raw):
    fields = {"entry_id", "root", "aliases", "files", "scope", "authorization"}
    if (not isinstance(raw, dict) or set(raw) != fields or raw["scope"] != SCOPE
            or not isinstance(raw["aliases"], list) or not isinstance(raw["files"], list)
            or not 1 <= len(raw["files"]) <= 20):
        raise ValidationError("须明确提供项目 ID、目录、别名、文档、内部授权范围和依据")
    pid = _text(raw["entry_id"])
    root = _root(raw["root"])
    if root.is_relative_to(store.home.resolve()):
        raise ValidationError("档案目录不能作为项目工作区")
    row = dict(scope=SCOPE, active=True, root=str(root),
               aliases=sorted({_text(a) for a in raw["aliases"]}),
               files=sorted({_document(root, n).relative_to(root).as_posix() for n in raw["files"]}),
               authorization=_text(raw["authorization"]))
    with store.lock():
        state = store.load()
        entries = state["entries"]
        if entries.get(pid, {}).get("kind") != "project":
            raise ValidationError("绑定前须按现有项目 ID 核对")
        projects = load(store)
        names = _names(pid, row)
        for other, entry in entries.items():
            if other != pid and entry["kind"] == "project" and (
                    names & {other.casefold(), entry["title"].casefold()}):
                raise ConflictError("项目别名与已有项目冲突")
        for other, binding in projects.items():
            if other != pid:
                path = Path(binding["root"])
                if names & _names(other, binding) or root.is_relative_to(path) or path.is_relative_to(root):
                    raise ConflictError("已登记同名或重叠的项目目录")
        before = projects.get(pid, {})
        same = all(before.get(k) == v for k, v in row.items())
        if not same:
            history = list(before.get("history", []))
            history.append(dict(action="grant", at=utcnow(), **row))
            projects[pid] = dict(**row, history=history)
            _save(store, projects)
    return dict(entry_id=pid, active=True, scope=SCOPE, duplicate=same)


def revoke(store, pid):
    with store.lock():
        projects = load(store)
        if pid not in projects:
            raise ValidationError("项目未绑定")
        row = projects[pid]
        if row["active"]:
            row["active"] = False
            row["history"].append(dict(action="revoke", at=utcnow()))
            _save(store, projects)
    return dict(entry_id=pid, active=False)


def require_access(store, pid, workspace, token=None):
    """由节点事务在持有同一把锁时调用。未登记项目保留原人工授权入口。"""
    projects = load(store)
    row = projects.get(pid)
    if not row and workspace is None and token is None:
        return
    if not row or not row["active"]:
        raise ConflictError("项目未授权或已撤销")
    if workspace is None or _root(workspace) != Path(row["root"]):
        raise ConflictError("请提供与此项目绑定一致的 --workspace 绝对目录")
    if token is not None and token != _token(row, _snapshot(row)):
        raise ConflictError("证据或授权已变化，重新核对后再写入")


def _token(row, docs):
    parts = [row["history"][-1], len(row["history"]), docs]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def watch(store, pid=None):
    projects = load(store)
    if pid and pid not in projects:
        raise ValidationError("项目未绑定")
    rows = []
    for key, row in projects.items():
        if pid and key != pid:
            continue
        item = dict(entry_id=key, active=row["active"], scope=row["scope"])
        rows.append(item)
        if not row["active"]:
            continue
        try:
            docs = _snapshot(row)
            checked = row.get("checked", {})
            changed = [n for n, digest in docs.items() if digest != checked.get("docs", {}).get(n)]
            item.update(root=row["root"], changed=changed, token=_token(row, docs),
                        last_checked=checked.get("at"), last_version=checked.get("version"))
        except (OSError, RuntimeError, ConflictError, ValidationError):
            item["problem"] = "指定文档或目录异常，保留上次检查点，需人工核对"
    return rows


def checked(store, raw):
    if (not isinstance(raw, dict) or set(raw) != {"entry_id", "token", "keys", "reason"}
            or not isinstance(raw["keys"], list)):
        raise ValidationError("核对回执须包含项目、证据令牌、节点键列表和判断依据")
    pid = _text(raw["entry_id"])
    keys = sorted({_text(k) for k in raw["keys"]})
    reason = _text(raw["reason"])
    with store.lock():
        projects = load(store)
        row = projects.get(pid)
        if not row or not row["active"]:
            raise ConflictError("项目未授权或已撤销")
        docs = _snapshot(row)
        if _token(row, docs) != raw["token"]:
            raise ConflictError("文档或授权已变动，不能确认旧检查结果")
        entry = store.load()["entries"].get(pid)
        if not entry:
            raise ConflictError("项目已不存在")
        events = entry.get("milestones", [])
        live = {e["key"] for e in events} - {e.get("supersedes") for e in events}
        if not set(keys) <= live:
            raise ConflictError("收据引用了未入库或已取代节点")
        receipt = dict(at=utcnow(), version=entry["version"], keys=keys, reason=reason, docs=docs)
        row["checked"] = receipt
        _save(store, projects)
        return dict(entry_id=pid, checked=True, version=entry["version"], keys=keys)
