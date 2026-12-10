"""Render the patched, pinned upstream LuCI view and verify build provenance."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts"))
from build_identity import apply_build_identity, build_identity, current_timestamp, VIEW_PATH

# Exact upstream fixture: immortalwrt/luci f510ed8fb75c05df11f00b660bf8a45364b56ac6,
# modules/luci-mod-status/htdocs/luci-static/resources/view/status/include/10_system.js.
FIXTURE = ROOT / "Tests/fixtures/10_system-build-identity.js"
STAMP = "2026-12-10T08:27:27Z"
NODE_RENDER = r"""
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const element = (tag, attrs, children = []) => ({
    tag, attrs, children, appendChild(child) { this.children.push(child); }
});
const view = new Function('baseclass', 'rpc', 'uci', 'L', '_', 'E', input)(
    { extend: value => value }, { declare: () => () => undefined },
    { get: () => null }, { isObject: value => typeof value === 'object' && value !== null },
    value => value, element
);
const table = view.render([
    {hostname: 'SBE1V1K', model: 'Askey SBE1V1K',
     release: {description: 'ImmortalWRT SNAPSHOT r0-60232ef', target: 'qualcommbe/ipq95xx'},
     kernel: '6.18.60'},
    {}, {cpubench: ''}, {}, {}, {},
    {branch: 'LuCI Master', revision: '26.341.31641~f510ed8'}, 0
]);
const rows = Object.fromEntries(table.children.map(row =>
    [row.children[0].children[0], row.children[1].children[0]]));
