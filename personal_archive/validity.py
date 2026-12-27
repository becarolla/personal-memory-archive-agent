"""在同一份登记快照中按不可变的项目节点键核对依据。只派生视图，不改历史。"""
from __future__ import annotations

from .errors import ConflictError, ValidationError
from .util import milestone_replacements


def _usable(events):
    replaced = milestone_replacements(events)
    return {e["key"]: e for e in events if e["key"] not in replaced and not e.get("revoked")}


def _facts(events):
    return [k for k, e in _usable(events).items() if e.get("metric", {}).get("kind") != "target"]


def pin_references(event, entries):
    """兼容旧输入。唯一事实可自动绑定，多条时不得臆测依赖。"""
    for ref in event.get("related_projects", []):
        target = entries.get(ref["id"])
        if not target or target["kind"] != "project":
            raise ValidationError("关联目标项目尚未建档，请先核对项目编号")
        if ref.get("mode") == "background":
            continue
        facts = _facts(target.get("milestones", []))
        if "basis" not in ref:
            if len(facts) != 1:
                raise ValidationError("无法唯一确定上游依据，请列出 basis 节点键或明确标记 mode=background")
            event.setdefault("pinned_basis", {})[ref["id"]] = facts
        elif not set(ref["basis"]) <= set(facts):
            raise ConflictError("上游依据不存在、已失效或属于目标，不能作为事实引用")


def _legacy_basis(state, project, key, upstream):
    # 旧关联没有节点键。按审计顺序复原登记时点，绝不能绑定到今天的新版。
    versions = state["entries"][project].get("versions", [])
    version = next((v["version"] for v in versions
                    if any(m["key"] == key for m in v["snapshot"].get("milestones", []))), None)
    prior = None
    for row in state["audit"]:
        if row.get("entry_id") == project and row.get("version") == version and version is not None:
            break
        if row.get("entry_id") == upstream and row.get("version"):
            prior = row["version"]
    else:
        return []
    snapshot = next((v["snapshot"] for v in state["entries"].get(upstream, {}).get("versions", [])
                     if v["version"] == prior), {})
    # 旧版多义链接不能事后猜测；无法精确绑定的历史依据要求复核。
    keys = _facts(snapshot.get("milestones", []))
    return keys if len(keys) == 1 else []


def dependent_projects(state, project):
    """找出受影响的下游（可跨多层）。不跟随背景和已取代节点。"""
    graph = {}
    for pid, entry in state["entries"].items():
        for event in _usable(entry.get("milestones", [])).values():
            for ref in event.get("related_projects", []):
                if ref.get("mode") != "background":
                    graph.setdefault(ref["id"], set()).add(pid)
    seen, todo = {project}, [project]
    for parent in todo:
        for pid in sorted(graph.get(parent, ())):
            if pid not in seen:
                seen.add(pid)
                todo.append(pid)
    return todo[1:]


