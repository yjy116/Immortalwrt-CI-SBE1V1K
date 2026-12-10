"""Exercise the backport against the actual pinned feed and upstream C source."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts"))
from integrate_ttyd import PATCH, PATCH_NAME, SOURCE_HASH, integrate_ttyd

FIXTURES = Path(__file__).with_name("fixtures")


class TtydIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.package = self.root / "feeds/packages/utils/ttyd"
        self.patches = self.package / "patches"
        self.patches.mkdir(parents=True)
        self.recipe = self.package / "Makefile"
        self.recipe.write_bytes((FIXTURES / "ttyd-1.7.7.Makefile").read_bytes())
        self.log_patch = self.patches / "100-log-to-syslog.patch"
        self.log_patch.write_bytes((FIXTURES / "ttyd-100-log-to-syslog.patch").read_bytes())

    def snapshot(self):
        return {p.relative_to(self.package).as_posix(): p.read_bytes()
                for p in self.package.rglob("*") if p.is_file()}

    def expect_rejected_without_changes(self, message):
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, message):
            integrate_ttyd(self.root)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.root / "ci-build/ttyd-integration.json").exists())

    def test_backport_is_identical_to_reviewed_upstream_patch(self):
        official = (FIXTURES / "ttyd-110-run-libuv-loop-directly.patch").read_text()
        self.assertEqual(PATCH, official)
        record = integrate_ttyd(self.root)
        self.assertEqual(record["action"], "backported")
        self.assertEqual(record["package_release"], 2)
        self.assertEqual(record["source_sha256"], SOURCE_HASH)
        self.assertEqual((self.patches / PATCH_NAME).read_text(), official)
        self.assertEqual(
            json.loads((self.root / "ci-build/ttyd-integration.json").read_text()), record
        )

    def test_repeat_does_not_duplicate_patch_or_bump_release(self):
        integrate_ttyd(self.root)
        before = self.snapshot()
        record = integrate_ttyd(self.root)
        self.assertEqual(record["action"], "already-fixed")
        self.assertEqual(self.snapshot(), before)

    def test_recognizes_feed_fix_with_different_filename_and_rebased_numbers(self):
        official = (FIXTURES / "ttyd-110-run-libuv-loop-directly.patch").read_text()
        rebased = official[official.index("--- a/src/server.c\n"):]
        rebased = rebased.replace("@@ -610,7 +610,7 @@", "@@ -612,7 +612,7 @@")
        (self.patches / "120-upstream-libuv.patch").write_text(rebased)
        self.recipe.write_text(self.recipe.read_text().replace("PKG_RELEASE:=1", "PKG_RELEASE:=2"))
        before = self.snapshot()
        record = integrate_ttyd(self.root)
        self.assertEqual(record["action"], "already-fixed")
        self.assertEqual(record["patch"], "120-upstream-libuv.patch")
        self.assertEqual(self.snapshot(), before)

    def test_unknown_source_version_fails_closed(self):
        self.recipe.write_text(self.recipe.read_text().replace("PKG_VERSION:=1.7.7", "PKG_VERSION:=1.7.8"))
        self.expect_rejected_without_changes("recipe/source changed")

    def test_changed_source_hash_fails_closed(self):
        self.recipe.write_text(self.recipe.read_text().replace(SOURCE_HASH, "0" * 64))
        self.expect_rejected_without_changes("recipe/source changed")

    def test_changed_build_recipe_fails_closed(self):
        self.recipe.write_text(self.recipe.read_text() + "\ndefine Build/Prepare\n\ttrue\nendef\n")
        self.expect_rejected_without_changes("recipe/source changed")

    def test_unknown_patch_cannot_hide_context_drift(self):
        self.log_patch.write_text(self.log_patch.read_text().replace("LOG_PID", "LOG_PERROR"))
        self.expect_rejected_without_changes("Unknown ttyd patch/context")

    def test_unrecognized_loop_fix_is_not_mistaken_for_upstream_fix(self):
        (self.patches / PATCH_NAME).write_text(PATCH.replace("UV_RUN_DEFAULT", "UV_RUN_ONCE"))
        self.expect_rejected_without_changes("Unknown ttyd patch/context")

    def test_changed_loop_context_fails_closed(self):
        (self.patches / PATCH_NAME).write_text(PATCH.replace("sig_count; i++", "sig_count; ++i"))
        self.expect_rejected_without_changes("Unknown ttyd patch/context")

    def test_invalid_hunk_length_fails_closed(self):
        (self.patches / PATCH_NAME).write_text(PATCH.replace("@@ -610,7", "@@ -610,8"))
        self.expect_rejected_without_changes("Unknown ttyd patch/context")

    def test_additional_diff_before_loop_fix_is_not_ignored(self):
        extra = "--- a/CMakeLists.txt\n+++ b/CMakeLists.txt\n@@ -1 +1 @@\n-old\n+new\n"
        (self.patches / PATCH_NAME).write_text(extra + PATCH)
        self.expect_rejected_without_changes("Unknown ttyd patch/context")

    def test_duplicate_upstream_patches_fail_closed(self):
        (self.patches / PATCH_NAME).write_text(PATCH)
        (self.patches / "120-duplicate.patch").write_text(PATCH)
        self.expect_rejected_without_changes("Duplicate ttyd")

    def test_real_source_accepts_syslog_then_loop_fix_and_preserves_shutdown(self):
        # git apply performs real unified-diff context validation (including
        # the line offset introduced by the existing syslog patch).
        self.assertIsNotNone(shutil.which("git"), "git is required to verify the actual patches")
        upstream = (FIXTURES / "ttyd-1.7.7-server.c").read_text(encoding="utf-8").encode("utf-8")
        self.assertEqual(
            hashlib.sha256(upstream).hexdigest(),
            "0695a060aa52b8e020f166ce8c0ed27fe3fcd6fa03a1bfb3755c0d0a8b01fb91",
        )
        build = self.root / "ttyd"
        (build / "src").mkdir(parents=True)
        server = build / "src/server.c"
        server.write_bytes(upstream)
        integrate_ttyd(self.root)
        for patch in sorted(self.patches.iterdir()):
            result = subprocess.run(
                ["git", "apply", "--verbose", str(patch)], cwd=build,
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        patched = server.read_text()
        self.assertNotIn("lws_service(context, 0);", patched)
        self.assertEqual(patched.count("uv_run(server->loop, UV_RUN_DEFAULT);"), 1)
        self.assertIn("uv_stop(server->loop);", patched)
        self.assertIn("info.foreign_loops = foreign_loops;", patched)
        self.assertIn("lws_set_log_level(debug_level, lwsl_emit_syslog);", patched)
        self.assertIn("lws_context_destroy(context);", patched)


if __name__ == "__main__":
    unittest.main()
