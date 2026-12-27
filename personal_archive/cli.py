"""CLI 入口。

``--view`` 完全是调用方自报的任务选择，不是身份或授权。真正的隔离需要
操作系统账号/ACL 或独立服务；本阶段只提供诚实可见的字段过滤。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .errors import ArchiveError, ValidationError
from .render import (
    render_audit_markdown,
    render_candidate_list_markdown,
    render_candidate_markdown,
    render_history_markdown,
    render_personal_categories_markdown,
    render_personal_list_markdown,
    render_personal_markdown,
    render_query_markdown,
    render_search_markdown,
)
from .service import ArchiveService
from . import wiki

PROG = "personal_archive"


def _configure_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, OSError):
            pass


def _add_format(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--format",
        choices=("md", "json"),
        default=argparse.SUPPRESS,
        help="输出格式（也可放在子命令前）",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="本地个人档案库，支持项目节点、指标审核和按用途查询。",
        epilog=(
            "注意：--view 只是调用方自报的任务选择，不是身份或授权；"
            "同一 Windows 身份仍可直接读写工作区数据目录。"
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
        help="显示版本号后退出",
    )
    parser.add_argument(
        "--home",
        default=None,
        help="数据目录；默认 data/，也可用 PERSONAL_ARCHIVE_HOME",
    )
    parser.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        help="输出格式，默认 md",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="初始化数据目录")

    render = sub.add_parser("render", help="从权威 JSON 重新生成全部 Markdown 阅读文件")

    candidate = sub.add_parser("candidate", help="候选操作")
    candidate_sub = candidate.add_subparsers(dest="candidate_command", required=True)
    submit = candidate_sub.add_parser("submit", help="提交有来源的候选")
    submit.add_argument("--file", required=True, help="候选 JSON 文件；- 表示 stdin")
    _add_format(submit)

    project = sub.add_parser("project", help="内部项目记录")
    project_sub = project.add_subparsers(dest="project_command", required=True)
    for name, help_text in (("bind", "登记内部项目授权、别名与限定文档"), ("checked", "确认已核对的文档检查点")):
        project_sub.add_parser(name, help=help_text).add_argument("--file", required=True)
    project_sub.add_parser("revoke", help="撤销持续记录授权").add_argument("--id", required=True)
    project_sub.add_parser("watch", help="只读检查指定交接文档的变化").add_argument("--id")
    metric = project_sub.add_parser("metric", help="单独送审实测、目标、更正或撤销")
    metric.add_argument("--file", required=True)
    lookup = project_sub.add_parser("metric-show", help="按统计期和单位精确查询已审指标，默认只查实测")
    lookup.add_argument("--id", dest="entry_id", required=True)
    lookup.add_argument("--kind", choices=("actual", "target"), default="actual")
    for opt in ("--name", "--period", "--unit"):
        lookup.add_argument(opt, required=True)
    access = project_sub.add_parser("source-access", help="报告原件可访问性，不更改事实版本")
    access.add_argument("--id", required=True, dest="entry_id")
    access.add_argument("--source-id", required=True)
    access.add_argument("--status", choices=("available", "unavailable"), required=True)
    milestone = project_sub.add_parser("milestone", help="按项目和节点键记录已证实的重大进展")
    milestone.add_argument("--file", required=True, help="项目节点 JSON 文件；- 表示 stdin")
    milestone.add_argument("--workspace", help="已获内部记录授权的项目绝对目录")
    milestone.add_argument("--token", help="定期核对时使用 watch 返回的证据令牌")
    milestone.add_argument("--codex", action="store_true", help="Codex 的阶段收尾或结项同时提交项目经历候选")

    review = sub.add_parser("review", help="人工审核操作")
    review_sub = review.add_subparsers(dest="review_command", required=True)
    review_list = review_sub.add_parser("list", help="列出候选")
    review_list.add_argument(
        "--status",
        choices=("pending", "approved", "rejected", "superseded", "all"),
        default="pending",
    )
    _add_format(review_list)
    review_show = review_sub.add_parser("show", help="查看候选全文")
    review_show.add_argument("candidate_id")
    _add_format(review_show)
    review_approve = review_sub.add_parser("approve", help="批准候选")
    review_approve.add_argument("candidate_id")
    review_approve.add_argument("--reviewer", required=True, help="审核人名称（工作流记录，不是身份认证）")
    review_approve.add_argument(
        "--external",
        action="store_true",
        help="同时明确批准对外使用候选的 external 表述",
    )
    _add_format(review_approve)
    review_reject = review_sub.add_parser("reject", help="驳回候选")
    review_reject.add_argument("candidate_id")
    review_reject.add_argument("--reviewer", required=True)
    _add_format(review_reject)

    query = sub.add_parser("query", help="按任务视图和稳定 ID 查询")
    query.add_argument(
        "--view",
        required=True,
        choices=("work", "resume", "portfolio"),
        help="调用方自报的任务视图；只是字段过滤约定，不是身份或授权",
    )
    query.add_argument("--id", required=True, dest="entry_id")
    _add_format(query)

    personal = sub.add_parser(
        "personal", help="个人资料查询（基本资料/教育/技能/兴趣/其他；任务选择）"
    )
    personal_sub = personal.add_subparsers(dest="personal_command", required=True)
    personal_list = personal_sub.add_parser("list", help="按类别/关键词列出个人资料")
    personal_list.add_argument(
        "--category",
        choices=("basic", "education", "skill", "interest", "other", "memory"),
        default=None,
    )
    personal_list.add_argument("--keyword", default=None, help="在标题/摘要/字段/说明中搜索")
    _add_format(personal_list)
    personal_show = personal_sub.add_parser("show", help="按 ID 查看个人资料")
    personal_show.add_argument("--id", required=True, dest="record_id")
    _add_format(personal_show)
    personal_search = personal_sub.add_parser(
        "search", help="按类别/关键词跨经历、项目和个人资料发现稳定 ID"
    )
    personal_search.add_argument(
        "--category",
        choices=(
            "experience",
            "project",
            "basic",
            "education",
            "skill",
            "interest",
            "other",
            "memory",
        ),
        default=None,
    )
    personal_search.add_argument(
        "--keyword", default=None, help="在标题/组织/摘要/字段/职责/成果等文本中搜索"
    )
    _add_format(personal_search)
    personal_categories = personal_sub.add_parser("categories", help="按类别统计个人资料")
    _add_format(personal_categories)
    personal_history = personal_sub.add_parser("history", help="查看个人资料版本历史")
    personal_history.add_argument("--id", required=True, dest="record_id")
    _add_format(personal_history)

    history = sub.add_parser("history", help="查看条目的本地版本历史")
    history.add_argument("--id", required=True, dest="entry_id")
    history.add_argument(
        "--view",
        choices=("work", "resume", "portfolio", "personal"),
        default="resume",
    )
    _add_format(history)

    audit = sub.add_parser("audit", help="审计记录（仅元信息）")
    audit_sub = audit.add_subparsers(dest="audit_command", required=True)
    audit_list = audit_sub.add_parser("list")
    _add_format(audit_list)

    knowledge = sub.add_parser("wiki", help="OpenKnowledge 项目文档、互链及历史")
    wiki_sub = knowledge.add_subparsers(dest="wiki_command", required=True)
    setup = wiki_sub.add_parser("init", help="绑定独立本地知识库，不改全局助手配置")
    setup.add_argument("--vault", required=True)
    sync = wiki_sub.add_parser("sync", help="同步一个项目，或补传所有未完成的项目")
    target = sync.add_mutually_exclusive_group(required=True)
    target.add_argument("--id", dest="entry_id")
    target.add_argument("--pending", action="store_true")
    wiki_sub.add_parser("pending", help="查看尚未同步的项目编号")
    open_wiki = wiki_sub.add_parser("open", help="启动本机 Wiki；指定旧项目时先按编号接入")
    open_wiki.add_argument("--id", dest="entry_id")
    tool = wiki_sub.add_parser("tool", help="使用本机 Wiki 原生文档操作")
    tool.add_argument("name", choices=("exec", "search", "links", "history", "write", "edit", "checkpoint", "preview_url"))
    tool.add_argument("--file", required=True, help="原生工具参数 JSON；- 表示 stdin")
    return parser


def _resolve_home(explicit: str | None, default: str) -> Path:
    raw = explicit or os.environ.get("PERSONAL_ARCHIVE_HOME") or default
    return Path(raw).expanduser()


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def _read_json(path: str) -> Any:
    if path == "-":
        text = sys.stdin.read()
        label = "<stdin>"
    else:
        label = path
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise ValidationError(f"无法读取候选文件 {label}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"候选文件不是合法 JSON {label}: {exc.msg}") from exc


def _result_markdown(result: dict[str, Any]) -> str:
    lines = [
        f"- 候选：`{result.get('candidate_id')}`",
        f"- 目标条目：`{result.get('entry_id')}`",
        f"- 状态：{result.get('status')}",
    ]
    if result.get("version") is not None:
        lines.append(f"- 版本：{result['version']}")
    if result.get("effective") is False and result.get("invalid_reason") not in ("pending_review", None):
        lines.append(f"- 当前不可沿用（{result['invalid_reason']}）。请核对项目现状。")
    if result.get("external_use"):
        lines.append(f"- 对外使用：{result['external_use']}")
    if result.get("duplicate"):
        lines.append("- 这是幂等重试，没有产生新的候选或历史事件。")
    if result.get("markdown_written") is False:
        lines.append("- 警告：Markdown 阅读文件生成失败，可运行 `render` 重建。")
    if result.get("wiki"):
        wiki_result = result["wiki"]
        lines.append(f"- OpenKnowledge：{wiki_result['status']}　{wiki_result.get('detail') or wiki_result.get('url', '')}")
    return "\n".join(lines) + "\n"


def _dispatch(args: argparse.Namespace) -> int:
    home = _resolve_home(args.home, "data")
    service = ArchiveService(home)
    fmt = args.format

    if args.command == "wiki":
        if args.wiki_command == "init":
            result = wiki.configure(service.store, args.vault)
        elif args.wiki_command == "sync":
            if args.pending:
                result = {}
                for project in wiki.pending(service.store):
                    result[project] = wiki.after_write(service.store, {"entry_id": project})["wiki"]
                _print_json(result)
                return int(any(item["status"] != "synced" for item in result.values()))
            result = {args.entry_id: wiki.sync(service.store, args.entry_id)}
        elif args.wiki_command == "pending":
            result = wiki.pending(service.store)
        elif args.wiki_command == "open":
            if args.entry_id:
                synced = wiki.sync(service.store, args.entry_id)
                result = wiki.native_tool(service.store, "preview_url",
                                          {"document": f"projects/{args.entry_id}/project"})
                if synced.get("suggestions"):
                    result["suggestions"] = synced["suggestions"]
            else:
                result = wiki.native_tool(service.store)
        else:
            params = _read_json(args.file)
            if not isinstance(params, dict):
                raise ValidationError("Wiki 工具参数须为 JSON 对象")
            result = wiki.native_tool(service.store, args.name, params)
        _print_json(result)
        return 0

    if args.command == "init":
        result = service.init()
        if fmt == "json":
            _print_json(result)
        elif result["created"]:
            print(f"已初始化: {result['state_path']}")
        else:
            print(f"已存在，未覆盖: {result['state_path']}")
        return 0

    if args.command == "render":
        result = service.render_all()
        _print_json(result)
        return 0

    if args.command == "project" and args.project_command in {"bind", "revoke", "watch", "checked"}:
        from . import project_access
        fn = getattr(project_access, args.project_command)
        argument = _read_json(args.file) if args.project_command in {"bind", "checked"} else args.id
        _print_json(fn(service.store, argument))
        return 0

    if args.command == "project" and args.project_command == "milestone":
        result = service.record_project_milestone(_read_json(args.file), codex=args.codex,
                                                  workspace=args.workspace, token=args.token)
        _print_json(wiki.after_write(service.store, result))
        return 0

    if args.command == "project" and args.project_command == "metric-show":
        _print_json(service.lookup_metric(args.entry_id, args.kind, args.name, args.period, args.unit))
        return 0

    if args.command == "project" and args.project_command == "source-access":
        result = service.source_access(args.entry_id, args.source_id, args.status)
        _print_json(wiki.after_write(service.store, result))
        return 0

    if ((args.command == "candidate" and args.candidate_command == "submit")
            or (args.command == "project" and args.project_command == "metric")):
        raw = _read_json(args.file)
        result = service.submit_candidate(raw, metric=args.command == "project")
        candidate = result["candidate"]
        summary = {
            "candidate_id": candidate["candidate_id"],
            "entry_id": candidate["entry_id"],
            "status": candidate["status"],
            "duplicate": result["duplicate"],
        }
        if candidate["kind"] == "project":
            status = service.get_candidate(candidate["candidate_id"])
            summary.update({k:status[k] for k in ("effective","invalid_reason","current_version","dependency_issues")
                            if k in status})
        wiki.after_write(service.store, summary)
        if fmt == "json":
            _print_json(summary)
        else:
            print(_result_markdown(summary).strip())
        return 0

    if args.command == "review" and args.review_command == "list":
        rows = service.list_candidates(args.status)
        if fmt == "json":
            _print_json(rows)
        else:
            print(render_candidate_list_markdown(rows), end="")
        return 0

    if args.command == "review" and args.review_command == "show":
        candidate = service.get_candidate(args.candidate_id)
        if fmt == "json":
            _print_json(candidate)
        else:
            print(render_candidate_markdown(candidate), end="")
        return 0

    if args.command == "review" and args.review_command == "approve":
        result = service.approve_candidate(
            args.candidate_id, args.reviewer, approve_external=args.external
        )
        wiki.after_write(service.store, result)
        if fmt == "json":
            _print_json(result)
        else:
            print(_result_markdown(result), end="")
        return 0

    if args.command == "review" and args.review_command == "reject":
        result = service.reject_candidate(args.candidate_id, args.reviewer)
        wiki.after_write(service.store, result)
        if fmt == "json":
            _print_json(result)
        else:
            print(_result_markdown(result), end="")
        return 0

    if args.command == "personal":
        if args.personal_command == "list":
            rows = service.list_personal(args.category, args.keyword)
            if fmt == "json":
                _print_json(rows)
            else:
                print(render_personal_list_markdown(rows), end="")
            return 0
        if args.personal_command == "show":
            record = service.get_personal(args.record_id)
            if fmt == "json":
                _print_json(record)
            else:
                sources = {item["source_id"]: item for item in record["sources"]}
                print(render_personal_markdown(record, sources), end="")
            return 0
        if args.personal_command == "search":
            rows = service.search_records(args.category, args.keyword)
            if fmt == "json":
                _print_json(rows)
            else:
                print(render_search_markdown(rows), end="")
            return 0
        if args.personal_command == "categories":
            counts = service.personal_categories()
            if fmt == "json":
                _print_json(counts)
            else:
                print(render_personal_categories_markdown(counts), end="")
            return 0
        if args.personal_command == "history":
            result = service.personal_history(args.record_id)
            if fmt == "json":
                _print_json(result)
            else:
                print(render_history_markdown(result), end="")
            return 0

    if args.command == "query":
        result = service.query(args.view, args.entry_id)
        if fmt == "json":
            _print_json(result)
        else:
            print(render_query_markdown(result), end="")
        return 0

    if args.command == "history":
        result = service.history(args.view, args.entry_id)
        if fmt == "json":
            _print_json(result)
        else:
            print(render_history_markdown(result), end="")
        return 0

    if args.command == "audit" and args.audit_command == "list":
        records = service.audit()
        if fmt == "json":
            _print_json(records)
        else:
            print(render_audit_markdown(records), end="")
        return 0

    raise ValidationError(f"未实现的命令: {args.command}")


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return _dispatch(args)
    except ArchiveError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("已中断", file=sys.stderr)
        return 130
    except OSError as exc:
        print(f"错误: 文件操作失败: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
