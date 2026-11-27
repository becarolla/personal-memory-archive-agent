"""受限查询入口 bin/paq.cmd 的验收测试。

重点：只放行 personal search / personal show / query --view resume|portfolio；
写入类命令与 --home 等全局参数在启动 CLI 之前被拒绝；被拒调用不产生任何写入。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest
import uuid
from pathlib import Path

from personal_archive.service import ArchiveService
from tests.test_archive import TEST_TMP_ROOT, make_candidate, make_personal_candidate

ROOT = Path(__file__).resolve().parents[1]
PAQ_CMD = ROOT / "bin" / "paq.cmd"
PAQ_PY = ROOT / "bin" / "paq.py"


class PaqWrapperTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = TEST_TMP_ROOT / f"paq-{uuid.uuid4().hex}"
        self._tmpdir.mkdir()
        self.addCleanup(shutil.rmtree, self._tmpdir, ignore_errors=True)
        self.home = self._tmpdir / "store"
        service = ArchiveService(self.home)
        service.init()
        service.submit_candidate(
            make_candidate(
                candidate_id="cand-paq-exp",
                entry_id="exp-paq-one",
                source_id="src-paq-exp",
                locator="demo://test/paq/exp",
            )
        )
        service.approve_candidate("cand-paq-exp", "test-reviewer")
        service.submit_candidate(
            make_personal_candidate(
                candidate_id="cand-paq-skill",
                entry_id="skl-paq-one",
                kind="skill",
                source_id="src-paq-skill",
                locator="demo://test/paq/skill",
                title="技能清单",
                attributes=[{"name": "工具", "value": "Python"}],
            )
        )
        service.approve_candidate("cand-paq-skill", "test-reviewer")

    # -- helpers ---------------------------------------------------------
    def snapshot(self) -> dict[str, tuple[int, int]]:
        return {
            str(path.relative_to(self.home)): (path.stat().st_size, path.stat().st_mtime_ns)
            for path in sorted(self.home.rglob("*"))
            if path.is_file()
        }

    def run_paq(self, *args: str, fixture_home: bool = True) -> subprocess.CompletedProcess[bytes]:
        environment = dict(os.environ)
        environment.pop("PAQ_ECHO", None)
        if fixture_home:
            environment["PERSONAL_ARCHIVE_HOME"] = str(self.home)
        else:
            environment.pop("PERSONAL_ARCHIVE_HOME", None)
        return subprocess.run(
            ["cmd", "/c", "call", str(PAQ_CMD), *args],
            capture_output=True,
            env=environment,
            timeout=120,
        )

    @staticmethod
    def text(data: bytes) -> str:
        return data.decode("utf-8", errors="replace")

    # -- allowed surface -------------------------------------------------
    def test_allowed_search_show_and_query(self) -> None:
        found = self.run_paq("personal", "search", "--keyword", "职责", "--format", "json")
        self.assertEqual(found.returncode, 0, self.text(found.stderr))
        rows = json.loads(self.text(found.stdout))
        self.assertEqual([row["id"] for row in rows], ["exp-paq-one"])
        self.assertEqual(rows[0]["view"], "resume")

        by_category = self.run_paq(
            "personal", "search", "--category", "skill", "--format", "json"
        )
        self.assertEqual(by_category.returncode, 0, self.text(by_category.stderr))
        self.assertEqual(
            [row["id"] for row in json.loads(self.text(by_category.stdout))],
            ["skl-paq-one"],
        )

        shown = self.run_paq("personal", "show", "--id", "skl-paq-one", "--format", "json")
        self.assertEqual(shown.returncode, 0, self.text(shown.stderr))
        self.assertEqual(json.loads(self.text(shown.stdout))["kind"], "skill")

        detailed = self.run_paq(
            "query", "--view", "resume", "--id", "exp-paq-one", "--format", "json"
        )
        self.assertEqual(detailed.returncode, 0, self.text(detailed.stderr))
        self.assertEqual(json.loads(self.text(detailed.stdout))["id"], "exp-paq-one")

    def test_portfolio_still_respects_external_approval(self) -> None:
        denied = self.run_paq("query", "--view", "portfolio", "--id", "exp-paq-one")
        self.assertEqual(denied.returncode, 3, self.text(denied.stderr))
        self.assertIn("未获人工批准", self.text(denied.stderr))

    # -- denied surface --------------------------------------------------
    def test_write_and_unapproved_commands_are_rejected(self) -> None:
        attempts = [
            ("init",),
            ("demo",),
            ("render",),
            ("candidate", "submit", "--file", "x.json"),
            ("review", "list"),
            ("review", "approve", "cand-paq-exp", "--reviewer", "me"),
            ("review", "reject", "cand-paq-exp", "--reviewer", "me"),
            ("history", "--id", "exp-paq-one"),
            ("audit", "list"),
            ("personal", "list"),
            ("personal", "categories"),
            ("personal", "history", "--id", "skl-paq-one"),
        ]
        before = self.snapshot()
        for args in attempts:
            with self.subTest(args=args):
                result = self.run_paq(*args)
                self.assertEqual(result.returncode, 2, self.text(result.stdout))
                self.assertIn("不允许", self.text(result.stderr))
        self.assertEqual(before, self.snapshot())

    def test_global_flags_and_bad_shapes_are_rejected(self) -> None:
        attempts = [
            ("query", "--view", "resume", "--id", "exp-paq-one", "--home", "C:\\Windows"),
            ("personal", "search", "--keyword", "职责", "--home", "C:\\Windows"),
            ("query", "--view", "work", "--id", "exp-paq-one"),
            ("personal", "show", "--id", "skl-paq-one", "--external"),
            ("personal", "search"),
            ("personal", "search", "--keyword", "职责", "--keyword", "x"),
            ("personal", "search", "--keyword"),
            ("query", "--view", "resume"),
            ("personal", "show"),
            ("personal", "search", "职责"),
            ("personal", "search", "--keyword", "职责", "--category", "unknown"),
            ("personal", "search", "--keyword", "职责", "--format", "xml"),
            ("query", "--view", "resume", "--id", "bad id!"),
            ("personal", "search", "--keyword", "-x"),
            (),
        ]
        before = self.snapshot()
        for args in attempts:
            with self.subTest(args=args):
                result = self.run_paq(*args)
                self.assertNotEqual(result.returncode, 0, self.text(result.stdout))
                self.assertNotIn("Traceback", self.text(result.stderr))
        self.assertEqual(before, self.snapshot())

    def test_help_lists_only_read_only_commands(self) -> None:
        helped = self.run_paq("--help")
        self.assertEqual(helped.returncode, 0)
        output = self.text(helped.stdout)
        self.assertIn("personal search", output)
        self.assertIn("personal show", output)
        self.assertIn("query --view resume|portfolio", output)
        self.assertNotIn("candidate submit", output)

    # -- data directory resolution --------------------------------------
    def test_fixture_home_override_and_default_target(self) -> None:
        self.assertTrue((self.home / "store.json").is_file())
        default_home = ROOT / "data"
        created_default = not default_home.exists()
        if created_default:
            ArchiveService(default_home).init()
            self.addCleanup(shutil.rmtree, default_home, ignore_errors=True)
        elif not (default_home / "store.json").is_file():
            ArchiveService(default_home).init()
        environment = dict(os.environ, PAQ_ECHO="1")
        environment.pop("PERSONAL_ARCHIVE_HOME", None)
        echoed = subprocess.run(
            ["cmd", "/c", str(PAQ_CMD), "personal", "search", "--keyword", "x"],
            capture_output=True,
            env=environment,
            timeout=120,
        )
        self.assertEqual(echoed.returncode, 0, self.text(echoed.stderr))
        output = self.text(echoed.stdout)
        self.assertIn("--home", output)
        self.assertIn(str(ROOT), output)
        self.assertIn("data", output)
        self.assertNotIn(str(self.home), output)

    def test_wrapper_has_no_shell_passthrough(self) -> None:
        # 入口只用 argv 列表调用 CLI，不接受 shell 注入字符。
        injected = self.run_paq(
            "personal", "search", "--keyword", "a & del *.* /q", "--format", "json"
        )
        self.assertEqual(injected.returncode, 0, self.text(injected.stderr))
        self.assertEqual(json.loads(self.text(injected.stdout)), [])
        self.assertTrue((self.home / "store.json").is_file())

    def test_entry_files_are_present(self) -> None:
        self.assertTrue(PAQ_CMD.is_file())
        self.assertTrue(PAQ_PY.is_file())
        self.assertFalse((Path(str(PAQ_CMD) + ".bak")).exists())


if __name__ == "__main__":
    unittest.main()
