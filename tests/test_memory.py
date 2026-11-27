"""通用记忆（memory）正式能力的回归测试。

只使用工作区内临时目录，不读写 data/；覆盖创建、正文/属性、成员级局部更正、
未提交字段/成员保留、显式移除、版本历史与只读查询。
"""

from __future__ import annotations

import copy
import json
import shutil
import unittest
import uuid
from pathlib import Path

from personal_archive.service import ArchiveService

ROOT = Path(__file__).resolve().parents[1]
TEST_TMP_ROOT = ROOT / ".test-tmp"


def _source(source_id: str = "src-mem-1", locator: str = "demo://test/memory/1") -> list[dict]:
    return [{"source_id": source_id, "type": "demo", "locator": locator}]


def _members() -> list[dict]:
    return [
        {"对象": "整组", "状态": "待定稿", "性质": "当前", "说明": "3 个已确认，2 个待确认"},
        {"对象": "成员A", "状态": "已确认", "性质": "当前", "说明": "用户原话：三个已经确认"},
        {"对象": "成员B", "状态": "已确认", "性质": "当前", "说明": "用户原话：三个已经确认"},
        {"对象": "成员C", "状态": "已确认", "性质": "当前", "说明": "用户原话：三个已经确认"},
        {"对象": "成员D", "状态": "待确认", "性质": "当前", "说明": "用户原话：还在等确认"},
        {"对象": "成员E", "状态": "待确认", "性质": "当前", "说明": "用户原话：还在等确认"},
        {"对象": "整组", "状态": "定稿", "性质": "计划", "计划状态": "未完成", "说明": "等两个确认"},
    ]


def make_memory_create() -> dict:
    return {
        "candidate_id": "cand-mem-create-001",
        "entry_id": "mem-example-group",
        "kind": "memory",
        "operation": "create",
        "submitted_by": "test-agent",
        "title": "示例分组记录",
        "summary": "3 个已确认，2 个待确认",
        "collection": "example/groups",
        "topic": "示例分组",
        "status": "待定稿",
        "aliases": ["示例清单", "示例组"],
        "body": {
            "blocks": [
                {
                    "block_id": "b1",
                    "type": "text",
                    "format": "markdown",
                    "text": "帮我把示例分组的示例清单记一下：一共五个。",
                }
            ]
        },
        "attributes": {"分组": {"场景": "示例"}, "状态明细": _members()},
        "member_keys": {"状态明细": ["对象", "性质"]},
        "unknowns": [],
        "sources": _source(),
    }


def make_memory_patch(base_version: int = 1) -> dict:
    return {
        "candidate_id": "cand-mem-update-001",
        "entry_id": "mem-example-group",
        "kind": "memory",
        "operation": "update",
        "base_version": base_version,
        "submitted_by": "test-agent",
        "patch": {
            "fields": {
                "status": "可定稿",
                "summary": "五个均已确认；可定稿（尚未定稿）",
                "aliases": ["示例清单", "示例组", "定稿"],
            },
            "attributes": {
                "状态明细": [
                    {
                        "对象": "整组",
                        "状态": "可定稿",
                        "性质": "当前",
                        "说明": "五个均已确认；可定稿，尚未定稿",
                    },
                    {
                        "对象": "成员D",
                        "状态": "已确认",
                        "性质": "当前",
                        "说明": "用户原话：都确认了",
                    },
                    {
                        "对象": "成员E",
                        "状态": "已确认",
                        "性质": "当前",
                        "说明": "用户原话：都确认了",
                    },
                ]
            },
            "remove_members": {"状态明细": [{"对象": "整组", "性质": "计划"}]},
            "body_blocks": {"b1": "用户原话：五个均已确认，可以定稿。"},
        },
        "sources": _source("src-mem-2", "demo://test/memory/2"),
    }


class MemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = TEST_TMP_ROOT / f"test-memory-{uuid.uuid4().hex}"
        self._tmpdir.mkdir()
        self.addCleanup(shutil.rmtree, self._tmpdir, ignore_errors=True)
        self.home = self._tmpdir / "store"
        self.service = ArchiveService(self.home)
        self.service.init()

    def _approve(self, raw: dict, reviewer: str = "test-reviewer") -> dict:
        self.service.submit_candidate(raw)
        return self.service.approve_candidate(raw["candidate_id"], reviewer)

    def test_create_memory_read_and_search(self) -> None:
        result = self._approve(make_memory_create())
        self.assertEqual(result["version"], 1)
        shown = self.service.get_personal("mem-example-group")
        self.assertEqual(shown["kind"], "memory")
        self.assertEqual(shown["body"]["blocks"][0]["block_id"], "b1")
        self.assertEqual(shown["attributes"]["分组"]["场景"], "示例")
        self.assertEqual(shown["member_keys"], {"状态明细": ["对象", "性质"]})
        self.assertEqual(shown["version"], 1)
        self.assertEqual(shown["review_status"], "approved")
        self.assertNotIn("external", shown)
        self.assertIn("available", shown)
        self.assertIn("decision", shown)

        rows = self.service.search_records(keyword="成员A")
        self.assertEqual([row["id"] for row in rows], ["mem-example-group"])
        self.assertEqual(rows[0]["view"], "personal")
        self.assertIsNone(rows[0]["summary"])
        self.assertIn("仅用于定位", rows[0]["summary_note"])
        rows = self.service.search_records(category="memory")
        self.assertEqual([row["id"] for row in rows], ["mem-example-group"])
        self.assertEqual(self.service.list_personal("memory")[0]["id"], "mem-example-group")
        self.assertEqual(self.service.personal_categories()["memory"], 1)

        self.assertEqual(self.service.render_all()["rendered"], 1)
        markdown = self.service.store.entry_markdown_path("mem-example-group").read_text(
            encoding="utf-8"
        )
        self.assertIn("mem-example-group", markdown)
        self.assertIn("状态明细", markdown)

        with self.assertRaises(Exception):
            self.service.query("resume", "mem-example-group")
        with self.assertRaises(Exception):
            self.service.query("portfolio", "mem-example-group")

    def test_patch_preserves_untouched_members_and_fields(self) -> None:
        self._approve(make_memory_create())
        before = self.service.get_personal("mem-example-group")
        self._approve(make_memory_patch())
        after = self.service.get_personal("mem-example-group")

        self.assertEqual(after["version"], 2)
        self.assertEqual(after["status"], "可定稿")
        self.assertEqual(after["body"]["blocks"][0]["text"], "用户原话：五个均已确认，可以定稿。")
        self.assertEqual(after["attributes"]["分组"]["场景"], "示例")

        def member(record: dict, name: str) -> dict:
            for item in record["attributes"]["状态明细"]:
                if item.get("对象") == name and item.get("性质") == "当前":
                    return item
            raise AssertionError(name)

        for name in ("成员A", "成员B", "成员C"):
            self.assertEqual(member(after, name), member(before, name))
            self.assertTrue(member(after, name)["说明"])
        self.assertEqual(member(after, "成员D")["状态"], "已确认")
        self.assertEqual(member(after, "成员E")["说明"], "用户原话：都确认了")
        self.assertFalse(
            any(
                item.get("对象") == "整组" and item.get("性质") == "计划"
                for item in after["attributes"]["状态明细"]
            )
        )

        history = self.service.personal_history("mem-example-group")
        self.assertEqual([item["version"] for item in history["versions"]], [1, 2])
        self.assertEqual(history["versions"][0]["snapshot"]["status"], "待定稿")
        self.assertEqual(history["versions"][0]["snapshot"]["attributes"]["状态明细"], _members())

    def test_memory_create_rejects_missing_or_duplicate_member_identity(self) -> None:
        missing = make_memory_create()
        missing["candidate_id"] = "cand-mem-bad-member-missing"
        missing["attributes"]["状态明细"][1].pop("性质")
        with self.assertRaises(Exception):
            self.service.submit_candidate(missing)

        duplicate = make_memory_create()
        duplicate["candidate_id"] = "cand-mem-bad-member-duplicate"
        duplicate["attributes"]["状态明细"][2]["对象"] = duplicate["attributes"]["状态明细"][1]["对象"]
        duplicate["attributes"]["状态明细"][2]["性质"] = duplicate["attributes"]["状态明细"][1]["性质"]
        with self.assertRaises(Exception):
            self.service.submit_candidate(duplicate)

    def test_remove_members_requires_declared_identity_and_fails_atomically(self) -> None:
        self._approve(make_memory_create())
        before = self.service.get_personal("mem-example-group")

        by_status = {
            **make_memory_patch(),
            "candidate_id": "cand-mem-remove-by-status",
            "patch": {"remove_members": {"状态明细": [{"状态": "待定稿"}]}},
        }
        self.service.submit_candidate(by_status)
        with self.assertRaises(Exception):
            self.service.approve_candidate("cand-mem-remove-by-status", "test-reviewer")
        self.assertEqual(self.service.get_personal("mem-example-group")["version"], 1)
        self.assertEqual(self.service.get_personal("mem-example-group")["attributes"], before["attributes"])

        redefine = {
            **make_memory_patch(),
            "candidate_id": "cand-mem-redefine-keys",
            "patch": {
                "member_keys": {"状态明细": ["状态"]},
                "attributes": {"状态明细": [{"状态": "已确认"}]},
            },
        }
        self.service.submit_candidate(redefine)
        with self.assertRaises(Exception):
            self.service.approve_candidate("cand-mem-redefine-keys", "test-reviewer")
        self.assertEqual(self.service.get_personal("mem-example-group")["version"], 1)

    def test_old_record_kinds_still_work(self) -> None:
        raw = {
            "candidate_id": "cand-old-other-001",
            "entry_id": "oth-old-other",
            "kind": "other",
            "operation": "create",
            "submitted_by": "test-agent",
            "title": "旧其他自述",
            "summary": "旧格式",
            "attributes": [{"name": "字段", "value": "旧值"}],
            "details": [],
            "unknowns": [],
            "sources": _source("src-old-1", "demo://test/old/1"),
        }
        self._approve(raw)
        shown = self.service.get_personal("oth-old-other")
        self.assertEqual(shown["attributes"], [{"name": "字段", "value": "旧值"}])
        self.assertEqual(
            self.service.personal_categories(),
            {
                "basic": 0,
                "education": 0,
                "interest": 0,
                "other": 1,
                "skill": 0,
            },
        )


if __name__ == "__main__":
    unittest.main()


