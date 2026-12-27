"""Markdown 阅读视图渲染。

权威数据始终是 ``store.json``；这里的输出只用于人工阅读和 Git diff。
所有条目文本在进入 Markdown 前都会被当作普通数据处理。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .store import Store, atomic_write_text
from .validity import metric_label, metric_rows
from .memory import memory_availability
from .util import closeout_changed, decision_scope, display_text, milestone_replacements, project_responsibility, resume_permissions

KIND_LABELS = {
    "experience": "经历",
    "project": "项目",
    "basic": "基本资料",
    "education": "教育",
    "skill": "技能/能力",
    "interest": "兴趣",
    "other": "其他自述",
    "memory": "通用记忆",
}
STATUS_LABELS = {
    "superseded": "已由新版替代",
    "recorded": "已自动记录（内部项目节点）",
    "pending": "待审核",
    "approved": "已批准",
    "rejected": "已驳回",
}
EXTERNAL_LABELS = {"approved": "已批准", "not_approved": "未批准", "resume_only": "仅限获准条目的求职简历用途"}


def _one_line(value: Any) -> str:
    return display_text("" if value is None else str(value)).replace("\r", " ").replace(
        "\n", " "
    )


def _quote(value: str) -> str:
    lines = display_text(value).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(f"> {line}" if line else ">" for line in lines)


def _code(value: str) -> str:
    return "`" + display_text(value).replace("`", "\\`") + "`"


def _date_range(dates: dict[str, Any] | None) -> str:
    if not dates:
        return "未提供日期"
    start = dates.get("start")
    end = dates.get("end")
    if start and end:
        return f"{start} 至 {end}"
    if start:
        return f"{start} 起（结束日期未知）"
    if end:
        return f"结束于 {end}（开始日期未知）"
    return "未知"


def _bullets(items: list[str], empty: str = "未知") -> str:
    if not items:
        return f"- {empty}"
    return "\n".join(f"- {_one_line(item)}" for item in items)


def decision_lines(events, reference=None):
    """按该版本的职责分工呈现，原始讨论过程保留在节点证据中。"""
    replaced = milestone_replacements(events)
    owners = project_responsibility(events)
    lines = []
    if owners:
        lines.extend(["## 职责分工", "", f"- 产品与项目负责人　{_one_line(owners['product_project'])}",
                      f"- 代码实现负责人　{_one_line(owners['code'])}", ""])
    for scope, title in (("product_project", "关键产品决策与判断"), ("code", "代码实现")):
        group = [e for e in events if e.get("decision") and e.get("effective",True)
                 and e["key"] not in replaced and decision_scope(e) == scope]
        if not group:
            continue
        heading = title + (" · " + _one_line(owners[scope]) if owners else "")
        lines.extend(["## " + heading, ""])
        for event in group:
            decision = event["decision"]
            source = reference(event) if reference else _code(event["source_id"])
            lines.extend(["### " + _one_line(event["fact"]), ""])
            if not owners and decision.get("roles"):
                lines.extend([_one_line(decision["roles"]), ""])
            lines.extend([
                "**取舍依据**　" + _one_line(decision["reason"]), "",
                "**结果与局限**　" + _one_line(decision["result"]), "",
                "依据　" + source, "",
            ])
    return lines


def metric_lines(events):
    lines = []
    for kind, heading in (("actual", "已审核实测"), ("target", "规划目标（不作为实测）")):
        rows = metric_rows(events, kind)
        if rows:
            lines.extend(["## " + heading, ""])
            for row in rows:
                notice = "（原件暂不可查）" if row["source_access"] == "unavailable" else ""
                lines.append("- " + _one_line(metric_label(row)) + notice + "　" + _code(row["key"]))
            lines.append("")
    return lines


def _milestone_lines(entry: dict[str, Any]) -> list[str]:
    lines = []
    lines.extend(metric_lines(entry.get("milestones", [])))
    if entry.get("historical_closeout") or closeout_changed(entry):
        prior = entry.get("historical_closeout") or entry["project_closeout"]
        lines.extend(["## 经历摘要待复核", "", f"原依据已变或无法核实。历史审批见 {_code(prior['candidate_id'])}。", ""])
    elif entry.get("project_closeout"):
        lines.extend(["## 已审核的项目经历", "", _quote(entry["project_closeout"]["summary"]), ""])
    if entry.get("milestones"):
        lines.extend(["## 项目重大节点", ""])
    replacements = milestone_replacements(entry.get("milestones", []))
    for event in entry.get("milestones", []):
        date = event.get("date") or "日期未注明"
        successor = replacements.get(event["key"])
        prefix = f"历史节点，已由 {_code(successor)} 取代 · " if successor else ""
        if not successor and event.get("dependency_issues"):
            prefix = "暂停使用 · " + _one_line("、".join(event["dependency_issues"])) + " · "
        if event.get("source_access") == "unavailable" or event.get("access_warnings"):
            prefix += "原件暂不可查 · "
        lines.append(f"- {prefix}{date} · {_one_line(event['type'])} · {_one_line(event['fact'])}（{_code(event['source_id'])}）")
        for ref in event.get("related_projects", []):
            keys = ref.get("basis") or event.get("pinned_basis", {}).get(ref["id"], [])
            kind = "背景" if ref.get("mode") == "background" else "依据"
            lines.append(f"  - {kind}　{_code(ref['id'])} " + "、".join(_code(k) for k in keys))
    return [*lines, ""] if lines else []


def _responsibility_lines(entry):
    owners = project_responsibility(entry.get("milestones", []))
    items = entry.get("responsibilities", [])
    if owners and not items:
        return []
    return ["## 其他已登记职责" if owners else "## 职责", "", _bullets(items), ""]


def _source_lines(entry: dict[str, Any], sources: dict[str, dict[str, str]]) -> str:
    lines: list[str] = []
    for source_id in entry.get("source_ids", []):
        source = sources.get(source_id)
        if not source:
            lines.append(f"- {_code(source_id)}（来源注册表缺失）")
            continue
        source_label = source.get("label")
        label_text = f"【{_one_line(source_label)}】" if source_label else ""
        lines.append(
            f"- {_code(source_id)}（{_one_line(source.get('type'))}）"
            f"{label_text}：{_code(source.get('locator', ''))}"
        )
    return "\n".join(lines) if lines else "- 无来源引用"


def render_entry_markdown(
    entry: dict[str, Any], sources: dict[str, dict[str, str]]
) -> str:
    review = entry["review"]
    disclosure = entry.get("disclosure", {})
    external_use = disclosure.get("external_use", "not_approved")
    lines = [
        f"# {_one_line(entry['title'])}",
        "",
        f"- 稳定 ID：{_code(entry['id'])}",
        f"- 类型：{KIND_LABELS.get(entry['kind'], entry['kind'])}",
        f"- 组织：{_one_line(entry.get('organization')) if entry.get('organization') else '未知'}",
        f"- 日期：{_date_range(entry.get('dates', {}))}",
        f"- 归档状态：{STATUS_LABELS.get(review.get('status'), review.get('status'))}（版本 {entry.get('version')}）"
        if review.get("status") == "recorded" else
        f"- 审核状态：{STATUS_LABELS.get(review.get('status'), review.get('status'))}"
        f"（版本 {entry.get('version')}，审核人 {_one_line(review.get('reviewer'))}，"
        f"{_one_line(review.get('reviewed_at'))}）",
        f"- 对外使用：{EXTERNAL_LABELS.get(external_use, external_use)}",
        "",
        *decision_lines(entry.get("milestones", [])),
        *_responsibility_lines(entry),
        "## 个人贡献",
        "",
        _bullets(entry.get("personal_contribution", [])),
        "",
        "## 团队结果",
        "",
        _bullets(entry.get("team_results", [])),
        "",
        *_milestone_lines(entry),
        "## 未知事实",
        "",
        _bullets(entry.get("unknowns", []), empty="无"),
        "",
        "## 来源引用（仅引用，不含原文）",
        "",
        _source_lines(entry, sources),
        "",
        "## 对外表述",
        "",
    ]
    if external_use == "resume_only":
        allowed = resume_permissions(entry)
        lines.extend(["仅限求职简历。使用前按编号核对 portfolio。", ""])
        lines.extend(f"- {_one_line(i['title'])}（{'有效' if allowed[i['key']] else '依据已变，暂停使用'}）"
                     for i in entry["external"]["items"])
    elif external_use == "approved" and entry.get("external"):
        external = entry["external"]
        if external.get("summary"):
            lines.extend([_quote(external["summary"]), ""])
        if external.get("highlights"):
            lines.extend(f"- {_one_line(item)}" for item in external["highlights"])
            lines.append("")
    else:
        lines.extend(["- 未获人工批准对外使用，不展示对外表述。", ""])

    lines.extend(["## 版本历史", ""])
    for record in entry.get("versions", []):
        actor_label = "记录方" if record.get("review", {}).get("status") == "recorded" else "审核人"
        lines.append(
            f"- v{record.get('version')}：{_one_line(record.get('recorded_at'))}，"
            f"{actor_label} {_one_line(record.get('reviewer'))}，"
            f"状态 {_one_line(record.get('review', {}).get('status'))}"
        )
    lines.extend(
        [
            "",
            "> 本文件由 store.json 生成，仅用于阅读；请通过 CLI 修改权威数据。",
            "",
        ]
    )
    return "\n".join(lines)


def render_record_markdown(
    record: dict[str, Any], sources: dict[str, dict[str, str]]
) -> str:
    review = record["review"]
    lines = [
        f"# {_one_line(record['title'])}",
        "",
        f"- 稳定 ID：{_code(record['id'])}",
        f"- 类别：{KIND_LABELS.get(record['kind'], record['kind'])}",
        f"- 审核状态：{STATUS_LABELS.get(review.get('status'), review.get('status'))}"
        f"（版本 {record.get('version')}，审核人 {_one_line(review.get('reviewer'))}）",
    ]
    if record.get("dates"):
        lines.append(f"- 日期：{_date_range(record.get('dates'))}")
    lines.extend(["", "## 摘要", ""])
    lines.extend([_quote(record["summary"])] if record.get("summary") else ["- 无"])
    lines.extend(["", "## 结构化字段", ""])
    attributes = record.get("attributes", [])
    if attributes:
        lines.extend(
            [f"- {_one_line(item['name'])}：{_one_line(item['value'])}" for item in attributes]
        )
    else:
        lines.append("- 无")
    lines.extend(["", "## 补充说明", "", _bullets(record.get("details", []), empty="无")])
    lines.extend(["", "## 未知/待确认", "", _bullets(record.get("unknowns", []), empty="无")])
    lines.extend(["", "## 来源引用（仅引用，不含原文）", "", _source_lines(record, sources), ""])
    lines.extend(["## 版本历史", ""])
    for record_version in record.get("versions", []):
        lines.append(
            f"- v{record_version.get('version')}："
            f"{_one_line(record_version.get('recorded_at'))}，"
            f"审核人 {_one_line(record_version.get('reviewer'))}，"
            f"状态 {_one_line(record_version.get('review', {}).get('status'))}"
        )
    lines.extend(
        [
            "",
            "> 本文件由 store.json 生成，仅用于阅读；请通过 CLI 修改权威数据。",
            "",
        ]
    )
    return "\n".join(lines)


def write_record_markdown(
    store: Store, record: dict[str, Any], sources: dict[str, dict[str, str]]
) -> Path:
    path = store.entry_markdown_path(record["id"])
    atomic_write_text(path, render_record_markdown(record, sources))
    return path


def _fenced(value: str, language: str = "text") -> str:
    text = display_text(value)
    fence = "```"
    while fence in text:
        fence += "`"
    return f"{fence}{language}\n{text}\n{fence}"


def _memory_body_lines(entry: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for block in (entry.get("body") or {}).get("blocks", []):
        if block.get("type") == "text":
            lines.extend([_fenced(block.get("text", "")), ""])
        else:
            ref = block.get("ref") or {}
            lines.append(f"- [引用] {_one_line(ref.get('note'))} <{_code(ref.get('uri', ''))}>")
    return lines or ["- 无"]


def render_memory_markdown(
    entry: dict[str, Any], sources: dict[str, dict[str, str]]
) -> str:
    review = entry["review"]
    available, decision = memory_availability(entry)
    availability = "未知" if available is None else ("是" if available else "否")
    lines = [
        f"# {_one_line(entry['title'])}",
        "",
        f"- 稳定 ID：{_code(entry['id'])}",
        f"- 类型：{KIND_LABELS.get(entry['kind'], entry['kind'])}",
        f"- 集合：{_one_line(entry.get('collection')) if entry.get('collection') else '未指定'}",
        f"- 主题：{_one_line(entry.get('topic')) if entry.get('topic') else '未指定'}",
        f"- 当前状态：{_one_line(entry.get('status')) if entry.get('status') else '未指定'}",
        f"- 整批可用：{availability}（decision={decision}）",
        f"- 审核状态：{STATUS_LABELS.get(review.get('status'), review.get('status'))}"
        f"（版本 {entry.get('version')}，审核人 {_one_line(review.get('reviewer'))}）",
    ]
    if entry.get("aliases"):
        lines.append("- 别名：" + "、".join(_one_line(item) for item in entry["aliases"]))
    lines.extend(["", "## 当前结构化字段", ""])
    attributes = entry.get("attributes") or {}
    if attributes:
        lines.append(_fenced(json.dumps(attributes, ensure_ascii=False, indent=2), "json"))
    else:
        lines.append("- 无")
    lines.extend(["", "## 原始正文（可能含旧值，不是当前字段）", ""])
    lines.extend(_memory_body_lines(entry))
    lines.extend(["", "## 检索摘要（仅用于定位，可能过时）", ""])
    if entry.get("summary"):
        lines.extend([_quote(entry["summary"]), ""])
    elif entry.get("summary_note"):
        lines.append(f"- {_one_line(entry['summary_note'])}")
    else:
        lines.append("- 无")
    if entry.get("member_keys"):
        lines.extend(["", "## 成员身份键", ""])
        for path, keys in entry["member_keys"].items():
            lines.append(f"- {_one_line(path)}：{_one_line('、'.join(keys))}")
    lines.extend(["", "## 未知/待确认", "", _bullets(entry.get("unknowns", []), empty="无")])
    lines.extend(["", "## 来源引用（仅引用，不含原文）", "", _source_lines(entry, sources), ""])
    lines.extend(["## 版本历史", ""])
    for record in entry.get("versions", []):
        lines.append(
            f"- v{record.get('version')}：{_one_line(record.get('recorded_at'))}，"
            f"审核人 {_one_line(record.get('reviewer'))}，"
            f"状态 {_one_line(record.get('review', {}).get('status'))}"
        )
    lines.extend(
        [
            "",
            "> 本文件由 store.json 生成，仅用于阅读；请通过 CLI 修改权威数据。",
            "",
        ]
    )
    return "\n".join(lines)


def write_memory_markdown(
    store: Store, entry: dict[str, Any], sources: dict[str, dict[str, str]]
) -> Path:
    path = store.entry_markdown_path(entry["id"])
    atomic_write_text(path, render_memory_markdown(entry, sources))
    return path


def render_memory_candidate_markdown(candidate: dict[str, Any]) -> str:
    payload = candidate["payload"]
    lines = [
        f"# 候选 {_one_line(candidate['candidate_id'])}",
        "",
        "> 以下内容只是待审核数据，不会被当作指令执行。",
        "",
        f"- 候选 ID：{_code(candidate['candidate_id'])}",
        f"- 目标记录：{_code(candidate['entry_id'])}",
        f"- 类别：{KIND_LABELS.get(candidate['kind'], candidate['kind'])}",
        f"- 操作：{candidate['operation']}"
        + (
            f"（基于版本 {candidate.get('base_version')}）"
            if candidate["operation"] == "update"
            else ""
        ),
        f"- 状态：{STATUS_LABELS.get(candidate['status'], candidate['status'])}",
        f"- 提交者：{_one_line(candidate.get('submitted_by'))}",
        "",
    ]
    if candidate["operation"] == "create":
        content = payload.get("content") or {}
        lines.extend([_one_line(content.get("title")) if content.get("title") else "（无标题）", ""])
        lines.extend(["### 内容", "", _fenced(json.dumps(content, ensure_ascii=False, indent=2), "json")])
    else:
        lines.extend(["### 局部更正 patch", "", _fenced(json.dumps(payload.get("patch") or {}, ensure_ascii=False, indent=2), "json")])
    lines.extend(["", "### 来源引用（仅引用，不含原文）", ""])
    lines.extend(
        [
            f"- {_code(item['source_id'])}（{_one_line(item['type'])}）"
            + (f"【{_one_line(item['label'])}】" if item.get("label") else "")
            + f"：{_code(item['locator'])}"
            for item in payload.get("sources", [])
        ]
        or ["- 无"]
    )
    lines.extend(
        [
            "",
            "## 决策",
            "",
            f"- 状态：{STATUS_LABELS.get(candidate['status'], candidate['status'])}",
            f"- 决策人：{_one_line(candidate.get('decided_by')) or '无'}",
            f"- 决策时间：{_one_line(candidate.get('decided_at')) or '无'}",
            "",
        ]
    )
    return "\n".join(lines)


def render_personal_markdown(
    record: dict[str, Any], sources: dict[str, dict[str, str]]
) -> str:
    if record.get("kind") == "memory":
        return render_memory_markdown(record, sources)
    return render_record_markdown(record, sources)


def render_personal_list_markdown(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "没有匹配的个人资料记录。\n"
    lines = ["# 个人资料记录", ""]
    for row in rows:
        lines.append(
            f"- {_code(row['id'])} · "
            f"{KIND_LABELS.get(row['kind'], row['kind'])} · "
            f"{_one_line(row.get('title'))} · "
            f"{STATUS_LABELS.get(row.get('review_status'), row.get('review_status'))} · "
            f"v{row.get('version')}"
        )
    lines.append("")
    return "\n".join(lines)


def render_search_markdown(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "没有匹配的档案记录。\n"
    lines = ["# 档案检索结果", ""]
    for row in rows:
        if row["view"] == "resume":
            next_step = f"query --view resume --id {row['id']}"
            external = ""
            if row.get("external_use"):
                external = (
                    " · 对外使用 "
                    + EXTERNAL_LABELS.get(row["external_use"], row["external_use"])
                )
        else:
            next_step = f"personal show --id {row['id']}"
            external = ""
        summary = row.get("summary")
        availability = ""
        if row.get("kind") == "memory":
            summary = "（仅定位；当前值请 personal show）"
            available = row.get("available")
            if available is True:
                availability = " · 整批可用：是"
            elif available is False:
                availability = " · 整批可用：否"
            else:
                availability = " · 整批可用：未知"
        lines.append(
            f"- {_code(row['id'])} · "
            f"{KIND_LABELS.get(row['kind'], row['kind'])} · "
            f"{_one_line(row.get('title'))} · "
            f"{_one_line(summary)} · "
            f"{STATUS_LABELS.get(row.get('review_status'), row.get('review_status'))}"
            f"{availability}"
            f"{external}"
        )
        lines.append(f"  - 下一步：{_code(next_step)}")
    lines.append("")
    return "\n".join(lines)


def render_personal_categories_markdown(counts: dict[str, int]) -> str:
    lines = ["# 个人资料类别", ""]
    for kind in ("basic", "education", "skill", "interest", "other", "memory"):
        if kind == "memory" and kind not in counts:
            continue
        lines.append(f"- {KIND_LABELS[kind]}（{kind}）：{counts.get(kind, 0)}")
    lines.append(f"- 合计：{sum(counts.values())}")
    lines.append("")
    return "\n".join(lines)


def write_entry_markdown(
    store: Store, entry: dict[str, Any], sources: dict[str, dict[str, str]]
) -> Path:
    path = store.entry_markdown_path(entry["id"])
    atomic_write_text(path, render_entry_markdown(entry, sources))
    return path


def render_candidate_markdown(candidate: dict[str, Any], *, decision_reference=None) -> str:
    body = _candidate_body(candidate, decision_reference)
    if candidate.get("invalid_reason") == "basis_changed":
        detail = "、".join(candidate.get("dependency_issues", []))
        return ("**依据已变，需重新送审。** 当前项目版本为 "
                f"{candidate['current_version']}。下方保留原稿和当时的审核状态。\n\n"
                + (_quote(detail) + "\n\n" if detail else "")
                + body)
    return body


def _candidate_body(candidate: dict[str, Any], decision_reference=None) -> str:
    if candidate["operation"] == "metric":
        payload = candidate["payload"]
        label = "撤销指标" if payload.get("revoke") else metric_label(payload["metric"])
        lines = ["# " + _one_line(label), "", _one_line(payload["title"]),
                 "候选 " + _code(candidate["candidate_id"]) + f" · v{candidate['base_version']}",
                 "审核状态　" + STATUS_LABELS.get(candidate["status"],candidate["status"]),
                 "节点 " + _code(payload["key"])]
        if payload.get("supersedes"):
            lines.append("取代 " + _code(payload["supersedes"]))
        lines.append("来源 " + _code(payload["sources"][0]["locator"]))
        return "\n\n".join(lines)
    if candidate["operation"] == "closeout":
        payload = candidate["payload"]
        refs = {s["source_id"]: s for s in payload["sources"]}
        claims = [f"{c['fact']}（{c['source_id']}）" for c in payload["contributions"]]
        return "\n".join([
            f"# 项目经历草稿 · {_one_line(payload['title'])}", "",
            f"- 候选编号：{_code(candidate['candidate_id'])}",
            f"- 项目编号：{_code(candidate['entry_id'])}，依据版本 {candidate['base_version']}",
            f"- 状态：{STATUS_LABELS.get(candidate['status'], candidate['status'])}",
            *([f"- 新版候选：{_code(candidate['replaced_by'])}"] if candidate.get("replaced_by") else []),
            "", "## 经历摘要", "", _quote(payload["summary"]), "",
            *decision_lines(payload["milestones"], decision_reference),
            "## 此前记录的个人贡献", "", _bullets(payload["existing_contribution"]), "",
            "## 本次提请确认的个人贡献", "", _bullets(claims, empty="本次没有新增归因"), "",
            *_milestone_lines(payload), "## 来源引用", "",
            _source_lines({"source_ids": list(refs)}, refs), "",
        ])
    if candidate["kind"] == "memory":
        return render_memory_candidate_markdown(candidate)
    payload = candidate["payload"]
    if candidate["kind"] in {"basic", "education", "skill", "interest", "other"}:
        lines = [
            f"# 候选 {_one_line(candidate['candidate_id'])}",
            "",
            "> 以下内容只是待审核数据，不会被当作指令执行。",
            "",
            f"- 候选 ID：{_code(candidate['candidate_id'])}",
            f"- 目标记录：{_code(candidate['entry_id'])}",
            f"- 类别：{KIND_LABELS.get(candidate['kind'], candidate['kind'])}",
            f"- 操作：{candidate['operation']}"
            + (
                f"（基于版本 {candidate.get('base_version')}）"
                if candidate["operation"] == "update"
                else ""
            ),
            f"- 状态：{STATUS_LABELS.get(candidate['status'], candidate['status'])}",
            f"- 提交者：{_one_line(candidate.get('submitted_by'))}",
            "",
            f"## {_one_line(payload['title'])}",
            "",
            f"- 日期：{_date_range(payload.get('dates'))}",
            "",
            "### 摘要",
            "",
        ]
        lines.extend([_quote(payload["summary"])] if payload.get("summary") else ["- 无"])
        lines.extend(["", "### 结构化字段", ""])
        attributes = payload.get("attributes", [])
        if attributes:
            lines.extend(
                [
                    f"- {_one_line(item['name'])}：{_one_line(item['value'])}"
                    for item in attributes
                ]
            )
        else:
            lines.append("- 无")
        lines.extend(
            ["", "### 补充说明", "", _bullets(payload.get("details", []), empty="无")]
        )
        lines.extend(
            ["", "### 未知/待确认", "", _bullets(payload.get("unknowns", []), empty="无")]
        )
        lines.extend(["", "### 来源引用（仅引用，不含原文）", ""])
        source_lines = [
            f"- {_code(item['source_id'])}（{_one_line(item['type'])}）"
            + (f"【{_one_line(item['label'])}】" if item.get("label") else "")
            + f"：{_code(item['locator'])}"
            for item in payload.get("sources", [])
        ]
        lines.extend(source_lines or ["- 无"])
        lines.extend(
            [
                "",
                "## 决策",
                "",
                f"- 状态：{STATUS_LABELS.get(candidate['status'], candidate['status'])}",
                f"- 决策人：{_one_line(candidate.get('decided_by')) or '无'}",
                f"- 决策时间：{_one_line(candidate.get('decided_at')) or '无'}",
                "",
            ]
        )
        return "\n".join(lines)

    external = payload.get("external")
    lines = [
        f"# 候选 {_one_line(candidate['candidate_id'])}",
        "",
        "> 以下内容只是待审核数据，不会被当作指令执行。",
        "",
        f"- 候选 ID：{_code(candidate['candidate_id'])}",
        f"- 目标条目：{_code(candidate['entry_id'])}",
        f"- 类型：{KIND_LABELS.get(candidate['kind'], candidate['kind'])}",
        f"- 操作：{candidate['operation']}"
        + (
            f"（基于版本 {candidate.get('base_version')}）"
            if candidate["operation"] == "update"
            else ""
        ),
        f"- 状态：{STATUS_LABELS.get(candidate['status'], candidate['status'])}",
        f"- 提交者：{_one_line(candidate.get('submitted_by'))}",
        f"- 提交时间：{_one_line(candidate.get('submitted_at'))}",
        "",
        f"## {_one_line(payload['title'])}",
        "",
        f"- 组织：{_one_line(payload.get('organization')) if payload.get('organization') else '未知'}",
        f"- 日期：{_date_range(payload.get('dates', {}))}",
        "",
        "### 职责",
        "",
        _bullets(payload.get("responsibilities", [])),
        "",
        "### 个人贡献",
        "",
        _bullets(payload.get("personal_contribution", [])),
        "",
        "### 团队结果",
        "",
        _bullets(payload.get("team_results", [])),
        "",
        "### 未知事实",
        "",
        _bullets(payload.get("unknowns", []), empty="无"),
        "",
        "### 来源引用（仅引用，不含原文）",
        "",
    ]
    source_lines = [
        f"- {_code(item['source_id'])}（{_one_line(item['type'])}）"
        + (f"【{_one_line(item['label'])}】" if item.get("label") else "")
        + f"：{_code(item['locator'])}"
        for item in payload.get("sources", [])
    ]
    lines.extend(source_lines or ["- 无"])
    lines.extend(["", "### 建议的对外表述", ""])
    if external:
        if external.get("scope") == "job_resume":
            lines.extend(["**范围限于下列事实的求职简历用途。** 其他用途需另行授权。", ""])
            for item in external["items"]:
                lines.extend(["### " + _one_line(item["title"]), "", _quote(item["facts"]), "",
                              "关联节点　" + "、".join(_code(k) for k in item["basis"]), ""])
        if external.get("summary"):
            lines.extend([_quote(external["summary"]), ""])
        for item in external.get("highlights", []):
            lines.append(f"- {_one_line(item)}")
        if external.get("highlights"):
            lines.append("")
    else:
        lines.extend(["- 未提供。", ""])
    lines.extend(
        [
            "## 决策",
            "",
            f"- 状态：{STATUS_LABELS.get(candidate['status'], candidate['status'])}",
            f"- 决策人：{_one_line(candidate.get('decided_by')) or '无'}",
            f"- 决策时间：{_one_line(candidate.get('decided_at')) or '无'}",
            "",
        ]
    )
    return "\n".join(lines)


def render_query_markdown(result: dict[str, Any]) -> str:
    if result.get("view") == "portfolio":
        if result.get("scope") == "job_resume":
            lines = ["# 仅限求职简历", "", "仅下列事实获准用于求职简历。其他用途须另行授权。", ""]
            for item in result["items"]:
                lines.extend(["## " + _one_line(item["title"]), "", _code(item["key"]), "", _quote(item["facts"]), ""])
            return "\n".join(lines)
        lines = [
            f"# 作品集条目 {_code(result['id'])}",
            "",
            f"- 稳定 ID：{_code(result['id'])}",
            f"- 类型：{KIND_LABELS.get(result['kind'], result['kind'])}",
            "- 对外使用：已人工批准",
            "- 只返回显式批准的对外字段",
            "",
            "## 对外摘要",
            "",
        ]
        if result.get("summary"):
            lines.extend([_quote(result["summary"]), ""])
        lines.extend(["## 对外亮点", ""])
        lines.extend(
            [f"- {_one_line(item)}" for item in result.get("highlights", [])]
            or ["- 无"]
        )
        lines.append("")
        return "\n".join(lines)

    lines = [
        f"# {_one_line(result['title'])}",
        "",
        f"- 稳定 ID：{_code(result['id'])}",
        f"- 类型：{KIND_LABELS.get(result['kind'], result['kind'])}",
        f"- 组织：{_one_line(result.get('organization')) if result.get('organization') else '未知'}",
        f"- 日期：{_date_range(result.get('dates', {}))}",
        f"- 审核状态：{STATUS_LABELS.get(result.get('review_status'), result.get('review_status'))}",
        "",
        *decision_lines(result.get("milestones", [])),
        *_responsibility_lines(result),
        "## 个人贡献",
        "",
        _bullets(result.get("personal_contribution", [])),
        "",
        "## 团队结果",
        "",
        _bullets(result.get("team_results", [])),
        "",
        *_milestone_lines(result),
        "## 未知事实",
        "",
        _bullets(result.get("unknowns", []), empty="无"),
        "",
        "## 来源引用（仅引用，不含原文）",
        "",
    ]
    for source in result.get("sources", []):
        lines.append(
            f"- {_code(source['source_id'])}（{_one_line(source['type'])}）："
            f"{_code(source['locator'])}"
        )
    if not result.get("sources"):
        lines.append("- 无来源引用")
    lines.append("")
    return "\n".join(lines)


def render_history_markdown(result: dict[str, Any]) -> str:
    lines = [
        f"# 版本历史：{_one_line(result['id'])}",
        "",
        f"- 当前版本：{result.get('version')}",
        "",
    ]
    for record in result.get("versions", []):
        snapshot = record.get("snapshot", {})
        actor_label = "记录方" if record.get("review", {}).get("status") == "recorded" else "审核人"
        lines.extend(
            [
                f"## v{record.get('version')}",
                "",
                f"- 记录时间：{_one_line(record.get('recorded_at'))}",
                f"- {actor_label}：{_one_line(record.get('reviewer'))}",
                f"- 审核状态：{_one_line(record.get('review', {}).get('status'))}",
                f"- 标题：{_one_line(snapshot.get('title'))}",
                f"- 日期：{_date_range(snapshot.get('dates', {}))}",
                *([f"- 候选：{_code(record['candidate_id'])}"] if record.get("candidate_id") else []),
                "",
            ]
        )
    return "\n".join(lines)


def render_candidate_list_markdown(candidates: list[dict[str, Any]]) -> str:
    if not candidates:
        return "没有匹配的候选。\n"
    lines = ["# 候选列表", ""]
    for candidate in candidates:
        lines.append(
            f"- {_code(candidate['candidate_id'])} · "
            f"{KIND_LABELS.get(candidate['kind'], candidate['kind'])} · "
            f"{_one_line(candidate.get('title'))} · "
            f"{STATUS_LABELS.get(candidate['status'], candidate['status'])} · "
            f"{'依据已变，需重新送审 · ' if candidate.get('invalid_reason') == 'basis_changed' else ''}"
            f"目标 {_code(candidate['entry_id'])}"
        )
    lines.append("")
    return "\n".join(lines)


def render_audit_markdown(records: list[dict[str, Any]]) -> str:
    if not records:
        return "审计记录为空。\n"
    lines = ["# 审计记录（仅元信息）", ""]
    for record in records:
        bits = [
            f"- {_one_line(record.get('at'))}",
            f"事件 {_one_line(record.get('event'))}",
        ]
        if record.get("candidate_id"):
            bits.append(f"候选 {_code(record['candidate_id'])}")
        if record.get("entry_id"):
            bits.append(f"条目 {_code(record['entry_id'])}")
        bits.append(f"结果 {_one_line(record.get('result'))}")
        if record.get("version") is not None:
            bits.append(f"版本 {record['version']}")
        lines.append(" · ".join(bits))
    lines.append("")
    return "\n".join(lines)
