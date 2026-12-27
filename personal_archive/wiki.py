"""OpenKnowledge 项目页：登记处管审批，Wiki 管文档、链接与文档历史。"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from urllib.parse import unquote

from .errors import ArchiveError, ConflictError, NotFoundError, ValidationError
from .render import decision_lines, metric_lines, render_candidate_markdown
from .validity import dependent_projects, project_view
from .store import Store, atomic_write_text
from .util import closeout_changed, decision_scope, milestone_replacements, project_responsibility, project_validity, resume_permissions
from .validation import ENTRY_ID_RE

BRIDGE = Path(__file__).resolve().parents[1] / "integrations" / "openknowledge" / "bridge.mjs"


def fingerprint(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _native(settings, mode, **arguments):
    payload = {"vault": settings["vault"], "profile": settings["profile"], "mode": mode, **arguments}
    try:
        proc = subprocess.run(["node", str(BRIDGE)], input=json.dumps(payload), encoding="utf-8",
                              capture_output=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValidationError(f"OpenKnowledge 运行失败：{exc}") from exc
    if proc.returncode:
        raise ValidationError(proc.stderr.strip()[-1000:] or "OpenKnowledge 未返回成功回执")
    try:
        return json.loads(proc.stdout)
    except ValueError as exc:
        raise ValidationError("OpenKnowledge 回执无法解析") from exc


def _config_path(store):
    return store.home / "openknowledge.json"


def configuration(store):
    config = _config_path(store)
    if not config.is_file():
        return None
    settings = json.loads(config.read_text(encoding="utf-8"))
    marker = Path(settings["vault"]) / ".ok" / "personal-archive-owner.json"
    if settings["home"] != str(store.home.resolve()) or not marker.is_file():
        raise ConflictError("Wiki 与本档案绑定信息不匹配")
    if json.loads(marker.read_text(encoding="utf-8")) != {"home": settings["home"]}:
        raise ConflictError("目标 Wiki 属于另一份档案")
    return settings


def configure(store, target):
    if not Path(target).is_absolute():
        raise ValidationError("Wiki 路径须为绝对路径")
    vault, home = Path(target).resolve(), store.home.resolve()
    if home == vault or vault in home.parents or home in vault.parents:
        raise ValidationError("Wiki 和正式数据目录须分开")
    with Store(home / "wiki-sync").lock(timeout=60):
        current = configuration(store)
        if current:
            if current["vault"] != str(vault):
                raise ConflictError("本档案已有绑定的 Wiki")
            return current
        setup_marker = vault / ".personal-archive-setup.json"
        owned_setup = setup_marker.is_file() and json.loads(setup_marker.read_text(encoding="utf-8")) == {"home": str(home)}
        if vault.exists() and any(vault.iterdir()) and not owned_setup:
            raise ConflictError("新绑定需要独立空目录，以免接入已有的分享或覆盖文档")
        state = store.load()
        vault.mkdir(parents=True, exist_ok=True)
        settings = {"home": str(home), "vault": str(vault), "profile": str(home / "wiki-runtime"),
                    "start_audit": len(state["audit"])}
        atomic_write_text(setup_marker, json.dumps({"home": str(home)}))
        _native(settings, "init")
        atomic_write_text(vault / ".ok" / "personal-archive-owner.json", json.dumps({"home": str(home)}))
        atomic_write_text(_config_path(store), json.dumps(settings, ensure_ascii=False, indent=2))
        setup_marker.unlink(missing_ok=True)
        return settings


def _page(docpath, meta, body):
    text = (meta["title"] + "\n" if not body else body).strip() + "\n"
    return {"path": docpath, "meta": meta, "body": text, "signature": fingerprint([meta, text])}


def _link(docpath, label=None):
    if label:
        label = " ".join(label.split()).replace("|", "·").replace("[", "（").replace("]", "）")
        return f"[[{docpath}|{label}]]"
    return f"[[{docpath}]]"


def project_documents(state, project):
    if not ENTRY_ID_RE.fullmatch(project) or not project.startswith("prj-"):
        raise ValidationError("需要合法的项目 ID")
    entry = state["entries"].get(project)
    candidates = [c for c in state["candidates"].values() if c["entry_id"] == project and c["kind"] == "project"]
    if not entry and not candidates:
        raise NotFoundError(f"未找到项目或候选：{project}")
    entry = project_view(state, entry or {})
    title = entry.get("title") or candidates[0]["payload"]["title"]
    root = "projects/" + project
    index = root + "/project"
    events = entry.get("milestones", [])
    version = entry.get("version", 0)
    replaced = milestone_replacements(events)
    owners = project_responsibility(events)
    event_paths = {e["key"]: root + "/nodes/" + fingerprint(e["key"])[:24] for e in events}
    candidate_paths = {c["candidate_id"]: root + "/candidates/" + c["candidate_id"] for c in candidates}
    def source_path(sid):
        return root + "/sources/" + sid

    refs = {sid: state["sources"][sid] for sid in entry.get("source_ids", [])}
    source_uses = {}
    milestone_uses = {}
    docs = []
    review_links = []
    review_labels = {
        "pending_review": "待本人审核", "basis_changed": "依据已变，需重新送审",
        "superseded": "已由新版替代", "historical_version": "历史版本",
        "rejected": "已驳回", None: "已批准",
    }
    def meta(kind, label, effective, reason=None, **extra):
        return {"title": label, "doc_kind": kind, "project_id": project, "effective": effective,
                "invalid_reason": reason, **extra}
    def use(sid, reason):
        source_uses.setdefault(sid, set()).add(reason)
    def navigation(paths):
        return "\n".join("- " + _link(p) for p in paths)

    def decision_reference(event):
        return (_link(event_paths[event["key"]], "决策节点") + " · "
                + _link(source_path(event["source_id"]), "原始依据"))

    for event in events:
        key, sid = event["key"], event["source_id"]
        successor = replaced.get(key)
        reason = "superseded" if successor else event.get("invalid_reason")
        milestone_uses.setdefault(sid, set()).add(reason)
        info = meta("milestone", f"{title} · {event['type']} · {key}", reason is None, reason,
                    milestone_id=key, date=event.get("date"), source_id=sid)
        parts = [f"# {event['type']} · {title}", event["fact"], _link(index), "来源 " + _link(source_path(sid))]
        if event.get("decision"):
            decision = event["decision"]
            detail = [f"# {event['fact']}"]
            if owners and not successor:
                scope = decision_scope(event)
                info.update(responsibility_scope=scope, owner=owners[scope])
                label = "代码实现负责人" if scope == "code" else "产品与项目负责人"
                info["title"] = f"{title} · {event['fact'].splitlines()[0][:80]}"
                detail.append(f"**{label}**　{owners[scope]}")
            detail.extend(["## 取舍依据", decision["reason"], "## 结果与局限", decision["result"]])
            if decision.get("roles"):
                detail.extend(["## 当时的讨论记录", decision["roles"]])
            parts = [*detail, *parts[2:]]
        if successor:
            info["superseded_by"] = event_paths[successor]
            parts.append("替代节点 " + _link(event_paths[successor]))
        if event.get("supersedes"):
            parts.append("更正原节点 " + _link(event_paths[event["supersedes"]]))
        if event.get("metric"):
            info["metric_kind"] = event["metric"]["kind"]
            info["metric_period"] = event["metric"]["period"]
        if not successor and event.get("dependency_issues"):
            parts.insert(0, "**暂停使用**　" + "、".join(event["dependency_issues"]))
        if event.get("source_access") == "unavailable" or event.get("access_warnings"):
            parts.append("原件暂不可查，原审批记录保留。")
        for relation in event.get("related_projects", []):
            parts.append(relation["reason"] + "：" + _link("projects/" + relation["id"] + "/project"))
            for upstream_key in relation.get("basis") or event.get("pinned_basis", {}).get(relation["id"], []):
                path = "projects/" + relation["id"] + "/nodes/" + fingerprint(upstream_key)[:24]
                parts.append("引用节点 " + _link(path, upstream_key))
        docs.append(_page(event_paths[key], info, "\n\n".join(parts)))

    for candidate in sorted(candidates, key=lambda c: (c["submitted_at"], c["candidate_id"])):
        cid = candidate["candidate_id"]
        status = candidate["status"]
        validity = project_validity(candidate, entry)
        reason = validity["invalid_reason"]
        info = meta("candidate", f"{title} · {cid}", reason is None, reason, candidate_id=cid,
                    based_on=candidate["base_version"], review_status=status, applied_version=candidate.get("applied_version"))
        review_label = review_labels[reason]
        review_links.append("- " + _link(candidate_paths[cid], f"{review_label} · {cid}"))
        parts = ["**" + review_label + "**",
                 render_candidate_markdown(candidate, decision_reference=decision_reference),
                 "所属项目 " + _link(index, title)]
        if candidate.get("replaced_by"):
            info["superseded_by"] = candidate_paths[candidate["replaced_by"]]
            parts.append("新版候选 " + _link(info["superseded_by"]))
        if validity.get("dependency_issues"):
            parts.insert(1, "跨项目依据需复核　" + "、".join(validity["dependency_issues"]))
        links = []
        for source in candidate["payload"]["sources"]:
            sid = source["source_id"]
            if sid in refs and refs[sid] != source:
                raise ConflictError(f"项目候选的来源编号对应不同原件，须先核对：{sid}")
            refs.setdefault(sid, source)
            use(sid, reason)
            links.append(source_path(sid))
        parts.append(navigation(links))
        docs.append(_page(candidate_paths[cid], info, "\n\n".join(parts)))

    linked_notes = []
    for sid, source in sorted(refs.items()):
        # A newer draft includes the old sources for traceability. That citation does
        # not make a superseded observation current again.
        uses = milestone_uses.get(sid, source_uses.get(sid, {None}))
        reason = None if None in uses else sorted(uses)[0]
        label = source.get("label") or sid
        info = meta("source", label, reason is None, reason, source_id=sid)
        body = f"# {label}\n\n来源编号：{sid}\n\n原始引用：{source['locator']}\n\n" + _link(index)
        locator = source["locator"]
        if entry.get("source_access", {}).get(sid) == "unavailable":
            info["source_access"] = "unavailable"
            body += "\n\n原件暂不可查。访问状态与事实有效性分别记录。"
        if locator.startswith("wiki://"):
            target = unquote(locator.removeprefix("wiki://"))
            if target and not any(c in target for c in "[]\r\n") and ".." not in target.split("/"):
                note = _link(target.removesuffix(".md"), label)
                body += "\n\n知识库原件 " + note
                linked_notes.append("- " + note)
        elif locator.startswith(("file://", "https://", "http://")) and not any(c in locator for c in "<>\r\n"):
            body += "\n\n[查看原件](<" + locator + ">)"
        docs.append(_page(source_path(sid), info, body))

    parts = [f"# {title}", f"正式项目编号：{project}　版本：{version}"]
    parts.extend(line for line in metric_lines(events) if line)
    if (entry.get("disclosure") or {}).get("external_use") == "resume_only":
        allowed = resume_permissions(entry)
        links = []
        for item in entry["external"]["items"]:
            key = item["key"]
            label = "仅限求职简历" if allowed[key] else "依据已变，暂停使用"
            links.append("- " + _link(f"notes/{project}/resume/{key}", item["title"]) + " · " + label)
        parts.extend(["## 独立简历素材", "\n".join(links)])
    if linked_notes:
        parts.extend(["## 项目文档", "\n".join(dict.fromkeys(linked_notes))])
    if entry.get("organization"):
        parts.append("组织：" + entry["organization"])
    if any((entry.get("dates") or {}).values()):
        dates = entry["dates"]
        parts.append("项目时间：" + (dates.get("start") or "未知") + " 至 " + (dates.get("end") or "未知"))
    parts.extend(line for line in decision_lines(events, decision_reference) if line)
    for field, label in (("responsibilities", "职责"), ("personal_contribution", "已记录的个人贡献"), ("team_results", "团队结果")):
        if entry.get(field):
            parts.extend(["## " + label, "\n".join("- " + item for item in entry[field])])
    if closeout_changed(entry):
        old = candidate_paths[entry["project_closeout"]["candidate_id"]]
        parts.extend(["## 经历摘要待复核", "原依据已变或无法核实。查看" + _link(old, "历史审批") + "。"])
    elif entry.get("project_closeout"):
        parts.extend(["## 已批准的经历摘要", entry["project_closeout"]["summary"]])
    if events:
        current = [e for e in events if e["key"] not in replaced and e.get("effective",True) and not e.get("metric")]
        invalid = [e for e in events if e.get("dependency_issues") and e["key"] not in replaced]
        if invalid:
            parts.extend(["## 跨项目依据待复核", "\n".join(
                "- " + _link(event_paths[e["key"]]) + "　" + "、".join(e["dependency_issues"]) for e in invalid)])
        notices = sorted({notice for e in current for notice in e.get("access_warnings", [])})
        if notices:
            parts.append("、".join(notices))
        parts.extend(["## 当前可用的节点", "\n".join(f"- {e.get('date') or '日期未记'} · {_link(event_paths[e['key']], e['type'])} · {e['fact']}" for e in current)])
        relations = [f"- {r['reason']}　{_link('projects/' + r['id'] + '/project')}"
                     for e in current for r in e.get("related_projects", [])]
        if relations:
            parts.extend(["## 关联项目", "\n".join(dict.fromkeys(relations))])
    if replaced:
        parts.extend(["## 已取代节点", navigation([event_paths[k] for k in replaced])])
    if candidates:
        parts.extend(["## 审核记录", "\n".join(reversed(review_links))])
    if refs:
        parts.extend(["## 来源", "\n".join("- " + _link(source_path(sid), refs[sid].get("label") or sid)
                                          for sid in sorted(refs))])
    docs.append(_page(index, meta("project", title, bool(entry), None if entry else "pending_review",
                                 fact_version=version), "\n\n".join(parts)))
    return docs


def sync(store, project):
    settings = configuration(store)
    if not settings:
        raise ValidationError("请先为本档案配置 OpenKnowledge")
    sync_dir = store.home / "wiki-sync"
    with Store(sync_dir).lock(timeout=180):
        state = store.load()
        # A linked legacy project may never have been opened. Publish the target
        # before linking to it. OpenKnowledge builds the reverse link itself.
        root_docs = project_documents(state, project)
        targets = {rel["id"] for event in state["entries"].get(project, {}).get("milestones", [])
                   for rel in event.get("related_projects", [])}
        suggestions = []
        downstream = dependent_projects(state, project)
        targets = {pid for pid in targets if pid in state["entries"] and pid != project}
        for target in dict.fromkeys([*sorted(targets), *[d for d in downstream if d != project], project]):
            docs = root_docs if target == project else project_documents(state, target)
            receipt = sync_dir / (target + ".json")
            snapshot = fingerprint([d["signature"] for d in docs])
            if target in downstream and receipt.exists():
                previous = json.loads(receipt.read_text(encoding="utf8"))
                if previous.get("snapshot") == snapshot:
                    continue
            if not receipt.exists():
                atomic_write_text(receipt, '{"pages":{}}')
            result = _native(settings, "push", documents=docs, owner="personal-archive",
                             receipt=str(receipt.resolve()), project=target, snapshot=snapshot)
            suggestions.extend(result.get("suggestions", []))
        result["suggestions"] = suggestions
        return result


def after_write(store, result):
    project = result.get("entry_id", "")
    if project.startswith("prj-") and _config_path(store).exists():
        try:
            result["wiki"] = sync(store, project)
            result["wiki"]["project_page"] = f"projects/{project}/project"
            cid = (result.get("closeout_candidate") or {}).get("candidate_id") or result.get("candidate_id")
            if cid:
                result["wiki"]["candidate_page"] = f"projects/{project}/candidates/{cid}"
        except (ArchiveError, OSError, ValueError) as exc:
            result["wiki"] = {"status": "pending", "project": project, "detail": str(exc)}
    return result


def _matches_page(settings, name, cached):
    vault = Path(settings["vault"]).resolve()
    page = (vault / (name + ".md")).resolve()
    if not page.is_relative_to(vault):
        return False
    try:
        content = page.read_bytes().replace(b"\r\n", b"\n")
    except (FileNotFoundError, IsADirectoryError):
        return False
    return hashlib.sha256(content).hexdigest() == cached.get("bytes")


def check_review_copy(store, candidate):
    """候选正文仍以不可变的送审记录为准；不得让改过的 Wiki 页面冒用同一编号。"""
    project = candidate["entry_id"]
    if candidate["kind"] != "project" or not _config_path(store).exists():
        return
    settings = configuration(store)
    receipt = store.home / "wiki-sync" / (project + ".json")
    if not receipt.is_file():
        return  # 尚未投影的旧候选，沿用既有的正式候选查看与审批流程。
    name = f"projects/{project}/candidates/{candidate['candidate_id']}"
    cached = json.loads(receipt.read_text(encoding="utf-8"))["pages"].get(name)
    page = Path(settings["vault"]) / (name + ".md")
    if not cached:
        if page.exists():
            raise ConflictError("候选页尚无同步回执，请先同步并复核正式稿")
        return
    if not _matches_page(settings, name, cached):
        raise ConflictError("Wiki 候选页与已投影版本不一致；请先同步保留修改，再核对正式候选")


def pending(store):
    settings = configuration(store)
    if not settings:
        raise ValidationError("尚未绑定 Wiki")
    state = store.load()
    directory = store.home / "wiki-sync"
    ids = {e["entry_id"] for e in state["audit"][settings["start_audit"]:]
           if e.get("entry_id", "").startswith("prj-")}
    ids.update(p.stem for p in directory.glob("prj-*.json"))
    result = []
    for project in sorted(ids):
        receipt = directory / (project + ".json")
        current = json.loads(receipt.read_text(encoding="utf-8")) if receipt.exists() else {}
        docs = project_documents(state, project)
        if (current.get("snapshot") != fingerprint([d["signature"] for d in docs])
                or any(not _matches_page(settings, d["path"], current.get("pages", {}).get(d["path"], {}))
                       for d in docs)):
            result.append(project)
    return result


def native_tool(store, name=None, args=None):
    settings = configuration(store)
    if not settings:
        raise ValidationError("尚未绑定 Wiki")
    with Store(store.home / "wiki-sync").lock(timeout=180):
        return _native(settings, "tool" if name else "open", tool=name, args=args or {})
