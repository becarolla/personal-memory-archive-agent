"""跨工作目录访问同一份本地 OpenKnowledge。paq 仍是档案的受限只读入口。"""

import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from personal_archive.cli import main

if __name__ == "__main__":
    source = Path(os.environ.get("PERSONAL_ARCHIVE_HOME") or ROOT / "data")
    if not source.is_absolute():
        sys.exit("PERSONAL_ARCHIVE_HOME 需要明确的绝对路径")
    sys.exit(main(["--home", str(source), "wiki", *sys.argv[1:]]))
