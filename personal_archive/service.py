"""档案服务：候选、审核、视图查询和版本历史。"""

from __future__ import annotations

import copy
from . import project_access
from pathlib import Path
from typing import Any

from .errors import (
    ConflictError,
    CorruptStoreError,
    NotFoundError,
    ValidationError,
    ViewDeniedError,
)
from .memory import (
    MEMORY_KIND,
    apply_patch,
    memory_availability,
    memory_text_parts,
    normalize_content,
)
from .render import (
    write_entry_markdown,
    write_memory_markdown,
    write_record_markdown,
)
from .store import Store
from .validity import (candidate_issues, dependent_projects, issues_for, metric_event, metric_rows,
                       pin_references, project_view)
from .util import closeout_changed, decision_scope, milestone_replacements, project_responsibility, project_validity, resume_permissions, utcnow
from .validation import (
    ENTRY_KINDS,
    PERSONAL_KINDS,
    SEARCH_KINDS,
    candidate_fingerprint,
    normalize_candidate,
    normalize_closeout_draft,
    normalize_project_milestone,
    normalize_metric,
    normalize_reviewer,
)

CANDIDATE_STATUSES = frozenset({"pending", "approved", "rejected", "superseded"})


def _new_version_record(
    entry: dict[str, Any],
    *,
    version: int,
    now: str,
    reviewer: str,
    candidate_id: str | None,
) -> dict[str, Any]:
    snapshot = copy.deepcopy({key: value for key, value in entry.items() if key != "versions"})
    return {
        "version": version,
        "recorded_at": now,
        "reviewer": reviewer,
        "candidate_id": candidate_id,
        "review": copy.deepcopy(entry["review"]),
        "disclosure": copy.deepcopy(entry["disclosure"]),
        "snapshot": snapshot,
    }


