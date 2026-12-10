"""Run first-boot defaults in real BusyBox ash with an isolated filesystem."""

import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Scripts'))
HELPER = ROOT / 'Scripts/integrate_device_defaults.py'
DESTINATION = Path('files/etc/uci-defaults/99-sbe1v1k-device-defaults')
CONFIG = {
    'schema': 1,
    'root_password_hash': '$6$rounds=10000$testsalt$' + 'a' * 86,
    'qbittorrent_username': 'admin',
    'qbittorrent_password_pbkdf2': base64.b64encode(b's' * 16).decode() + ':' + base64.b64encode(b'h' * 64).decode(),
    'qbittorrent_download_dir': '/srv/downloads',
    'anonymous_mount': False,
    'minimum_recommended_free_mib': 1024,
    'public_defaults': {
        'root_password': 'testpassword', 'qbittorrent_password': 'testpassword',
        'qbittorrent_username': 'admin', 'qbittorrent_download_dir': '/srv/downloads',
        'minimum_recommended_free_mib': 1024, 'wifi_password': '77915558',
        'wifi_country': 'US', 'wifi_ssids': ['SBE1V1K-2G', 'SBE1V1K-5G', 'SBE1V1K-6G'],
    },
}


def helper():
    spec = importlib.util.spec_from_file_location('integrate_device_defaults', HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config = self.root / 'device-defaults.json'
        self.config.write_text(json.dumps(CONFIG))
        self.source = self.root / 'source'

    def test_renders_hook_and_records_exact_sources(self):
        self.assertTrue(HELPER.is_file(), 'device-defaults integration helper is missing')
        helper().integrate(self.source, self.config)
        hook = self.source / DESTINATION
        self.assertTrue(hook.is_file())
        self.assertNotIn('@@', hook.read_text())
        record = json.loads((self.source / 'ci-build/device-defaults.json').read_text())
        self.assertEqual(record['schema'], 1)
        self.assertEqual(record['public_defaults'], CONFIG['public_defaults'])
        self.assertEqual(record['config_sha256'], hashlib.sha256(self.config.read_bytes()).hexdigest())
        self.assertEqual(record['files']['etc/uci-defaults/99-sbe1v1k-device-defaults'], hashlib.sha256(hook.read_bytes()).hexdigest())

    def test_invalid_hash_or_injected_value_fails_before_writing(self):
        for field, value in [('root_password_hash', "x'; touch /tmp/oops; '"),
                             ('qbittorrent_password_pbkdf2', 'bad'),
                             ('qbittorrent_download_dir', '/tmp/elsewhere'),
                             ('anonymous_mount', True), ('qbittorrent_username', 'other')]:
            with self.subTest(field=field):
                self.config.write_text(json.dumps({**CONFIG, field: value}))
                with self.assertRaises(ValueError):
                    helper().integrate(self.source, self.config)
                self.assertFalse(self.source.exists())

    def test_existing_output_is_not_silently_overwritten(self):
        helper().integrate(self.source, self.config)
        target = self.source / DESTINATION
        target.write_text('local edit\n')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            helper().integrate(self.source, self.config)
        self.assertEqual(target.read_text(), 'local edit\n')


class FirstBootTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.busybox = os.environ.get('SBE_TEST_BUSYBOX') or shutil.which('busybox')
        if not self.busybox:
            self.fail('BusyBox is required for first-boot defaults tests')
        self.config = self.root / 'device-defaults.json'
        self.config.write_text(json.dumps(CONFIG))
        self.source = self.root / 'source'
        helper().integrate(self.source, self.config)
        self.fs = self.root / 'fs'
        for directory in ('etc/config', 'tmp/sysinfo', 'usr/bin'):
            (self.fs / directory).mkdir(parents=True)
        (self.fs / 'tmp/sysinfo/board_name').write_text('askey,sbe1v1k\n')
        self.shadow = self.fs / 'etc/shadow'
        self.original_shadow = 'root::0:0:99999:7:::\ndaemon:*:1:2:3:4:5:6:7\n'
        self.shadow.write_text(self.original_shadow)
        (self.fs / 'etc/config/fstab').write_text('config global\n')
        (self.fs / 'etc/config/qbittorrent').write_text('config qbittorrent config\n')
        binary = self.fs / 'usr/bin/qbittorrent-nox'
        binary.write_text('#!/bin/sh\n')
        binary.chmod(0o755)
        self.profile = self.fs / 'etc/qbittorrent/qBittorrent/config/qBittorrent.conf'
        self.log = self.root / 'commands.log'
        self.script = self.root / 'hook.sh'
        self.script.write_text((self.source / DESTINATION).read_text().replace("ROOT=''", "ROOT='" + self.fs.as_posix() + "'"), newline='\n')

    def run_hook(self, *, failure='', custom_profile=''):
        # UCI and ownership are external boundaries; file contents, awk, temp
        # creation, compare, rename and permissions run in actual BusyBox ash.
        harness = r'''
uci() {
    printf 'uci %s\n' "$*" >> "$COMMAND_LOG"
    while [ "$#" -gt 0 ]; do
        case "$1" in -q) shift;; -c|-t) shift 2;; *) break;; esac
    done
    [ "$FAILURE" != uci ] || return 1
    case "$FAILURE:$1:$2" in
        uci_second:set:qbittorrent.config.port=8080|uci_commit:commit:qbittorrent) return 1;;
    esac
    case "$1:$2" in
        get:fstab.@global\[0\]) echo global;;
        get:qbittorrent.config.profile_dir) [ -n "$CUSTOM_PROFILE" ] && printf '%s\n' "$CUSTOM_PROFILE" || return 1;;
        get:qbittorrent.config) echo qbittorrent;;
    esac
    return 0
}
chown() { printf 'chown %s\n' "$*" >> "$COMMAND_LOG"; [ "$FAILURE" != chown ]; }
chmod() { printf 'chmod %s\n' "$*" >> "$COMMAND_LOG"; [ "$FAILURE" != chmod ] && "$BUSYBOX" chmod "$@"; }
awk() { [ "$FAILURE" != empty_awk ] || return 0; [ "$FAILURE" != awk ] && "$BUSYBOX" awk "$@"; }
mktemp() { [ "$FAILURE" != mktemp ] && "$BUSYBOX" mktemp "$@"; }
cmp() {
    if [ "$FAILURE" = concurrent ]; then printf 'root:changed-by-user:0:0:99999:7:::\ndaemon:*:1:2:3:4:5:6:7\n' > "$SHADOW"; fi
    [ "$FAILURE" != cmp ] && "$BUSYBOX" cmp "$@"
}
. "$HOOK"
'''
        environment = {**os.environ, 'BUSYBOX': self.busybox, 'COMMAND_LOG': str(self.log),
                       'HOOK': self.script.as_posix(), 'SHADOW': self.shadow.as_posix(),
                       'FAILURE': failure, 'CUSTOM_PROFILE': custom_profile}
        return subprocess.run([self.busybox, 'ash', '-c', harness], env=environment, text=True, capture_output=True)

    def test_new_device_sets_only_root_password_and_initializes_qbt(self):
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.shadow.read_text(), self.original_shadow.replace('root::', 'root:' + CONFIG['root_password_hash'] + ':', 1))
        profile = self.profile.read_text()
        for expected in ('Session\\DefaultSavePath=/srv/downloads', 'Session\\TempPath=/srv/downloads/.incomplete',
                         'Session\\TempPathEnabled=true', 'Session\\Preallocation=false',
                         'Session\\QueueingSystemEnabled=true', 'Session\\MaxActiveDownloads=1',
                         'Session\\MaxActiveUploads=1', 'Session\\MaxActiveTorrents=2',
                         'Session\\MaxConnections=100', 'Session\\MaxConnectionsPerTorrent=40',
                         'WebUI\\Username=admin', 'WebUI\\Password_PBKDF2="@ByteArray(' + CONFIG['qbittorrent_password_pbkdf2'] + ')"',
                         'WebUI\\AuthSubnetWhitelistEnabled=false', 'WebUI\\CSRFProtection=true',
                         'WebUI\\ClickjackingProtection=true', 'WebUI\\UseUPnP=false'):
            self.assertIn(expected, profile)
        self.assertTrue((self.fs / 'srv/downloads/.incomplete').is_dir())
        log = self.log.read_text()
        for expected in ('anon_mount=0', 'auto_mount=1', 'qbittorrent.config.enabled=1',
                         'qbittorrent.config.port=8080', 'qbittorrent.config.profile_dir=/etc/qbittorrent', 'chmod 600', 'chmod 750', 'chown 0:0'):
            self.assertIn(expected, log)
        self.assertNotIn('firewall', log)
        self.assertNotIn('restart', log)

    def test_second_run_preserves_user_profile_and_password(self):
        self.assertEqual(self.run_hook().returncode, 0)
        self.profile.write_text('user custom profile\n')
        self.shadow.write_text(self.original_shadow.replace('root::', 'root:custom-hash:'))
        self.log.write_text('')
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.profile.read_text(), 'user custom profile\n')
        self.assertIn('root:custom-hash:', self.shadow.read_text())
        self.assertNotIn('set qbittorrent', self.log.read_text())

    def test_locked_root_password_is_preserved(self):
        for password in ('!', '*', '!$6$locked'):
            with self.subTest(password=password):
                original = self.original_shadow.replace('root::', 'root:' + password + ':')
                self.shadow.write_text(original)
                self.assertEqual(self.run_hook().returncode, 0)
                self.assertEqual(self.shadow.read_text(), original)

    def test_other_board_does_not_change_any_files(self):
        (self.fs / 'tmp/sysinfo/board_name').write_text('different,board\n')
        self.assertEqual(self.run_hook().returncode, 0)
        self.assertEqual(self.shadow.read_text(), self.original_shadow)
        self.assertFalse(self.profile.exists())
        self.assertFalse(self.log.exists())

    def test_failures_leave_original_shadow_and_no_qbt_profile(self):
        for failure in ('awk', 'empty_awk', 'mktemp', 'chmod', 'chown', 'cmp'):
            with self.subTest(failure=failure):
                result = self.run_hook(failure=failure)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.shadow.read_text(), self.original_shadow)
                self.assertFalse(self.profile.exists())
                self.assertEqual(list((self.fs / 'etc').glob('.shadow.sbe1v1k.*')), [])

    def test_malformed_shadow_is_rejected_without_changes(self):
        for original in ('daemon:*:1:2:3:4:5:6:7\n', self.original_shadow + 'root::0:0:99999:7:::\n', 'root::0:0:99999\n'):
            with self.subTest(original=original):
                self.shadow.write_text(original)
                self.assertNotEqual(self.run_hook().returncode, 0)
                self.assertEqual(self.shadow.read_text(), original)

    def test_custom_profile_directory_and_user_choice_are_preserved(self):
        self.assertEqual(self.run_hook(custom_profile='/mnt/existing/qbt').returncode, 0)
        self.assertFalse(self.profile.exists())
        self.assertNotIn('set qbittorrent', self.log.read_text())

    def test_uci_failure_discards_new_profile_and_retries_cleanly(self):
        for failure in ('uci_second', 'uci_commit'):
            with self.subTest(failure=failure):
                self.assertNotEqual(self.run_hook(failure=failure).returncode, 0)
                self.assertFalse(self.profile.exists())
                self.assertEqual(list((self.fs / 'tmp').glob('.sbe1v1k-uci.*')), [])
                self.assertEqual(self.run_hook().returncode, 0)
                self.assertTrue(self.profile.is_file())
                self.profile.unlink()
        for line in self.log.read_text().splitlines():
            if line.startswith('uci '):
                self.assertIn(' -t ', line)

    def test_concurrent_password_edit_is_not_overwritten(self):
        self.assertNotEqual(self.run_hook(failure='concurrent').returncode, 0)
        self.assertEqual(self.shadow.read_text(), self.original_shadow.replace('root::', 'root:changed-by-user:'))
        self.assertFalse(self.profile.exists())

    def test_shadow_symlink_is_not_followed(self):
        target = self.root / 'external-shadow'
        target.write_text(self.original_shadow)
        self.shadow.unlink()
        try:
            self.shadow.symlink_to(target)
        except OSError as error:
            self.skipTest(f'Symlink privileges unavailable: {error}')
        self.assertNotEqual(self.run_hook().returncode, 0)
        self.assertEqual(target.read_text(), self.original_shadow)

    def test_missing_qbt_binary_is_not_configured(self):
        (self.fs / 'usr/bin/qbittorrent-nox').unlink()
        self.assertEqual(self.run_hook().returncode, 0)
        self.assertFalse(self.profile.exists())
        self.assertNotIn('set qbittorrent', self.log.read_text())

    def test_pending_user_uci_changes_are_not_committed(self):
        pending = self.fs / 'tmp/.uci'
        pending.mkdir()
        for package in ('fstab', 'qbittorrent'):
            (pending / package).write_text('user pending change\n')
        self.assertEqual(self.run_hook().returncode, 0)
        self.assertFalse(self.profile.exists())
        self.assertFalse(self.log.exists() and 'uci ' in self.log.read_text())
        self.assertEqual((pending / 'qbittorrent').read_text(), 'user pending change\n')


if __name__ == '__main__':
    unittest.main()
