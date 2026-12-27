"""从任意项目记录一个已核对的重大节点。正式档案相对技能的物理位置定位。"""

import argparse
import os
from pathlib import Path
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True, help="UTF-8 节点文件，或 - 从标准输入读取")
    parser.add_argument("--workspace", help="已授权的项目根目录绝对路径")
    parser.add_argument("--token", help="文档核对令牌")
    parser.add_argument("--codex", action="store_true", help="Codex 项目收尾时同时生成待审核候选")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[4]
    home = Path(os.environ.get("PERSONAL_ARCHIVE_HOME") or root / "data")
    if not home.is_absolute():
        parser.error("PERSONAL_ARCHIVE_HOME 须为绝对路径")
    if not (root / "personal_archive" / "cli.py").is_file():
        parser.error("未找到配套档案程序，请使用完整安装中的技能或其目录链接")
    sys.path.insert(0, str(root))
    from personal_archive.cli import main as run_archive

    command = ["--home", str(home), "project", "milestone", "--file", args.file]
    if args.workspace:
        command.extend(["--workspace", args.workspace])
    if args.token:
        command.extend(["--token", args.token])
    if args.codex:
        command.append("--codex")
    return run_archive(command)


if __name__ == "__main__":
    raise SystemExit(main())