def _build_entry(
    *,
    entry_id: str,
    kind: str,
    payload: dict[str, Any],
    reviewer: str,
    now: str,
    candidate_id: str,
    version: int,
    created_at: str,
    old_versions: list[dict[str, Any]],
    approve_external: bool,
    base_entry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    external = copy.deepcopy(payload.get("external")) if approve_external else None
    disclosure = {
        "external_use": ("resume_only" if (external or {}).get("scope") == "job_resume"
                         else "approved" if approve_external else "not_approved"),
        "reviewer": reviewer if approve_external else None,
        "reviewed_at": now if approve_external else None,
        "candidate_id": candidate_id if approve_external else None,
    }
    review = {
        "status": "approved",
        "reviewer": reviewer,
        "reviewed_at": now,
        "candidate_id": candidate_id,
    }
    if kind == MEMORY_KIND:
        if "content" in payload:
            content = normalize_content(payload["content"])
            source_ids = [source["source_id"] for source in payload["sources"]]
        else:
            if base_entry is None:
                raise ValidationError("memory 更新缺少基准条目")
            content = normalize_content(apply_patch(base_entry, payload["patch"]))
            source_ids = list(base_entry.get("source_ids") or [])
            for source in payload["sources"]:
                if source["source_id"] not in source_ids:
                    source_ids.append(source["source_id"])
        entry = {
            "id": entry_id,
            "kind": MEMORY_KIND,
            **content,
            "source_ids": source_ids,
            "review": review,
            "disclosure": disclosure,
            "external": None,
            "version": version,
            "created_at": created_at,
            "updated_at": now,
        }
        versions = copy.deepcopy(old_versions)
        versions.append(
            _new_version_record(
                entry,
                version=version,
                now=now,
                reviewer=reviewer,
                candidate_id=candidate_id,
            )
        )
        entry["versions"] = versions
        return entry
    if kind in PERSONAL_KINDS:
        entry = {
            "id": entry_id,
            "kind": kind,
            "title": payload["title"],
            "summary": payload.get("summary"),
            "attributes": copy.deepcopy(payload.get("attributes", [])),
            "details": list(payload.get("details", [])),
            "dates": copy.deepcopy(payload.get("dates")),
            "unknowns": list(payload.get("unknowns", [])),
            "source_ids": [source["source_id"] for source in payload["sources"]],
            "review": review,
            "disclosure": disclosure,
            "external": None,
            "version": version,
            "created_at": created_at,
            "updated_at": now,
        }
    else:
        entry = {
            "id": entry_id,
            "kind": kind,
            "title": payload["title"],
            "organization": payload["organization"],
            "dates": copy.deepcopy(payload["dates"]),
            "responsibilities": list(payload["responsibilities"]),
            "personal_contribution": list(payload["personal_contribution"]),
            "team_results": list(payload["team_results"]),
            "unknowns": list(payload["unknowns"]),
            "source_ids": [source["source_id"] for source in payload["sources"]],
            "review": review,
            "disclosure": disclosure,
            "external": external,
            "version": version,
            "created_at": created_at,
            "updated_at": now,
        }
    if kind == "project" and base_entry and base_entry.get("milestones"):
        entry["milestones"] = copy.deepcopy(base_entry["milestones"])
        for milestone in entry["milestones"]:
            if milestone["source_id"] not in entry["source_ids"]:
                entry["source_ids"].append(milestone["source_id"])
    if kind == "project" and base_entry and base_entry.get("project_closeout"):
        entry["project_closeout"] = copy.deepcopy(base_entry["project_closeout"])
        for source_id in entry["project_closeout"]["source_ids"]:
            if source_id not in entry["source_ids"]:
                entry["source_ids"].append(source_id)
    if disclosure["external_use"] == "resume_only":
        if not all(resume_permissions(entry).values()):
            raise ConflictError("简历授权引用了缺失或已被取代的节点，请先核对依据")
    versions = copy.deepcopy(old_versions)
    versions.append(
        _new_version_record(
            entry,
            version=version,
            now=now,
            reviewer=reviewer,
            candidate_id=candidate_id,
        )
    )
    entry["versions"] = versions
    return entry


def _fallback_versions(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """兼容旧数据：若历史缺失，至少保留当前快照。"""

    versions = entry.get("versions")
    if isinstance(versions, list) and versions:
        return copy.deepcopy(versions)
    snapshot = copy.deepcopy(entry)
    snapshot.pop("versions", None)
    return [
        {
            "version": entry.get("version", 1),
            "recorded_at": entry.get("updated_at") or entry.get("created_at") or "",
            "reviewer": entry.get("review", {}).get("reviewer", ""),
            "candidate_id": entry.get("review", {}).get("candidate_id", ""),
            "review": copy.deepcopy(entry.get("review", {})),
            "disclosure": copy.deepcopy(entry.get("disclosure", {})),
            "snapshot": snapshot,
        }
    ]


def _public_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(candidate)


def _candidate_summary(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        "candidate_id": candidate["candidate_id"],
        "entry_id": candidate["entry_id"],
        "kind": candidate["kind"],
        "operation": candidate["operation"],
        "title": candidate["payload"].get("title"),
        "status": candidate["status"],
        "submitted_at": candidate.get("submitted_at"),
        "decided_at": candidate.get("decided_at"),
    }


def _store_pending(state: dict, candidate: dict, now: str) -> dict:
    stored = {
        **copy.deepcopy(candidate), "submitted_at": now, "status": "pending",
        "decided_at": None, "decided_by": None, "approved_external": False,
        "applied_version": None, "decision_result": None,
        "fingerprint": candidate_fingerprint(candidate),
    }
    state["candidates"][candidate["candidate_id"]] = stored
    state["audit"].append({"event": "candidate_submitted", "at": now,
                           "candidate_id": candidate["candidate_id"], "entry_id": candidate["entry_id"],
                           "result": "pending"})
    return stored


def _project_snapshot(events: list[dict]) -> dict:
    snapshot = copy.deepcopy(events)
    owners = project_responsibility(snapshot)
    if not owners:
        return {"milestones": snapshot}
    replaced = milestone_replacements(snapshot)
    for event in snapshot:
        if event.get("decision") and event["key"] not in replaced:
            scope = decision_scope(event)
            event["decision"].update(scope=scope, owner=owners[scope])
    return {"milestones": snapshot, "responsibility": owners}


def _stage_closeout(state: dict, entry: dict, key: str, draft: dict, now: str) -> tuple[dict, bool]:
    """保留每次送审的原文；同一项目最多有一份待审收尾稿。调用方持有存储锁。"""
    issued = [c for c in state["candidates"].values()
              if c["entry_id"] == entry["id"] and c["operation"] == "closeout"]
    request_id = candidate_fingerprint({"project": entry["id"], "key": key, "draft": draft})
    matching = [c for c in issued if c["request_id"] == request_id]
    if matching:
        previous = max(matching, key=lambda c: c["base_version"])
        if previous["status"] != "pending" or previous["base_version"] == entry["version"]:
            return previous, False

    # 旧交接的延迟重试不能替换项目较新阶段的草稿。
    keys = [event["key"] for event in entry["milestones"]]
    if any(keys.index(c["closeout_key"]) > keys.index(key) for c in issued):
        raise ConflictError("项目已有更新的收尾节点，请基于最新交接修订草稿")
    refs = {sid: state["sources"][sid] for sid in entry["source_ids"]}
    for source in [*draft["sources"], *(c["source"] for c in draft["contributions"])]:
        sid = source["source_id"]
        if (sid in refs and refs[sid] != source) or (sid in state["sources"] and state["sources"][sid] != source):
            raise ConflictError(f"收尾草稿的来源 ID 与已有引用冲突: {sid}")
        refs[sid] = source
    superseded = milestone_replacements(entry["milestones"])
    summary = draft["summary"] or "\n".join(dict.fromkeys([
        *entry["team_results"], *(e["fact"] for e in entry["milestones"] if e["key"] not in superseded
                                 and not e.get("revoked") and e.get("metric", {}).get("kind") != "target")
    ]))
    payload = {
        "title": entry["title"], "summary": summary, "sources": list(refs.values()),
        **_project_snapshot(entry["milestones"]),
        "existing_contribution": list(entry["personal_contribution"]),
        "contributions": [{"fact": c["fact"], "source_id": c["source"]["source_id"]}
                          for c in draft["contributions"]],
    }
    identity = candidate_fingerprint({"request": request_id, "base_version": entry["version"]})
    candidate = {"candidate_id": "cand-close-" + identity[:20], "entry_id": entry["id"],
                 "kind": "project", "operation": "closeout", "base_version": entry["version"],
                 "submitted_by": "codex", "payload": payload, "request_id": request_id,
                 "closeout_key": key}
    if candidate["candidate_id"] in state["candidates"]:
        raise ConflictError("收尾候选编号已占用，请核对既有候选")
    for old in issued:
        if old["status"] == "pending":
            old.update(status="superseded", decided_at=now, decision_result="superseded",
                       replaced_by=candidate["candidate_id"])
            state["audit"].append({"event":"candidate_superseded", "at":now, "entry_id":entry["id"],
                                   "candidate_id":old["candidate_id"], "result":"superseded"})
    return _store_pending(state, candidate, now), True


class ArchiveService:
    def __init__(self, home: Path | str):
        self.store = Store(Path(home))
        self.home = self.store.home

    # -- 初始化 / 渲染 -------------------------------------------------

    def init(self) -> dict[str, Any]:
        created = self.store.initialize()
        return {
            "home": str(self.home.resolve()),
            "state_path": str(self.store.state_path.resolve()),
            "created": created,
        }

    def render_all(self) -> dict[str, Any]:
        with self.store.lock():
            state = self.store.load()
            for entry in state["entries"].values():
                if entry.get("kind") == MEMORY_KIND:
                    write_memory_markdown(self.store, entry, state["sources"])
                elif entry.get("kind") in PERSONAL_KINDS:
                    write_record_markdown(self.store, entry, state["sources"])
                else:
                    write_entry_markdown(self.store, project_view(state, entry), state["sources"])
            return {
                "rendered": len(state["entries"]),
                "entries_dir": str(self.store.entries_dir),
            }

    def _render_one_best_effort(self, entry: dict[str, Any], sources: dict[str, Any]) -> bool:
        try:
            if entry.get("kind") == MEMORY_KIND:
                write_memory_markdown(self.store, entry, sources)
            elif entry.get("kind") in PERSONAL_KINDS:
                write_record_markdown(self.store, entry, sources)
            else:
                write_entry_markdown(self.store, entry, sources)
            return True
        except OSError:
            # 权威数据已经提交；Markdown 是可再生成的阅读视图。
            return False

    def _refresh_views(self, state, entry):
        ids = [entry["id"]]
        if entry["kind"] == "project":
            ids += dependent_projects(state, entry["id"])
        rendered = True
        for pid in ids:
            current = project_view(state, state["entries"][pid])
            if not self._render_one_best_effort(current, state["sources"]):
                rendered = False
        return rendered

    def source_access(self, project, source_id, status):
        """使用显式的现场观察。原件临时不可读不改变任何审批、项目版本或权限。"""
        if status not in ("available", "unavailable"):
            raise ValidationError("原件访问状态非法")
        with self.store.lock():
            state = self.store.load()
            entry = state["entries"].get(project)
            if not entry or entry["kind"] != "project" or source_id not in entry["source_ids"]:
                raise NotFoundError("项目或该项目的来源不存在")
            access = entry.setdefault("source_access", {})
            duplicate = access.get(source_id) == status
            if not duplicate:
                access[source_id] = status
                state["audit"].append(dict(event="source_access", at=utcnow(), entry_id=project,
                                           source_id=source_id, result=status))
                self.store.commit(state)
                self._refresh_views(state, entry)
        return dict(entry_id=project, source_id=source_id, source_access=status,
                    version=entry["version"], duplicate=duplicate)

    def lookup_metric(self, project, kind, name, period, unit):
        if kind not in ("actual", "target"):
            raise ValidationError("只可查实测或目标")
        entry = self.query("resume", project)
        collection = "measurements" if kind == "actual" else "targets"
        matches = [row for row in entry.get(collection, [])
                   if (row["name"], row["period"], row["unit"]) == (name, period, unit)]
        if len(matches) != 1:
            raise NotFoundError("没有唯一有效且口径一致的已审记录，请核对指标、统计期及单位")
        row = matches[0]
        if row["source_access"] == "unavailable":
            row["notice"] = "原件暂不可查，仍可按原审核范围引用。"
        return dict(entry_id=project, **row)

    # -- 候选 ----------------------------------------------------------

    def record_project_milestone(self, raw: Any, *, codex: bool = False,
                                 workspace=None, token=None) -> dict[str, Any]:
        """原子追加项目事实。公开表述及其批准记录独立于内部里程碑。"""
        fields = dict(raw) if isinstance(raw, dict) else raw
        has_draft = isinstance(fields, dict) and "draft" in fields
        draft_input = fields.pop("draft") if has_draft else {}
        event = normalize_project_milestone(fields)
        closing = codex and (event["type"] in {"阶段收尾", "结项"} or (has_draft and "supersedes" in event))
        if has_draft and not closing:
            raise ValidationError("只有 Codex 项目收尾或带有替代依据的更正可随附经历草稿")
        draft = normalize_closeout_draft(draft_input) if closing else None
        entry_id = event.pop("entry_id")
        title = event.pop("title")
        source = event.pop("source")
        event["source_id"] = source["source_id"]
        with self.store.lock():
            project_access.require_access(self.store, entry_id, workspace, token)
            state = self.store.load()
            entries = state["entries"]
            entry = entries.get(entry_id)
            if entry and (entry["kind"] != "project" or entry["title"] != title):
                raise ConflictError("项目 ID 或名称与已有记录冲突，请核对项目身份")
            if not entry and any(e["kind"] == "project" and e["title"] == title for e in entries.values()):
                raise ConflictError("同名项目已有其他 ID，请检索并复用已有项目")
            previous_source = state["sources"].get(source["source_id"])
            if previous_source is not None and previous_source != source:
                raise ConflictError("来源 ID 已被其他引用使用")
            now = utcnow()
            if entry is None:
                for candidate in state["candidates"].values():
                    if candidate["kind"] == "project" and candidate["status"] == "pending":
                        if (candidate["entry_id"] == entry_id) != (candidate["payload"]["title"] == title):
                            raise ConflictError("待审核项目的 ID 或名称不一致，请核对项目身份")
                entry = {
                    "id": entry_id, "kind": "project", "title": title,
                    "organization": None, "dates": {"start": None, "end": None},
                    "responsibilities": [], "personal_contribution": [], "team_results": [],
                    "unknowns": ["organization", "dates.start", "dates.end", "responsibilities",
                                 "personal_contribution", "team_results"],
                    "source_ids": [], "external": None,
                    "disclosure": {"external_use": "not_approved", "reviewer": None,
                                   "reviewed_at": None, "candidate_id": None},
                    "created_at": now, "version": 0, "versions": [],
                }
                entries[entry_id] = entry
            for previous in entry.get("milestones", []):
                if previous["key"] == event["key"]:
                    if {k:v for k,v in previous.items() if k != "pinned_basis"} != event:
                        raise ConflictError("同一节点键已有不同事实或来源，请核对原记录")
                    result = {"entry_id": entry_id, "version": entry["version"], "duplicate": True}
                    if draft is not None:
                        candidate, changed = _stage_closeout(state, entry, event["key"], draft, now)
                        if changed:
                            self.store.commit(state)
                        result["closeout_candidate"] = {
                            **_candidate_summary(candidate),
                            **project_validity(candidate, project_view(state, entry))}
                    return result
            if event.get("supersedes"):
                old_key = event["supersedes"]
                existing_keys = {e["key"] for e in entry.get("milestones", [])}
                if old_key not in existing_keys:
                    raise ValidationError("被取代节点不存在于此项目")
                if any(e.get("supersedes") == old_key for e in entry["milestones"]):
                    raise ConflictError("原节点已被取代，请更正当前节点")
                target = next(e for e in entry["milestones"] if e["key"] == old_key)
                if target.get("metric") or target.get("revoked"):
                    raise ConflictError("指标更正或撤销必须通过 project metric 送审")
            pin_references(event, entries)
            versions = _fallback_versions(entry) if entry["version"] else []
            entry.setdefault("milestones", []).append(event)
            state["sources"][source["source_id"]] = source
            issues = issues_for(project_view(state, entry), {event["key"]})
            if issues:
                raise ConflictError("引用的上游节点已失效：" + "、".join(issues))
            if source["source_id"] not in entry["source_ids"]:
                entry["source_ids"].append(source["source_id"])
            entry["updated_at"] = now
            entry["version"] += 1
            entry["review"] = {"status": "recorded", "reviewer": None, "reviewed_at": None, "candidate_id": None}
            version = _new_version_record(entry, version=entry["version"], now=now,
                                          reviewer="project-agent", candidate_id=None)
            versions.append(version)
            entry["versions"] = versions
            state["audit"].append({"event": "project_milestone_recorded", "at": now,
                                   "entry_id": entry_id, "version": entry["version"], "result": "recorded"})
            result = {"entry_id": entry_id, "version": entry["version"], "duplicate": False}
            if draft is not None:
                candidate, _ = _stage_closeout(state, entry, event["key"], draft, now)
                result["closeout_candidate"] = {
                    **_candidate_summary(candidate),
                    **project_validity(candidate, project_view(state, entry))}
            self.store.commit(state)
            rendered = self._refresh_views(state, entry)
            return {**result, "markdown_written": rendered}

    def submit_candidate(self, raw: Any, *, metric=False) -> dict[str, Any]:
        candidate = normalize_metric(raw) if metric else normalize_candidate(raw)
        fingerprint = candidate_fingerprint(candidate)
        candidate_id = candidate["candidate_id"]
        entry_id = candidate["entry_id"]

        with self.store.lock():
            state = self.store.load()
            existing = state["candidates"].get(candidate_id)
            if existing is not None:
                if existing.get("fingerprint") != fingerprint:
                    raise ConflictError(
                        f"candidate_id 已被不同内容占用: {candidate_id}"
                    )
                return {
                    "candidate": _public_candidate(existing),
                    "duplicate": True,
                }

            entries = state["entries"]
            if candidate["operation"] == "create":
                if entry_id in entries:
                    raise ConflictError(
                        f"entry_id 已存在: {entry_id}；更新已有条目请用 operation=update"
                    )
            else:
                entry = entries.get(entry_id)
                if entry is None:
                    raise NotFoundError(f"要更新的条目不存在: {entry_id}")
                if entry.get("kind") != candidate["kind"]:
                    raise ConflictError(f"条目类型不匹配: {entry_id}")
                if entry.get("version") != candidate["base_version"]:
                    raise ConflictError(
                        f"base_version 已过期: 候选基于 {candidate['base_version']}，"
                        f"当前是 {entry.get('version')}；请基于最新版本重新提交"
                    )

            for source in candidate["payload"]["sources"]:
                existing_source = state["sources"].get(source["source_id"])
                if existing_source is not None and existing_source != source:
                    raise ConflictError(
                        f"source_id 已被不同引用占用: {source['source_id']}"
                    )

            if metric:
                metric_event(entries[entry_id], candidate["payload"])
                candidate["payload"]["title"] = entries[entry_id]["title"]
            stored = _store_pending(state, candidate, utcnow())
            if metric:
                stored["fingerprint"] = fingerprint
            self.store.commit(state)

        return {"candidate": _public_candidate(stored), "duplicate": False}

    def list_candidates(self, status: str = "pending") -> list[dict[str, Any]]:
        if status not in CANDIDATE_STATUSES and status != "all":
            raise ValidationError("status 必须是 pending/approved/rejected/all")
        state = self.store.load()
        candidates = [
            {**_candidate_summary(item), **project_validity(item, project_view(state, state["entries"].get(item["entry_id"], {})))}
            for item in state["candidates"].values()
            if status == "all" or item["status"] == status
        ]
        candidates.sort(key=lambda item: (item.get("submitted_at") or "", item["candidate_id"]))
        return candidates

    def get_candidate(self, candidate_id: str) -> dict[str, Any]:
        state = self.store.load()
        candidate = state["candidates"].get(candidate_id)
        if candidate is None:
            raise NotFoundError(f"候选不存在: {candidate_id}")
        return {**_public_candidate(candidate),
                **project_validity(candidate, project_view(state, state["entries"].get(candidate["entry_id"], {})))}

    # -- 人工审核 ------------------------------------------------------

    def approve_candidate(
        self,
        candidate_id: str,
        reviewer: str,
        *,
        approve_external: bool = False,
    ) -> dict[str, Any]:
        reviewer = normalize_reviewer(reviewer)
        with self.store.lock():
            state = self.store.load()
            candidate = state["candidates"].get(candidate_id)
            if candidate is None:
                raise NotFoundError(f"候选不存在: {candidate_id}")

            if candidate["status"] == "approved":
                if approve_external and not candidate.get("approved_external"):
                    raise ConflictError(
                        "候选已批准但未批准对外使用；如需补充对外表述，请提交基于当前版本的更新候选"
                    )
                current = project_view(state, state["entries"].get(candidate["entry_id"], {}))
                return {
                    **project_validity(candidate, current),
                    "candidate_id": candidate_id,
                    "entry_id": candidate["entry_id"],
                    "status": "already_approved",
                    "version": candidate.get("applied_version"),
                    "external_use": candidate.get("result_external_use") or (
                        "approved" if candidate.get("approved_external") else "not_approved"
                    ),
                    "duplicate": True,
                }
            if candidate["status"] == "rejected":
                raise ConflictError(
                    f"候选已被驳回，不能批准: {candidate_id}；请提交新的候选"
                )
            if candidate["status"] == "superseded":
                raise ConflictError(f"这份草稿已被替代，请查看 {candidate['replaced_by']}")

            # 依赖和本项目版本在同一写锁下复核，即使 Wiki 离线也不能放行旧稿。
            view = project_view(state, state["entries"].get(candidate["entry_id"], {}))
            problems = candidate_issues(candidate, view)
            if problems:
                raise ConflictError("跨项目依据已变，须更正依赖并重新送审：" + "、".join(problems))
            from .wiki import check_review_copy
            check_review_copy(self.store, candidate)
            payload = candidate["payload"]
            if candidate["kind"] in PERSONAL_KINDS and approve_external:
                raise ValidationError("个人资料记录不进入作品集，不能批准对外使用")
            if approve_external and not payload.get("external"):
                raise ValidationError("要求批准对外使用时，候选必须提供 external 表述")

            entry_id = candidate["entry_id"]
            entries = state["entries"]
            old_entry: dict[str, Any] | None
            if candidate["operation"] == "create":
                old_entry = entries.get(entry_id)
                milestone_only = (
                    old_entry is not None and candidate["kind"] == old_entry["kind"] == "project"
                    and old_entry["title"] == payload["title"] and old_entry.get("milestones")
                    and all(v["review"]["status"] == "recorded" for v in old_entry["versions"])
                )
                if old_entry is not None and not milestone_only:
                    raise ConflictError(
                        f"批准时目标 entry_id 已被占用: {entry_id}；候选保持待审核"
                    )
                version = old_entry["version"] + 1 if old_entry else 1
                created_at = old_entry["created_at"] if old_entry else utcnow()
                old_versions = _fallback_versions(old_entry) if old_entry else []
            else:
                old_entry = entries.get(entry_id)
                if old_entry is None:
                    raise ConflictError(f"批准时目标条目不存在: {entry_id}")
                if old_entry.get("kind") != candidate["kind"]:
                    raise ConflictError(f"目标条目类型不匹配: {entry_id}")
                if old_entry.get("version") != candidate["base_version"]:
                    raise ConflictError(
                        f"批准被拒绝：候选基于 v{candidate['base_version']}，"
                        f"当前条目已是 v{old_entry.get('version')}；最新审核结果不会被旧候选覆盖。"
                        "请基于当前版本重新提交更新候选。"
                    )
                version = old_entry["version"] + 1
                created_at = old_entry.get("created_at") or utcnow()
                old_versions = _fallback_versions(old_entry)

            for source in payload["sources"]:
                existing_source = state["sources"].get(source["source_id"])
                if existing_source is not None and existing_source != source:
                    raise ConflictError(
                        f"source_id 已被不同引用占用: {source['source_id']}"
                    )

            now = utcnow()
            if candidate["operation"] == "metric":
                event = metric_event(old_entry, payload)
                event["metric_approval"] = candidate_id
                new_entry = copy.deepcopy({k:v for k,v in old_entry.items() if k != "versions"})
                new_entry.setdefault("milestones", []).append(event)
                if event["source_id"] not in new_entry["source_ids"]:
                    new_entry["source_ids"].append(event["source_id"])
                new_entry.update(version=version, updated_at=now)
                old_versions.append(_new_version_record(new_entry, version=version, now=now,
                                                        reviewer=reviewer, candidate_id=candidate_id))
                new_entry["versions"] = old_versions
            elif candidate["operation"] == "closeout":
                # 只应用送审的经历摘要与新增个人贡献；原项目字段与公开授权独立保存。
                new_entry = copy.deepcopy({k: v for k, v in old_entry.items() if k != "versions"})
                refs = [source["source_id"] for source in payload["sources"]]
                new_entry["project_closeout"] = {
                    "summary": payload["summary"], "source_ids": refs, "candidate_id": candidate_id,
                    "reviewed_at": now, "reviewer": reviewer,
                    "contributions": copy.deepcopy(payload["contributions"]),
                }
                new_entry["source_ids"] = list(dict.fromkeys([*new_entry["source_ids"], *refs]))
                for claim in payload["contributions"]:
                    if claim["fact"] not in new_entry["personal_contribution"]:
                        new_entry["personal_contribution"].append(claim["fact"])
                if new_entry["personal_contribution"] and "personal_contribution" in new_entry["unknowns"]:
                    new_entry["unknowns"].remove("personal_contribution")
                new_entry.update(version=version, updated_at=now,
                                 review={"status":"approved", "reviewer":reviewer,
                                         "reviewed_at":now, "candidate_id":candidate_id})
                old_versions.append(_new_version_record(new_entry, version=version, now=now,
                                                        reviewer=reviewer, candidate_id=candidate_id))
                new_entry["versions"] = old_versions
            else:
                new_entry = _build_entry(
                    entry_id=entry_id, kind=candidate["kind"], payload=payload, reviewer=reviewer,
                    now=now, candidate_id=candidate_id, version=version, created_at=created_at,
                    old_versions=old_versions, approve_external=approve_external, base_entry=old_entry,
                )
            if old_entry and old_entry.get("source_access"):
                new_entry["source_access"] = copy.deepcopy(old_entry["source_access"])
            state["entries"][entry_id] = new_entry
            for source in payload["sources"]:
                state["sources"][source["source_id"]] = copy.deepcopy(source)

            result = "created" if old_entry is None else "updated"
            candidate["status"] = "approved"
            candidate["decided_at"] = now
            candidate["decided_by"] = reviewer
            candidate["approved_external"] = approve_external
            candidate["applied_version"] = version
            candidate["decision_result"] = result
            if candidate["operation"] == "closeout" or new_entry["disclosure"]["external_use"] == "resume_only":
                candidate["result_external_use"] = new_entry["disclosure"]["external_use"]
            state["audit"].append(
                {
                    "event": "candidate_approved",
                    "at": now,
                    "candidate_id": candidate_id,
                    "entry_id": entry_id,
                    "result": result,
                    "version": version,
                }
            )
            self.store.commit(state)
            # 在同一把锁内生成 Markdown：并发更新按提交顺序串行刷新，
            # 避免较旧的渲染在较新版本之后覆盖阅读视图。
            rendered = self._refresh_views(state, new_entry)

        return {
            "candidate_id": candidate_id,
            "entry_id": entry_id,
            "status": "approved",
            "result": result,
            "version": version,
            "external_use": new_entry["disclosure"]["external_use"],
            "duplicate": False,
            "markdown_written": rendered,
        }

    def reject_candidate(self, candidate_id: str, reviewer: str) -> dict[str, Any]:
        reviewer = normalize_reviewer(reviewer)
        with self.store.lock():
            state = self.store.load()
            candidate = state["candidates"].get(candidate_id)
            if candidate is None:
                raise NotFoundError(f"候选不存在: {candidate_id}")
            if candidate["status"] == "rejected":
                return {
                    "candidate_id": candidate_id,
                    "entry_id": candidate["entry_id"],
                    "status": "already_rejected",
                    "duplicate": True,
                }
            if candidate["status"] == "approved":
                raise ConflictError(f"候选已批准，不能再驳回: {candidate_id}")
            if candidate["status"] == "superseded":
                raise ConflictError(f"这份草稿已被替代，请查看 {candidate['replaced_by']}")

            now = utcnow()
            candidate["status"] = "rejected"
            candidate["decided_at"] = now
            candidate["decided_by"] = reviewer
            candidate["decision_result"] = "rejected"
            state["audit"].append(
                {
                    "event": "candidate_rejected",
                    "at": now,
                    "candidate_id": candidate_id,
                    "entry_id": candidate["entry_id"],
                    "result": "rejected",
                }
            )
            self.store.commit(state)
        return {
            "candidate_id": candidate_id,
            "entry_id": candidate["entry_id"],
            "status": "rejected",
            "duplicate": False,
        }

    # -- 查询 / 历史 / 审计 -------------------------------------------

    def query(self, view: str, entry_id: str) -> dict[str, Any]:
        if view == "work":
            raise ViewDeniedError(
                "work 视图不访问档案条目；档案查询请使用 resume 或 portfolio 视图"
            )
        if view not in ("resume", "portfolio"):
            raise ValidationError("view 必须是 work/resume/portfolio 之一")

        state = self.store.load()
        entry = state["entries"].get(entry_id)
        if entry is None:
            raise NotFoundError(f"条目不存在或尚未审核通过: {entry_id}")
        if entry.get("kind") in PERSONAL_KINDS:
            raise ViewDeniedError("个人资料记录请使用 personal 查询入口")
        if entry.get("kind") not in ENTRY_KINDS:
            raise ViewDeniedError(f"该类别不进入 {view} 视图: {entry_id}")

        review_status = entry.get("review", {}).get("status")
        recorded_project = entry["kind"] == "project" and review_status == "recorded"
        if review_status != "approved" and not recorded_project:
            raise ViewDeniedError(f"条目尚未审核通过: {entry_id}")

        entry = project_view(state, entry)
        if view == "resume":
            events = copy.deepcopy(entry.get("milestones", []))
            closeout = {}
            if entry.get("project_closeout"):
                if closeout_changed(entry):
                    closeout["historical_closeout"] = {
                        "candidate_id": entry["project_closeout"]["candidate_id"],
                        "effective": False, "invalid_reason": "basis_changed",
                    }
                else:
                    closeout["project_closeout"] = copy.deepcopy(entry["project_closeout"])
            replacements = milestone_replacements(events)
            for event in events:
                if event["key"] in replacements:
                    event.update(effective=False, invalid_reason="superseded", superseded_by=replacements[event["key"]])
            return {
                "view": "resume",
                "id": entry["id"],
                "kind": entry["kind"],
                "title": entry["title"],
                "organization": entry.get("organization"),
                "dates": copy.deepcopy(entry.get("dates", {})),
                "responsibilities": list(entry.get("responsibilities", [])),
                "personal_contribution": list(
                    entry.get("personal_contribution", [])
                ),
                "team_results": list(entry.get("team_results", [])),
                **(_project_snapshot(events) if events else {}),
                **({"measurements":metric_rows(events, "actual"), "targets":metric_rows(events, "target")}
                   if any(e.get("metric") for e in events) else {}),
                **({"source_access":dict(entry["source_access"])} if entry.get("source_access") else {}),
                **closeout,
                "unknowns": list(entry.get("unknowns", [])),
                "sources": self._source_refs(entry, state["sources"]),
                "review_status": review_status,
            }

        disclosure = entry.get("disclosure", {})
        if disclosure.get("external_use") == "resume_only":
            external = entry.get("external") or {}
            allowed = resume_permissions(entry)
            items = [{key:item[key] for key in ("key", "title", "facts")}
                     for item in external.get("items", []) if allowed.get(item["key"])]
            if external.get("scope") != "job_resume" or not items:
                raise ViewDeniedError("没有仍然有效的求职简历授权，portfolio 不返回")
            return {"view":"portfolio", "id":entry["id"], "kind":entry["kind"],
                    "external_use":"resume_only", "scope":"job_resume", "items":items,
                    "highlights":[item["facts"] for item in items], "summary":None}
        if issues_for(entry):
            raise ViewDeniedError("跨项目依据已变，请复核后再使用 portfolio")
        if disclosure.get("external_use") != "approved":
            raise ViewDeniedError(
                f"条目未获人工批准对外使用，portfolio 不返回: {entry_id}"
            )
        external = entry.get("external")
        if not external:
            raise ViewDeniedError(
                f"条目没有已批准的对外表述，portfolio 不返回: {entry_id}"
            )
        return {
            "view": "portfolio",
            "id": entry["id"],
            "kind": entry["kind"],
            "summary": external.get("summary"),
            "highlights": list(external.get("highlights", [])),
            "external_use": "approved",
        }

    def _personal_matches(self, entry: dict[str, Any], keyword: str) -> bool:
        needle = keyword.casefold()
        if entry.get("kind") == MEMORY_KIND:
            return any(needle in part.casefold() for part in memory_text_parts(entry))
        parts: list[str] = [entry.get("kind", ""), entry.get("title", "")]
        if entry.get("summary"):
            parts.append(entry["summary"])
        for item in entry.get("attributes", []):
            parts.extend([item.get("name", ""), item.get("value", "")])
        parts.extend(entry.get("details", []))
        parts.extend(entry.get("unknowns", []))
        return any(needle in part.casefold() for part in parts)

    def list_personal(
        self, category: str | None = None, keyword: str | None = None
    ) -> list[dict[str, Any]]:
        if category is not None and category not in PERSONAL_KINDS:
            raise ValidationError(
                "category 必须是 basic/education/skill/interest/other/memory 之一"
            )
        if keyword is not None:
            keyword = keyword.strip()
            if not keyword:
                raise ValidationError("keyword 不能为空")
        state = self.store.load()
        rows: list[dict[str, Any]] = []
        for entry in state["entries"].values():
            if entry.get("kind") not in PERSONAL_KINDS:
                continue
            if category is not None and entry["kind"] != category:
                continue
            if keyword is not None and not self._personal_matches(entry, keyword):
                continue
            rows.append(
                {
                    "id": entry["id"],
                    "kind": entry["kind"],
                    "title": entry.get("title"),
                    "summary": (
                        None
                        if entry.get("kind") == MEMORY_KIND
                        else entry.get("summary")
                    ),
                    "summary_note": (
                        "仅用于定位；当前值请 personal show"
                        if entry.get("kind") == MEMORY_KIND
                        else None
                    ),
                    "version": entry.get("version"),
                    "review_status": entry.get("review", {}).get("status"),
                    "updated_at": entry.get("updated_at"),
                }
            )
        rows.sort(key=lambda item: (item["kind"], item["title"] or "", item["id"]))
        return rows

    def _search_matches(self, entry: dict[str, Any], keyword: str) -> bool:
        needle = keyword.casefold()
        if entry.get("kind") == MEMORY_KIND:
            return any(needle in part.casefold() for part in memory_text_parts(entry))
        parts: list[str] = [entry.get("kind", ""), entry.get("title", "")]
        if entry.get("kind") == "project":
            if needle == entry.get("id", "").casefold():
                return True
            parts.append("项目")
            if entry.get("project_closeout"):
                parts.append(entry["project_closeout"]["summary"])
            for event in entry.get("milestones", []):
                parts.extend([event["key"], event["type"], event["fact"], event.get("date") or ""])
                parts.extend(event.get("decision", {}).values())
        for field in ("summary", "organization"):
            value = entry.get(field)
            if value:
                parts.append(value)
        for item in entry.get("attributes", []):
            parts.extend([item.get("name", ""), item.get("value", "")])
        for field in (
            "details",
            "unknowns",
            "responsibilities",
            "personal_contribution",
            "team_results",
        ):
            parts.extend(entry.get(field) or [])
        for value in (entry.get("dates") or {}).values():
            if value:
                parts.append(value)
        return any(needle in part.casefold() for part in parts)

    def search_records(
        self, category: str | None = None, keyword: str | None = None
    ) -> list[dict[str, Any]]:
        """跨经历/项目和五类个人资料发现稳定 ID。

        只返回定位用的元信息，不返回正文；必须限定类别或关键词，避免变成全量
        导出。发现的 ``view`` 提示下一步该用哪个精准查询入口。
        """
        if category is not None and category not in SEARCH_KINDS:
            raise ValidationError(
                "category 必须是 experience/project 或 "
                "basic/education/skill/interest/other/memory 之一"
            )
        if keyword is not None:
            keyword = keyword.strip()
            if not keyword:
                raise ValidationError("keyword 不能为空")
        if category is None and keyword is None:
            raise ValidationError("至少提供 category 或 keyword，避免全量列出档案")
        state = self.store.load()
        bindings = project_access.load(self.store) if category in (None, "project") else {}
        matched = project_access.match_names(bindings, keyword)
        rows: list[dict[str, Any]] = []
        for entry in state["entries"].values():
            kind = entry.get("kind")
            if kind not in SEARCH_KINDS:
                continue
            if category is not None and kind != category:
                continue
            if keyword is not None and entry["id"] not in matched and not self._search_matches(entry, keyword):
                continue
            is_entry = kind in ENTRY_KINDS
            available = decision = None
            if kind == MEMORY_KIND:
                available, decision = memory_availability(entry)
            rows.append(
                {
                    "id": entry["id"],
                    "kind": entry["kind"],
                    "view": "resume" if is_entry else "personal",
                    **({"internal_milestones": "active" if bindings[entry["id"]]["active"] else "revoked",
                        "binding_match": entry["id"] in matched}
                       if entry["id"] in bindings else {}),
                    "title": entry.get("title"),
                    # memory 的 summary 可能保留旧事实，只用于检索，不作为当前值呈现。
                    "summary": None if kind == MEMORY_KIND else (entry.get("summary") or entry.get("organization")),
                    "summary_note": (
                        "仅用于定位；当前值请 personal show"
                        if kind == MEMORY_KIND
                        else None
                    ),
                    "available": available,
                    "decision": decision,
                    "version": entry.get("version"),
                    "review_status": entry.get("review", {}).get("status"),
                    "external_use": (
                        entry.get("disclosure", {}).get("external_use")
                        if is_entry
                        else None
                    ),
                    "updated_at": entry.get("updated_at"),
                }
            )
        rows.sort(key=lambda item: (item["kind"], item["title"] or "", item["id"]))
        return rows

    def personal_categories(self) -> dict[str, int]:
        state = self.store.load()
        counts = {kind: 0 for kind in sorted(PERSONAL_KINDS)}
        for entry in state["entries"].values():
            kind = entry.get("kind")
            if kind in PERSONAL_KINDS:
                counts[kind] += 1
        if counts.get(MEMORY_KIND) == 0:
            counts.pop(MEMORY_KIND, None)
        return counts

    def get_personal(self, record_id: str) -> dict[str, Any]:
        state = self.store.load()
        entry = state["entries"].get(record_id)
        if entry is None or entry.get("kind") not in PERSONAL_KINDS:
            raise NotFoundError(f"个人资料记录不存在: {record_id}")
        if entry.get("kind") == MEMORY_KIND:
            available, decision = memory_availability(entry)
            return {
                "view": "personal",
                "id": entry["id"],
                "kind": MEMORY_KIND,
                "title": entry.get("title"),
                # 详情不展开可能过时的检索摘要；当前值只看 status/attributes。
                "summary": None,
                "summary_note": "检索摘要不在此展开；可能保留旧值，不是当前事实",
                "field_notes": {
                    "current": "status 与 attributes 是当前结构化字段",
                    "body": "body 是原始正文，可能保留旧值，不等同于当前字段",
                    "summary": "summary 仅用于定位，可能保留旧值",
                    "history": "versions 是旧版本，仅用于追溯",
                },
                "available": available,
                "decision": decision,
                "availability_note": (
                    "整批可用性按当前 status/决策判断；局部完好单位不等于整批可用"
                ),
                "collection": entry.get("collection"),
                "topic": entry.get("topic"),
                "status": entry.get("status"),
                "aliases": list(entry.get("aliases") or []),
                "body": copy.deepcopy(entry.get("body") or {"blocks": []}),
                "attributes": copy.deepcopy(entry.get("attributes") or {}),
                "member_keys": copy.deepcopy(entry.get("member_keys") or {}),
                "unknowns": list(entry.get("unknowns", [])),
                "sources": self._source_refs(entry, state["sources"]),
                "review_status": entry.get("review", {}).get("status"),
                "version": entry.get("version"),
                "updated_at": entry.get("updated_at"),
            }
        return {
            "view": "personal",
            "id": entry["id"],
            "kind": entry["kind"],
            "title": entry.get("title"),
            "summary": entry.get("summary"),
            "attributes": copy.deepcopy(entry.get("attributes", [])),
            "details": list(entry.get("details", [])),
            "dates": copy.deepcopy(entry.get("dates")),
            "unknowns": list(entry.get("unknowns", [])),
            "sources": self._source_refs(entry, state["sources"]),
            "review_status": entry.get("review", {}).get("status"),
            "version": entry.get("version"),
            "updated_at": entry.get("updated_at"),
        }

    def personal_history(self, record_id: str) -> dict[str, Any]:
        return self.history("personal", record_id)

    def _source_refs(
        self, entry: dict[str, Any], sources: dict[str, dict[str, str]]
    ) -> list[dict[str, str]]:
        refs: list[dict[str, str]] = []
        for source_id in entry.get("source_ids", []):
            source = sources.get(source_id)
            if source is None:
                raise CorruptStoreError(
                    f"条目 {entry.get('id')} 引用了不存在的来源: {source_id}"
                )
            refs.append(copy.deepcopy(source))
        return refs

    def history(self, view: str, entry_id: str) -> dict[str, Any]:
        if view == "work":
            raise ViewDeniedError("work 视图不访问档案历史")
        if view == "portfolio":
            raise ViewDeniedError("版本历史包含内部事实，只允许在 resume/personal 视图查看")
        if view not in ("resume", "personal"):
            raise ValidationError("view 必须是 resume 或 personal")
        state = self.store.load()
        entry = state["entries"].get(entry_id)
        if entry is None:
            raise NotFoundError(f"记录不存在: {entry_id}")
        if view == "personal" and entry.get("kind") not in PERSONAL_KINDS:
            raise ViewDeniedError("该 ID 不是个人资料记录")
        if view == "resume" and entry.get("kind") not in ENTRY_KINDS:
            raise ViewDeniedError("个人资料记录请使用 personal history")
        return {
            "view": view,
            "id": entry["id"],
            "kind": entry.get("kind"),
            "version": entry.get("version"),
            "versions": copy.deepcopy(entry.get("versions", [])),
        }

    def audit(self) -> list[dict[str, Any]]:
        state = self.store.load()
        return copy.deepcopy(state["audit"])
