"""小型共享工具。"""

from __future__ import annotations

import datetime as _dt
import re

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def utcnow() -> str:
    """固定返回带 UTC 偏移的秒级时间戳。"""

    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def milestone_replacements(events: list[dict]) -> dict[str, str]:
    return {event["supersedes"]: event["key"] for event in events if event.get("supersedes")}


def project_responsibility(events: list[dict]) -> dict:
    """按当时可见的分工解读该版记录，保留早期候选原貌。"""
    replaced = milestone_replacements(events)
    return next((e["responsibility"] for e in reversed(events)
                 if e["key"] not in replaced and e.get("responsibility")), {})


def decision_scope(event: dict) -> str:
    # 早期 decision 字段只用于产品判断。
    return event["decision"].get("scope", "product_project")


def resume_permissions(entry: dict) -> dict[str, bool]:
    """按条检查来源节点。无关进展不影响其他简历素材。"""
    events = entry.get("milestones", [])
    active = {e["key"] for e in events if e.get("effective", True) and not e.get("revoked")
              and e.get("metric", {}).get("kind") != "target"} - milestone_replacements(events).keys()
    return {item["key"]: bool(item["basis"]) and set(item["basis"]) <= active
            for item in (entry.get("external") or {}).get("items", [])}


def closeout_changed(entry: dict) -> bool:
    """只在当时有效的依据后来被更正时撤下摘要。普通进展不撤销阶段结论。"""
    cid = (entry.get("project_closeout") or {}).get("candidate_id")
    replaced = milestone_replacements(entry.get("milestones", []))
    affected = {e["key"] for e in entry.get("milestones", []) if e.get("dependency_issues")}
    if not cid or not (replaced or affected):
        return False
    approval = next((v for v in entry.get("versions", []) if v.get("candidate_id") == cid), None)
    if not approval:
        return True  # 无法核对更正与批准的先后，保留审批历史并要求复核。
    prior = approval["snapshot"].get("milestones", [])
    active = {e["key"] for e in prior if e.get("metric", {}).get("kind") != "target"} - milestone_replacements(prior).keys()
    return bool(active.intersection(set(replaced) | affected))


def project_validity(candidate: dict, entry: dict) -> dict:
    """正式审核状态不改写。按当前事实计算这份材料现在能否作为依据。"""
    if candidate["kind"] != "project":
        return {}
    status = candidate["status"]
    version = entry.get("version", 0)
    reason = {"pending": "pending_review", "rejected": "rejected", "superseded": "superseded"}.get(status)
    if status == "pending" and (candidate["base_version"] or 0) != version:
        reason = "basis_changed"
    if status == "approved":
        if (entry.get("project_closeout") or {}).get("candidate_id") == candidate["candidate_id"]:
            if closeout_changed(entry):
                reason = "basis_changed"
        elif candidate.get("applied_version") != version:
            reason = "historical_version"
    from .validity import candidate_issues
    problems = candidate_issues(candidate, entry)
    if problems and status in ("approved", "pending") and reason != "historical_version":
        reason = "basis_changed"
    if status == "approved" and candidate["operation"] == "metric":
        key = candidate["payload"]["key"]
        reason = "superseded" if key in milestone_replacements(entry.get("milestones", [])) else None
    return {"effective": reason is None, "invalid_reason": reason, "current_version": version,
            **({"dependency_issues":problems} if problems else {})}


def display_text(value: str) -> str:
    """把控制字符替换为可见占位符，避免终端转义注入。"""

    return _CONTROL_RE.sub("\ufffd", value)
