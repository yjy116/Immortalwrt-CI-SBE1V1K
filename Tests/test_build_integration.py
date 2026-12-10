"""Check shared matrix identity wiring and truthful defaults in release notes."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts"))
from release_notes import defaults_notes


class BuildWorkflowContractTests(unittest.TestCase):
    def test_one_timestamp_is_passed_to_both_build_variants(self):
        parent = (ROOT / ".github/workflows/SBE1V1K.yml").read_text()
        core = (ROOT / ".github/workflows/WRT-CORE.yml").read_text()
        self.assertEqual(parent.count("Scripts/build_identity.py timestamp"), 1)
        self.assertIn("build_timestamp: ${{ steps.select.outputs.build_timestamp }}", parent)
        self.assertIn("build_timestamp: ${{ needs.matrix.outputs.build_timestamp }}", parent)
        self.assertIn("build_timestamp:\n        required: true\n        type: string", core)
        self.assertIn("BUILD_TIMESTAMP: ${{ inputs.build_timestamp }}", core)
        self.assertNotIn("Scripts/build_identity.py timestamp", core)
        self.assertIn('--timestamp "$BUILD_TIMESTAMP" --wifi "$WIFI"', core)

    def test_integrations_run_after_feeds_and_before_configuration(self):
        core = (ROOT / ".github/workflows/WRT-CORE.yml").read_text()
        for script in ("integrate_ttyd.py", "integrate_device_defaults.py"):
            self.assertLess(core.index("./scripts/feeds update -a"), core.index(script))
            self.assertLess(core.index(script), core.index("Scripts/configure.py"))
        self.assertLess(core.index("Scripts/configure.py"), core.index("Scripts/build_identity.py apply"))
        self.assertLess(core.index("Scripts/build_identity.py apply"), core.index("Scripts/compile_firmware.sh"))
        checks = (ROOT / ".github/workflows/CHECK.yml").read_text()
        self.assertIn("lua5.1 busybox", checks)

    def test_build_and_checks_install_real_squashfs_tools(self):
        core = (ROOT / ".github/workflows/WRT-CORE.yml").read_text()
        self.assertIn("bash Scripts/setup_runner.sh", core)
        self.assertIn("squashfs-tools", (ROOT / "Scripts/setup_runner.sh").read_text())
        self.assertIn("lua5.1 busybox squashfs-tools", (ROOT / ".github/workflows/CHECK.yml").read_text())


class ReleaseDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.artifacts = Path(self.temporary.name)

    def write_record(self, record):
        (self.artifacts / "ci-device-defaults.json").write_text(json.dumps(record), encoding="utf-8")

    def test_legacy_artifact_does_not_claim_new_password_or_enabled_wifi(self):
        text = defaults_notes(self.artifacts, "yes")
        self.assertIn("初始禁用", text)
        self.assertIn("登录密码：无", text)
        self.assertNotIn("77915558", text)
        self.assertNotIn("/srv/downloads", text)

    def test_current_artifact_uses_recorded_public_defaults(self):
        public = {
            "root_password": "77915558", "qbittorrent_password": "77915558",
            "qbittorrent_username": "admin", "qbittorrent_download_dir": "/srv/downloads",
            "minimum_recommended_free_mib": 1024, "wifi_password": "77915558",
            "wifi_country": "US", "wifi_ssids": ["SBE1V1K-2G", "SBE1V1K-5G", "SBE1V1K-6G"],
        }
        self.write_record({"schema": 1, "public_defaults": public})
        text = defaults_notes(self.artifacts, "yes")
        for value in ("77915558", "SBE1V1K-2G", "SBE1V1K-5G", "SBE1V1K-6G", "US", "/srv/downloads", "1 GiB"):
            self.assertIn(value, text)
        self.assertIn("已有密码", text)
        self.assertNotIn("初始禁用", text)
        public["wifi_password"] = "changed-in-older-build"
        self.write_record({"schema": 1, "public_defaults": public})
        self.assertIn("changed-in-older-build", defaults_notes(self.artifacts, "yes"))

    def test_wired_artifact_does_not_claim_radios(self):
        self.write_record({"schema": 1, "public_defaults": {
            "root_password": "77915558", "qbittorrent_password": "77915558",
            "qbittorrent_username": "admin", "qbittorrent_download_dir": "/srv/downloads",
            "minimum_recommended_free_mib": 1024, "wifi_password": "77915558",
            "wifi_country": "US", "wifi_ssids": ["SBE1V1K-2G", "SBE1V1K-5G", "SBE1V1K-6G"],
        }})
        text = defaults_notes(self.artifacts, "no")
        self.assertIn("不含 WiFi 驱动", text)
        self.assertNotIn("SBE1V1K-6G", text)

    def test_unknown_device_record_does_not_invent_credentials(self):
        self.write_record({"schema": 1})
        text = defaults_notes(self.artifacts, "yes")
        self.assertIn("未附公开默认值说明", text)
        self.assertNotIn("77915558", text)


if __name__ == "__main__":
    unittest.main()