def project_view(state, entry):
    """核对跨项目依赖。旧实测能否引用由审核与更正决定，原件可访问性仅作提示。"""
    if entry.get("kind") != "project" or not entry.get("milestones"):
        return entry
    cache, active = {}, {}
    entries = state["entries"]

    def resolve(pid, key, path):
        pair = (pid, key)
        if pair in path:
            return [f"{pid}/{key} 存在循环依赖"], []
        if pair in cache:
            return cache[pair]
        project = entries.get(pid, {})
        if pid not in active:
            active[pid] = _usable(project.get("milestones", []))
        node = active[pid].get(key)
        if not node:
            successor = milestone_replacements(project.get("milestones", [])).get(key)
            cause = f"已由 {successor} 取代" if successor else "缺少有效的登记节点"
            return [f"{pid}/{key} {cause}"], []
        if node.get("metric", {}).get("kind") == "target":
            return [f"{pid}/{key} 是规划目标，不能当作实测"], []
        if node.get("source_id") not in state["sources"]:
            return [f"{pid}/{key} 缺少原始登记记录"], []
        issues, warnings = [], []
        sid = node["source_id"]
        if project.get("source_access", {}).get(sid) == "unavailable":
            warnings.append(f"{pid}/{key} 原件暂不可查")
        for ref in node.get("related_projects", []):
            if ref.get("mode") == "background":
                continue
            target = ref["id"]
            basis = ref.get("basis") or node.get("pinned_basis", {}).get(target)
            if not basis:
                basis = _legacy_basis(state, pid, key, target)
            if not basis:
                issues.append(f"{target} 无法复原原始依据，请明确引用节点")
            for upstream_key in basis:
                problems, notices = resolve(target, upstream_key, path | {pair})
                issues.extend(problems)
                warnings.extend(notices)
        cache[pair] = list(dict.fromkeys(issues)), list(dict.fromkeys(warnings))
        return cache[pair]

    result = []
    replaced = milestone_replacements(entry["milestones"])
    for event in entry["milestones"]:
        e = dict(event)
        if e.get("revoked"):
            e.update(effective=False, invalid_reason="revoked")
        elif e.get("related_projects") and e["key"] not in replaced:
            problems, warnings = resolve(entry["id"], e["key"], set())
            if problems:
                e.update(effective=False, invalid_reason="basis_changed", dependency_issues=problems)
            if warnings:
                e["access_warnings"] = warnings
        access = entry.get("source_access", {}).get(e["source_id"])
        if access:
            e["source_access"] = access
        result.append(e)
    return {**entry, "milestones": result}


def issues_for(entry, keys=None):
    active = _usable(entry.get("milestones", []))
    return sorted({msg for key, e in active.items() if keys is None or key in keys
                   for msg in e.get("dependency_issues", [])})


def candidate_issues(candidate, entry):
    if candidate["kind"] != "project" or candidate["operation"] == "metric":
        return []
    payload = candidate["payload"]
    if candidate["operation"] == "closeout":
        keys = set(_usable(payload["milestones"]))
    elif (payload.get("external") or {}).get("scope") == "job_resume":
        keys = {k for i in payload["external"]["items"] for k in i["basis"]}
    else:
        keys = None
    return issues_for(entry, keys)


def metric_label(metric):
    kind = "实测" if metric["kind"] == "actual" else "目标"
    return f"{kind} · {metric['period']} · {metric['name']} {metric['value']} {metric['unit']}"


def metric_event(entry, payload):
    previous = payload.get("supersedes")
    metric = payload.get("metric")
    events = entry.get("milestones", [])
    if any(e["key"] == payload["key"] for e in events):
        raise ConflictError("该节点键已存在，请使用新键")
    active = _usable(events)
    node = dict(key=payload["key"], source_id=payload["sources"][0]["source_id"], date=None)
    if previous:
        old = active.get(previous, {}).get("metric")
        if not old:
            raise ConflictError("须引用仍有效的已审核指标")
        node["supersedes"] = previous
        if payload.get("revoke"):
            return dict(node, type="撤销指标", fact="撤销 " + metric_label(old), revoked=True)
    def identity(m):
        return tuple(m[k] for k in ("kind", "name", "period", "unit"))
    if previous and identity(old) != identity(metric):
        raise ConflictError("更正必须是同一性质、名称、统计期和单位的指标")
    if not previous and any(identity(e["metric"]) == identity(metric) for e in active.values() if e.get("metric")):
        raise ConflictError("该口径已有记录，请通过 supersedes 更正")
    return dict(node, type="实测" if metric["kind"] == "actual" else "目标",
                fact=metric_label(metric), metric=metric)


def metric_rows(events, kind):
    return [dict(e["metric"], key=e["key"], source_id=e["source_id"],
                 source_access=e.get("source_access", "unknown"), approval_candidate=e["metric_approval"])
            for e in _usable(events).values() if e.get("metric", {}).get("kind") == kind
            and e.get("metric_approval") and e.get("effective", True)]
