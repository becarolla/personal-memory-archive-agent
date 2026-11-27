"""可重复的模拟数据演示：提交 -> 人工审核 -> 新会话查询。"""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any

from .errors import ValidationError
from .service import ArchiveService
from .store import atomic_write_text

DEMO_EXPERIENCE_ID = "exp-demo-data-intern"
DEMO_PROJECT_ID = "prj-demo-campus-api"
DEMO_EXPERIENCE_CANDIDATE = "cand-demo-exp-001"
DEMO_PROJECT_CANDIDATE = "cand-demo-prj-001"

DEMO_CANDIDATES: list[dict[str, Any]] = [
    {
        "candidate_id": DEMO_EXPERIENCE_CANDIDATE,
        "entry_id": DEMO_EXPERIENCE_ID,
        "kind": "experience",
        "operation": "create",
        "submitted_by": "demo-agent",
        "title": "数据平台实习生",
        "organization": "星岚数据实验室（模拟）",
        "dates": {"start": "2023-07", "end": "2023-12"},
        "responsibilities": [
            "维护内部指标口径文档，整理每周数据质量检查结果",
            "协助产品与数据同学对齐报表字段含义",
        ],
        "personal_contribution": [
            "把 6 张分散的指标表合并成一份口径清单",
            "编写 12 个数据质量检查用例并记录执行结果",
        ],
        "team_results": [
            "团队周报准备时间从约 3 小时降到 1 小时（模拟数据）",
            "季度数据事故复盘的检查项被后续项目复用",
        ],
        "unknowns": [],
        "sources": [
            {
                "source_id": "src-demo-exp-resume",
                "type": "demo",
                "locator": "demo://simulated/resume/2023-intern#bullets-1-3",
            },
            {
                "source_id": "src-demo-exp-chat",
                "type": "demo",
                "locator": "demo://simulated/chat/session-014#turn-8",
            },
        ],
        "external": {
            "summary": (
                "在模拟的数据平台实习中负责指标口径整理与数据质量检查，"
                "帮助团队缩短周报准备时间。"
            ),
            "highlights": [
                "合并 6 张指标表为一份可维护的口径清单",
                "编写 12 个数据质量检查用例",
            ],
        },
    },
    {
        "candidate_id": DEMO_PROJECT_CANDIDATE,
        "entry_id": DEMO_PROJECT_ID,
        "kind": "project",
        "operation": "create",
        "submitted_by": "demo-agent",
        "title": "校园活动报名 API",
        "organization": "青禾公益技术小组（模拟）",
        "dates": {"start": "2024-02", "end": "2024-05"},
        "responsibilities": [
            "实现报名接口、名额校验和错误码约定",
            "编写部署说明与回滚步骤",
        ],
        "personal_contribution": [
            "设计并实现 4 个 REST 接口",
            "补充 18 个自动化测试，覆盖重复报名和名额耗尽",
        ],
        "team_results": [
            "报名页面在模拟演练中支撑 300 次提交",
            "上线检查清单被小组后续活动复用",
        ],
        "unknowns": [],
        "sources": [
            {
                "source_id": "src-demo-prj-portfolio",
                "type": "demo",
                "locator": "demo://simulated/portfolio/2024-campus-api#readme",
            },
            {
                "source_id": "src-demo-prj-chat",
                "type": "demo",
                "locator": "demo://simulated/chat/session-022#turn-3",
            },
        ],
        "external": {
            "summary": (
                "为模拟的校园公益活动实现报名 API，覆盖名额校验、重复报名和部署回滚说明。"
            ),
            "highlights": [
                "4 个 REST 接口与 18 个自动化测试",
                "模拟演练中支撑 300 次报名提交",
            ],
        },
    },
]


def _resolve_home(home: Path | str) -> Path:
    return Path(home).expanduser().resolve()


def _prepare_demo_home(home: Path, *, reset: bool) -> None:
    project_data = (Path(__file__).resolve().parents[1] / "data").resolve()
    cwd_data = (Path.cwd() / "data").resolve()
    if home in {project_data, cwd_data}:
        raise ValidationError("demo 不使用 data 目录；请使用 demo_data 或临时目录")
    if home.exists():
        contents = list(home.iterdir())
        marker = home / ".demo-store"
        if contents and not marker.exists():
            raise ValidationError(
                f"demo 只操作空目录或带 .demo-store 标记的演示目录: {home}"
            )
        if reset and marker.exists():
            shutil.rmtree(home)
    if not home.exists():
        home.mkdir(parents=True, exist_ok=True)
    marker = home / ".demo-store"
    if not marker.exists():
        atomic_write_text(marker, "本目录由 personal_archive demo 创建，可被 --reset 重建。\n")


def run_demo(home: Path | str, *, reset: bool = False) -> dict[str, Any]:
    home = _resolve_home(home)
    _prepare_demo_home(home, reset=reset)
    service = ArchiveService(home)
    service.init()

    candidates_dir = home / "candidates"
    candidates_dir.mkdir(parents=True, exist_ok=True)
    candidate_files: list[str] = []
    steps: list[dict[str, Any]] = []

    for raw in copy.deepcopy(DEMO_CANDIDATES):
        candidate_path = candidates_dir / f"{raw['candidate_id']}.json"
        atomic_write_text(
            candidate_path,
            json.dumps(raw, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        )
        candidate_files.append(str(candidate_path))
        submitted = service.submit_candidate(raw)
        steps.append(
            {
                "action": "submit",
                "candidate_id": raw["candidate_id"],
                "duplicate": submitted["duplicate"],
                "status": submitted["candidate"]["status"],
            }
        )
        approved = service.approve_candidate(
            raw["candidate_id"], "demo-reviewer", approve_external=True
        )
        steps.append(
            {
                "action": "approve",
                "candidate_id": raw["candidate_id"],
                "status": approved["status"],
                "version": approved["version"],
                "duplicate": approved["duplicate"],
            }
        )

    experience = service.query("resume", DEMO_EXPERIENCE_ID)
    project = service.query("portfolio", DEMO_PROJECT_ID)
    return {
        "home": str(home),
        "candidate_files": candidate_files,
        "steps": steps,
        "queries": {
            "experience_resume": experience,
            "project_portfolio": project,
        },
    }
