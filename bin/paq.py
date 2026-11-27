#!/usr/bin/env python
"""受限只读查询包装：把个人档案入口收紧到「搜索 / 详情」两类命令。

只放行以下三种形态（其余一律在运行 CLI 之前拒绝）：

    personal search --keyword K [--category C] [--format md|json]
    personal show   --id ID [--format md|json]
    query --view resume|portfolio --id ID [--format md|json]

被拒绝的例子：init、demo、render、candidate、review、history、audit 等可写或
未批准命令；--home 等任意 CLI 全局参数；--view work；未知参数；多余位置参数。

数据目录：``PERSONAL_ARCHIVE_HOME`` 存在时用它（模拟/验证），否则用本仓库
``data``。包装器总是显式传 ``--home``，因此调用方无法用**命令行参数**把读取指向
别处；但上面这个环境变量按设计可以改指向（供测试/模拟），这是既定行为，不是漏洞。

用法：``python bin/paq.py <允许的命令...>``，或经 ``bin/paq.cmd`` 调用。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
CATEGORIES = frozenset(
    {
        "experience",
        "project",
        "basic",
        "education",
        "skill",
        "interest",
        "other",
        "memory",
    }
)
FORMATS = frozenset({"md", "json"})
VIEWS = frozenset({"resume", "portfolio"})

# 命令形态 -> (允许的选项, 必需选项)
SHAPES: dict[tuple[str, ...], tuple[frozenset[str], frozenset[str]]] = {
    ("personal", "search"): (frozenset({"--keyword", "--category", "--format"}), frozenset()),
    ("personal", "show"): (frozenset({"--id", "--format"}), frozenset({"--id"})),
    ("query",): (frozenset({"--view", "--id", "--format"}), frozenset({"--view", "--id"})),
}

USAGE = (
    "只允许只读查询：\n"
    "  paq.cmd personal search --keyword <词> [--category <类别>] [--format md|json]\n"
    "  paq.cmd personal show --id <ID> [--format md|json]\n"
    "  paq.cmd query --view resume|portfolio --id <ID> [--format md|json]\n"
    "写入类命令（init/demo/render/candidate/review 等）和 --home 等全局参数不可用。"
)


def fail(message: str) -> int:
    print(f"错误: {message}", file=sys.stderr)
    print(USAGE, file=sys.stderr)
    return 2


def resolve_home() -> Path:
    raw = os.environ.get("PERSONAL_ARCHIVE_HOME")
    return Path(raw).expanduser() if raw else REPO / "data"


def match_shape(argv: list[str]) -> tuple[tuple[str, ...], list[str]]:
    for shape in (("personal", "search"), ("personal", "show"), ("query",)):
        if tuple(argv[: len(shape)]) == shape:
            return shape, argv[len(shape):]
    return (), argv


def collect_options(
    shape: tuple[str, ...], rest: list[str]
) -> tuple[dict[str, str], str | None]:
    allowed, required = SHAPES[shape]
    options: dict[str, str] = {}
    index = 0
    while index < len(rest):
        token = rest[index]
        if not token.startswith("--") or token not in allowed:
            return {}, f"不允许的参数: {token}"
        if token in options:
            return {}, f"参数重复: {token}"
        if index + 1 >= len(rest):
            return {}, f"参数缺少取值: {token}"
        options[token] = rest[index + 1]
        index += 2
    missing = sorted(required - set(options))
    if missing:
        return {}, "缺少必需参数: " + " ".join(missing)
    return options, None


def validate(shape: tuple[str, ...], options: dict[str, str]) -> str | None:
    if "--format" in options and options["--format"] not in FORMATS:
        return "--format 只能是 md 或 json"
    if "--id" in options and not ID_PATTERN.match(options["--id"]):
        return "ID 格式不合法"
    if "--view" in options and options["--view"] not in VIEWS:
        return "--view 只能是 resume 或 portfolio"
    if "--category" in options and options["--category"] not in CATEGORIES:
        return "--category 只能是已知类别"
    if "--keyword" in options:
        keyword = options["--keyword"].strip()
        if not keyword:
            return "--keyword 不能为空"
        if keyword.startswith("-"):
            return "--keyword 不能以 - 开头"
        if len(keyword) > 200:
            return "--keyword 过长"
    if shape == ("personal", "search") and not (
        {"--keyword", "--category"} & set(options)
    ):
        return "personal search 至少需要 --keyword 或 --category"
    return None


def build_argv(shape: tuple[str, ...], options: dict[str, str], home: Path) -> list[str]:
    ordered: list[str] = ["--home", str(home)]
    if "--format" in options:
        ordered.extend(["--format", options["--format"]])
    ordered.extend(shape)
    for flag in ("--keyword", "--category", "--id", "--view"):
        if flag in options:
            ordered.extend([flag, options[flag]])
    return ordered


def _configure_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, OSError):
            pass


def main(argv: list[str]) -> int:
    _configure_stdio()
    if argv and argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    if not argv:
        return fail("缺少命令")
    shape, rest = match_shape(argv)
    if not shape:
        return fail(f"不允许的命令: {' '.join(argv[:2])}".strip())
    options, error = collect_options(shape, rest)
    if error:
        return fail(error)
    error = validate(shape, options)
    if error:
        return fail(error)

    home = resolve_home()
    if not home.is_dir():
        return fail(f"数据目录不存在: {home}")
    cli_argv = build_argv(shape, options, home)

    if os.environ.get("PAQ_ECHO"):
        print("python -m personal_archive " + " ".join(
            f'"{arg}"' if arg == str(home) else arg for arg in cli_argv
        ))
        return 0

    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(REPO) + os.pathsep + environment.get("PYTHONPATH", "")
    completed = subprocess.run(
        [sys.executable, "-m", "personal_archive", *cli_argv],
        cwd=str(REPO),
        env=environment,
    )
    return completed.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