process.stdout.write(JSON.stringify(rows));
"""


class BuildIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.source = Path(self.temporary.name) / "wrt"
        self.view = self.source / VIEW_PATH
        self.view.parent.mkdir(parents=True)
        self.view.write_bytes(FIXTURE.read_bytes())
        self.config = self.source / ".config"
        self.config.write_text('CONFIG_VERSION_NUMBER="SNAPSHOT"\nCONFIG_VERSION_CODE="r0-60232ef"\n')
        self.provenance = self.source / "ci-source.json"
        self.provenance.write_text(json.dumps({"commit": "a" * 40, "branch": "owrt"}))
        self.release = self.source / "package/base-files/files/etc/openwrt_release"
        self.release.parent.mkdir(parents=True)
        self.release.write_text("DISTRIB_REVISION='r0-60232ef'\nDISTRIB_DESCRIPTION='ImmortalWRT SNAPSHOT r0-60232ef'\n")

    def test_fixture_matches_recorded_upstream_git_blob(self):
        content = FIXTURE.read_bytes()
        blob = b"blob " + str(len(content)).encode() + b"\0" + content
        self.assertEqual(hashlib.sha1(blob).hexdigest(), "aa46d48ae0fa397123d6916469d6051c7019f0ba")

    def test_shanghai_timestamp_has_seconds_and_shared_label(self):
        identity = build_identity(STAMP, "yes")
        self.assertEqual(identity["display_tag"], "yjy116-26.12.10-16.27.27")
        self.assertEqual(identity["timezone"], "Asia/Shanghai")
        self.assertEqual(identity["build_time"], "2026-12-10T16:27:27+08:00")
        self.assertEqual(build_identity(STAMP, "no")["display_tag"], identity["display_tag"])
        self.assertEqual(build_identity("2026-12-10T16:27:27+08:00", "yes"), identity)

    def test_timezone_rollover_uses_next_calendar_day(self):
        self.assertEqual(build_identity("2026-12-31T18:02:03Z", "yes")["display_tag"],
                         "yjy116-27.01.01-02.02.03")

    def test_current_timestamp_ignores_source_date_epoch(self):
        before = datetime.now(timezone.utc).replace(microsecond=0)
        with patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "1"}):
            actual = datetime.fromisoformat(current_timestamp().replace("Z", "+00:00"))
        self.assertGreaterEqual(actual, before)
        self.assertLessEqual(actual, datetime.now(timezone.utc))

    def test_rejects_ambiguous_timestamp_variant_and_builder(self):
        for stamp, wifi, builder in [
            ("2026-12-10T08:27:27", "yes", "yjy116"),
            ("2026-12-10", "yes", "yjy116"),
            (STAMP, "both", "yjy116"),
            (STAMP, "yes", 'x";alert(1);//'),
        ]:
            with self.subTest(stamp=stamp, wifi=wifi, builder=builder):
                with self.assertRaises(ValueError):
                    build_identity(stamp, wifi, builder)

    def test_real_upstream_view_renders_suffix_and_preserves_source_kernel(self):
        if not shutil.which("node"):
            self.skipTest("Node.js is needed to execute the actual LuCI render function")
        original = self.view.read_bytes()
        config, provenance, release = self.config.read_bytes(), self.provenance.read_bytes(), self.release.read_bytes()
        record = apply_build_identity(self.source, STAMP, "yes")
        result = subprocess.run(["node", "-e", NODE_RENDER],
                                input=json.dumps(self.view.read_text(encoding="utf-8")),
                                text=True, encoding="utf-8", capture_output=True, timeout=15, check=True)
        rows = json.loads(result.stdout)
        self.assertEqual(rows["Firmware Version"],
                         "ImmortalWRT SNAPSHOT r0-60232ef / LuCI Master 26.341.31641~f510ed8 / yjy116-26.12.10-16.27.27")
        self.assertEqual(rows["Kernel Version"], "6.18.60")
        self.assertEqual(rows["Target Platform"], "qualcommbe/ipq95xx")
        self.assertEqual(self.config.read_bytes(), config)
        self.assertEqual(self.provenance.read_bytes(), provenance)
        self.assertEqual(self.release.read_bytes(), release)
        self.assertEqual(record["original_sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(record["patched_sha256"], hashlib.sha256(self.view.read_bytes()).hexdigest())
        self.assertEqual(record["source_provenance"]["commit"], "a" * 40)
        self.assertEqual(json.loads((self.source / "ci-build/build-identity.json").read_text()), record)

    def test_same_identity_is_idempotent_and_different_identity_fails(self):
        first = apply_build_identity(self.source, STAMP, "yes")
        content = self.view.read_bytes()
        self.assertEqual(apply_build_identity(self.source, STAMP, "yes"), first)
        self.assertEqual(self.view.read_bytes(), content)
        with self.assertRaisesRegex(ValueError, "different"):
            apply_build_identity(self.source, "2026-12-11T08:27:27Z", "yes")
        self.assertEqual(self.view.read_bytes(), content)

    def test_drift_or_duplicate_fails_before_writes(self):
        original = FIXTURE.read_text(encoding="utf-8")
        for text in (original.replace("(luciversion || '')", "luciversion"), original + original):
            with self.subTest(duplicate=text.count("Firmware Version")):
                self.view.write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "exactly one"):
                    apply_build_identity(self.source, STAMP, "yes")
                self.assertEqual(self.view.read_text(encoding="utf-8"), text)
                self.assertFalse((self.source / "ci-build/build-identity.json").exists())

    def test_changed_patched_content_is_rejected(self):
        apply_build_identity(self.source, STAMP, "yes")
        self.view.write_text(self.view.read_text(encoding="utf-8") + "// changed\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed"):
            apply_build_identity(self.source, STAMP, "yes")

    def test_cli_applies_shared_timestamp(self):
        result = subprocess.run([sys.executable, str(ROOT / "Scripts/build_identity.py"),
                                 "apply", "--source", str(self.source), "--timestamp", STAMP,
                                 "--wifi", "no"], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads((self.source / "ci-build/build-identity.json").read_text())
        self.assertEqual(record["display_tag"], "yjy116-26.12.10-16.27.27")
        self.assertEqual(record["wifi"], "no")


if __name__ == "__main__":
    unittest.main()
