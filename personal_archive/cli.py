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

from .demo import run_demo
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
        description="个人档案库一期原型：候选提交、人工审核、按视图查询。",
        epilog=(
            "注意：--view 只是调用方自报的任务选择，不是身份或授权；"
            "同一 Windows 身份仍可直接读写工作区数据目录。"
        ),
    )
    parser.add_argument(
        "--home",
        default=None,
        help="数据目录；默认 data/（demo 默认 demo_data/），也可用 PERSONAL_ARCHIVE_HOME",
    )
    parser.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        help="输出格式，默认 md",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="初始化数据目录")

    demo = sub.add_parser("demo", help="运行可重复的模拟演示")
    demo.add_argument(
        "--reset",
        action="store_true",
        help="删除带 .demo-store 标记的演示目录后重建",
    )

    render = sub.add_parser("render", help="从权威 JSON 重新生成全部 Markdown 阅读文件")

    candidate = sub.add_parser("candidate", help="候选操作")
    candidate_sub = candidate.add_subparsers(dest="candidate_command", required=True)
    submit = candidate_sub.add_parser("submit", help="提交有来源的候选")
    submit.add_argument("--file", required=True, help="候选 JSON 文件；- 表示 stdin")
    _add_format(submit)

    review = sub.add_parser("review", help="人工审核操作")
    review_sub = review.add_subparsers(dest="review_command", required=True)
    review_list = review_sub.add_parser("list", help="列出候选")
    review_list.add_argument(
        "--status",
        choices=("pending", "approved", "rejected", "all"),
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
            text = Path(path).read_text(encoding="utf-8")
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
    if result.get("external_use"):
        lines.append(f"- 对外使用：{result['external_use']}")
    if result.get("duplicate"):
        lines.append("- 这是幂等重试，没有产生新的候选或历史事件。")
    if result.get("markdown_written") is False:
        lines.append("- 警告：Markdown 阅读文件生成失败，可运行 `render` 重建。")
    return "\n".join(lines) + "\n"


def _dispatch(args: argparse.Namespace) -> int:
    default_home = "demo_data" if args.command == "demo" else "data"
    home = _resolve_home(args.home, default_home)
    service = ArchiveService(home)
    fmt = args.format

    if args.command == "init":
        result = service.init()
        if fmt == "json":
            _print_json(result)
        elif result["created"]:
            print(f"已初始化: {result['state_path']}")
        else:
            print(f"已存在，未覆盖: {result['state_path']}")
        return 0

    if args.command == "demo":
        result = run_demo(home, reset=args.reset)
        if fmt == "json":
            _print_json(result)
            return 0
        print("# 个人档案库模拟演示")
        print("")
        print("> 全部为自造模拟资料；没有访问真实简历、聊天或凭据。")
        print(f"> 演示目录：`{result['home']}`")
        print("")
        for index, step in enumerate(result["steps"], start=1):
            duplicate = "（幂等重试）" if step.get("duplicate") else ""
            if step["action"] == "submit":
                print(
                    f"{index}. 提交 {step['candidate_id']} -> 状态 "
                    f"{step['status']}{duplicate}"
                )
            else:
                print(
                    f"{index}. 人工批准 {step['candidate_id']} -> 版本 "
                    f"{step['version']}，{step['status']}{duplicate}"
                )
        print("")
        print("## 新会话查询：经历（resume）")
        print(render_query_markdown(result["queries"]["experience_resume"]))
        print("## 新会话查询：项目（portfolio）")
        print(render_query_markdown(result["queries"]["project_portfolio"]))
        print("候选文件：")
        for path in result["candidate_files"]:
            print(f"- `{path}`")
        return 0

    if args.command == "render":
        result = service.render_all()
        _print_json(result)
        return 0

    if args.command == "candidate" and args.candidate_command == "submit":
        raw = _read_json(args.file)
        result = service.submit_candidate(raw)
        candidate = result["candidate"]
        summary = {
            "candidate_id": candidate["candidate_id"],
            "entry_id": candidate["entry_id"],
            "status": candidate["status"],
            "duplicate": result["duplicate"],
        }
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
        if fmt == "json":
            _print_json(result)
        else:
            print(_result_markdown(result), end="")
        return 0

    if args.command == "review" and args.review_command == "reject":
        result = service.reject_candidate(args.candidate_id, args.reviewer)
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
