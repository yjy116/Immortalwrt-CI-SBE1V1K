"""Exercise config drift and firmware verification with isolated file fixtures."""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts"))
from collect_artifacts import IMAGE_SUFFIXES, REQUIRED_PACKAGES, WIRELESS_PACKAGES, verify_images
from configure import DEVICE_SYMBOL, parse_config, verify
from defaults import LAN_IP, apply_defaults
from install_feeds import selected_packages
from test_storage_pipeline import image_tar


class ConfigTests(unittest.TestCase):
    def test_feed_selection_excludes_custom_and_disabled_packages(self):
        manifest = {"sources": [{"packages": [{"name": "luci-theme-vantage"}]}]}
        config = "CONFIG_PACKAGE_luci=y\nCONFIG_PACKAGE_luci-theme-vantage=y\nCONFIG_PACKAGE_unused=n\n"
        self.assertEqual(selected_packages(config, manifest), {"luci"})

    def test_configs_request_only_the_expected_device(self):
        for mode in ("YES", "NO"):
            with self.subTest(mode=mode):
                config = parse_config((ROOT / f"Config/SBE1V1K-WIFI-{mode}.txt").read_text())
                verify(config, config)
                self.assertEqual(config[DEVICE_SYMBOL], "y")
                for package in WIRELESS_PACKAGES:
                    self.assertEqual(config[f"CONFIG_PACKAGE_{package}"], "y" if mode == "YES" else "n")

    def test_rejects_dropped_package(self):
        with self.assertRaisesRegex(ValueError, "requested y"):
            verify({"CONFIG_PACKAGE_luci": "y"}, {DEVICE_SYMBOL: "y"})

    def test_rejects_wireless_reenabled_by_dependency(self):
        with self.assertRaisesRegex(ValueError, "requested n"):
            verify({"CONFIG_PACKAGE_kmod-ath12k": "n"},
                   {DEVICE_SYMBOL: "y", "CONFIG_PACKAGE_kmod-ath12k": "y"})

    def test_rejects_second_device(self):
        with self.assertRaisesRegex(ValueError, "Expected exactly"):
            verify({}, {DEVICE_SYMBOL: "y", "CONFIG_TARGET_qualcommbe_ipq95xx_DEVICE_qcom_rdp433": "y"})

class DefaultsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.source = Path(self.temporary.name)
        self.generator = self.source / "package/base-files/files/bin/config_generate"
        self.luci = self.source / "feeds/luci/modules/luci-base/root/etc/config/luci"
        self.wireless = self.source / "package/network/config/wifi-scripts/files/lib/wifi/mac80211.uc"
        self.generator.parent.mkdir(parents=True)
        self.luci.parent.mkdir(parents=True)
        self.generator.write_text('lan) ipad=${ipaddr:-"192.168.1.1"} ;;\nhostname=\'OWRT\'\n')
        self.luci.write_text("option mediaurlbase '/luci-static/bootstrap'\n")
        self.wireless.parent.mkdir(parents=True)
        self.wireless.write_text((ROOT / "Tests/fixtures/mac80211-preset.uc").read_text(encoding="utf-8"), encoding="utf-8")

    def generated_sections(self, band, *, legacy=False):
        """Execute emitted object/template expressions, shared by ucode and JS.

        These tests exercise the actual patched expressions rather than a
        Python reimplementation. They do not emulate the whole ucode runtime.
        """
        node = shutil.which("node")
        self.assertIsNotNone(node, "Node is required to execute generated wireless expressions")
        source = self.wireless.read_text(encoding="utf-8")
        if legacy:
            match = re.search(r"print\(`(set \$\{s\}=wifi-device.*?)`\);", source, re.S)
            self.assertIsNotNone(match, "Expected legacy UCI batch generation")
            body = "return `" + match[1] + "`;"
        else:
            match = re.search(r"set_section\(name, 'wifi-device', \{.*?\n\s*\}\);\s*set_section\(iface, 'wifi-iface', \{.*?\n\s*\}\);", source, re.S)
            self.assertIsNotNone(match, "Expected adjacent radio/interface generation calls")
            body = match[0] + "\nreturn sections;"
        script = r"""
const input = JSON.parse(process.argv[1]);
const band_name = input.band, lower_band = band_name.toLowerCase();
const lc = value => value.toLowerCase(), uc = value => value.toUpperCase();
const name = 'radio7', iface = 'default_radio7', s = name, si = iface;
const id = input.legacy ? "phy='wl0'" : {phy:'wl0'}, radio = {index:2}, country = 'CA';
const num_global_macaddr = '';
const rband = {default_channel:149}, band = {default_channel:149};
const defaults = null, preset = null, ap_defaults = true, sae = lower_band === '6g';
const band_encryption = lower_band === '6g' ? 'owe' : 'none', encryption = band_encryption;
const needs_country = false, channel = 'auto', htmode = 'EHT320';
const auto_htmode = 'EHT320', channels = '1 5 9 13', ssids = {};
const sections = {};
const default_ssid = () => 'upstream-unwanted-ssid';
const set_section = (name, type, options) => {
  sections[type] = Object.fromEntries(Object.entries(options).filter(([,value]) => value != null));
};
const run = () => { BODY };
process.stdout.write(JSON.stringify(run()));
""".replace("BODY", body)
        result = subprocess.run([node, "-e", script, json.dumps({"band": band, "legacy": legacy})],
                                check=True, capture_output=True, text=True)
        generated = json.loads(result.stdout)
        if legacy:
            radio_options, iface_options = {}, {}
            for line in generated.splitlines():
                if not line.strip():
                    continue
                if line.strip() in ("set radio7=wifi-device", "set default_radio7=wifi-iface"):
                    continue
                match = re.fullmatch(r"set (radio7|default_radio7)\.([^=]+)='(.*)'", line.strip())
                self.assertIsNotNone(match, f"Unexpected generated UCI command: {line}")
                (radio_options if match[1] == 'radio7' else iface_options)[match[2]] = match[3]
            return {"wifi-device": radio_options, "wifi-iface": iface_options}
        return generated

    def assert_band_defaults(self, generated, band):
        radio, iface = generated["wifi-device"], generated["wifi-iface"]
        channel, width = {"2g": ("1", "EHT20"), "5g": ("36", "EHT80"), "6g": ("5", "EHT80")}[band]
        self.assertEqual(radio["country"], "US")
        self.assertEqual(radio["channel"], channel)
        self.assertEqual(radio["htmode"], width)
        self.assertNotIn("auto_htmode", radio)
        self.assertNotIn("channels", radio)
        self.assertEqual(iface["ssid"], "SBE1V1K-" + band.upper())
        self.assertEqual(iface["network"], "lan")
        self.assertEqual(iface["mode"], "ap")
        self.assertEqual(iface["key"], "77915558")
        self.assertEqual(iface["disabled"], "0")
        self.assertEqual(iface["encryption"], "sae+ccmp" if band == "6g" else "sae-mixed+ccmp")
        self.assertEqual(iface["ieee80211w"], "2" if band == "6g" else "1")
        self.assertEqual(iface["sae_pwe"], "1" if band == "6g" else "2")
        self.assertNotIn("mlo", iface)
        if band == "6g":
            self.assertEqual(radio["reg_power_type"], "0")

    def test_changes_only_generation_defaults(self):
        self.assertEqual(LAN_IP, "192.168.70.1")
        apply_defaults(self.source)
        self.assertIn('ipad=${ipaddr:-"192.168.70.1"}', self.generator.read_text())
        self.assertIn("hostname='SBE1V1K'", self.generator.read_text())
        self.assertIn("/luci-static/vantage", self.luci.read_text())
        self.assertFalse((self.source / "files/etc/uci-defaults").exists())

    def test_factory_preset_emits_enabled_encrypted_three_band_defaults(self):
        apply_defaults(self.source)
        for band in ("2g", "5g", "6g"):
            with self.subTest(band=band):
                self.assert_band_defaults(self.generated_sections(band.upper()), band)

    def test_uci_api_generator_keeps_detection_and_provisioning(self):
        original = (ROOT / "Tests/fixtures/mac80211-api.uc").read_text(encoding="utf-8")
        self.wireless.write_text(original, encoding="utf-8")
        apply_defaults(self.source)
        result = self.wireless.read_text(encoding="utf-8")
        self.assertEqual(result.split("set_section(name, 'wifi-device', {")[0],
                         original.split("set_section(name, 'wifi-device', {")[0])
        self.assertEqual(result.split("config[name] = {};")[1], original.split("config[name] = {};")[1])
        for band in ("2g", "5g", "6g"):
            with self.subTest(band=band):
                self.assert_band_defaults(self.generated_sections(band), band)

    def test_legacy_generator_emits_the_same_encrypted_band_defaults(self):
        self.wireless.write_text((ROOT / "Tests/fixtures/mac80211-legacy.uc").read_text(encoding="utf-8"), encoding="utf-8")
        apply_defaults(self.source)
        for band in ("2g", "5g", "6g"):
            with self.subTest(band=band):
                self.assert_band_defaults(self.generated_sections(band, legacy=True), band)

    def test_wireless_drift_preserves_all_original_files(self):
        generator, luci = self.generator.read_text(), self.luci.read_text()
        self.wireless.write_text("changed upstream\n")
        with self.assertRaisesRegex(ValueError, "Expected one upstream"):
            apply_defaults(self.source)
        self.assertEqual(self.generator.read_text(), generator)
        self.assertEqual(self.luci.read_text(), luci)

    def test_preset_generator_preserves_existing_radio_skip_and_commit(self):
        original = self.wireless.read_text(encoding="utf-8")
        apply_defaults(self.source)
        result = self.wireless.read_text(encoding="utf-8")
        generation = "set_section(name, 'wifi-device', {"
        self.assertEqual(result.split(generation)[0], original.split(generation)[0])
        self.assertEqual(result.split("config[name] = {};")[1], original.split("config[name] = {};")[1])
        self.assertIn("if (radio_exists(phy.path, macaddr, phy_name, radio.index))\n\t\t\t\tcontinue;", result)

    def test_auto_width_drift_fails_without_partial_writes(self):
        self.wireless.write_text(self.wireless.read_text().replace("htmode, auto_htmode, channels, country,", "htmode, new_auto_width, country,"))
        originals = [path.read_bytes() for path in (self.generator, self.luci, self.wireless)]
        with self.assertRaisesRegex(ValueError, "Expected one upstream"):
            apply_defaults(self.source)
        self.assertEqual([path.read_bytes() for path in (self.generator, self.luci, self.wireless)], originals)

    def test_network_mode_drift_fails_before_any_default_is_written(self):
        self.wireless.write_text(self.wireless.read_text().replace("network: 'lan', mode: 'ap'", "network: 'wan', mode: 'sta'"))
        originals = [path.read_bytes() for path in (self.generator, self.luci, self.wireless)]
        with self.assertRaisesRegex(ValueError, "Expected one upstream"):
            apply_defaults(self.source)
        self.assertEqual([path.read_bytes() for path in (self.generator, self.luci, self.wireless)], originals)

    def test_upstream_drift_fails_before_any_file_change(self):
        original = self.generator.read_text()
        self.luci.write_text("changed upstream\n")
        with self.assertRaisesRegex(ValueError, "Expected one upstream"):
            apply_defaults(self.source)
        self.assertEqual(self.generator.read_text(), original)


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.target = Path(self.temporary.name)
        self.images = []
        for suffix in IMAGE_SUFFIXES:
            name = f"immortalwrt-qualcommbe-ipq95xx-askey_sbe1v1k{suffix}"
            content = suffix.encode()
            (self.target / name).write_bytes(content)
            if 'sysupgrade' in suffix:
                image_tar(self.target / name)
                content = (self.target / name).read_bytes()
            self.images.append({"name": name, "sha256": hashlib.sha256(content).hexdigest()})
        self.write_profile()

    def write_profile(self):
        payload = {"profiles": {"askey_sbe1v1k": {"images": self.images}}}
        (self.target / "profiles.json").write_text(json.dumps(payload))

    def manifest(self, packages):
        (self.target / "firmware.manifest").write_text("\n".join(f"{name} - 1" for name in packages))

    def test_accepts_wifi_images_with_matching_hashes(self):
        self.manifest(REQUIRED_PACKAGES | WIRELESS_PACKAGES)
        verify_images(self.target, "yes")

    def test_accepts_wired_images_without_wireless_packages(self):
        self.manifest(REQUIRED_PACKAGES)
        verify_images(self.target, "no")

    def test_accepts_upstream_usb_driver_defaults_in_both_variants(self):
        for wifi in ("yes", "no"):
            with self.subTest(wifi=wifi):
                packages = REQUIRED_PACKAGES | {"automount", "kmod-usb3", "kmod-usb-storage"}
                self.manifest(packages | WIRELESS_PACKAGES if wifi == "yes" else packages)
                verify_images(self.target, wifi)

    def test_rejects_missing_recovery_image(self):
        self.images.pop(0)
        self.write_profile()
        with self.assertRaisesRegex(ValueError, "Expected one"):
            verify_images(self.target, "yes")

    def test_rejects_corrupt_firmware(self):
        (self.target / self.images[0]["name"]).write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            verify_images(self.target, "yes")

    def test_rejects_wireless_in_wired_manifest(self):
        self.manifest(REQUIRED_PACKAGES | WIRELESS_PACKAGES)
        with self.assertRaisesRegex(ValueError, "Wireless packages remain"):
            verify_images(self.target, "no")

    def test_rejects_vanilla_wireless_in_wired_manifest(self):
        self.manifest(REQUIRED_PACKAGES | {"ath12k-firmware-qcn9274"})
        with self.assertRaisesRegex(ValueError, "Wireless packages remain"):
            verify_images(self.target, "no")

    def test_rejects_missing_phy_firmware(self):
        self.manifest((REQUIRED_PACKAGES | WIRELESS_PACKAGES) - {"rtl826x-firmware"})
        with self.assertRaisesRegex(ValueError, "Missing device packages"):
            verify_images(self.target, "yes")

    def test_rejects_vanilla_firmware_instead_of_owrt_firmware(self):
        packages = REQUIRED_PACKAGES | WIRELESS_PACKAGES
        packages = (packages - {"ath12k-firmware-qcn9274-ddwrt"}) | {"ath12k-firmware-qcn9274"}
        self.manifest(packages)
        with self.assertRaisesRegex(ValueError, "ath12k-firmware-qcn9274-ddwrt"):
            verify_images(self.target, "yes")


if __name__ == "__main__":
    unittest.main()
