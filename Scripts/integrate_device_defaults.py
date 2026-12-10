#!/usr/bin/env python3
"""Render the approved first-boot defaults and record their exact provenance."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import re

from defaults import WIFI_COUNTRY, WIFI_KEY

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / 'Scripts/templates/device-defaults.sh.in'
RELATIVE = Path('etc/uci-defaults/99-sbe1v1k-device-defaults')
FIELDS = {'schema', 'root_password_hash', 'qbittorrent_username',
          'qbittorrent_password_pbkdf2', 'qbittorrent_download_dir',
          'anonymous_mount', 'minimum_recommended_free_mib', 'public_defaults'}


def validate(config):
    if set(config) != FIELDS or config.get('schema') != 1:
        raise ValueError('Unsupported device defaults schema or fields')
    password = config['root_password_hash']
    if not isinstance(password, str) or not re.fullmatch(
            r'\$6\$(?:rounds=[1-9][0-9]{3,8}\$)?[./0-9A-Za-z]{1,16}\$[./0-9A-Za-z]{86}', password):
        raise ValueError('Expected a SHA512crypt root password hash')
    encoded = config['qbittorrent_password_pbkdf2']
    try:
        salt, digest = encoded.split(':')
        decoded = [base64.b64decode(part, validate=True) for part in (salt, digest)]
        if [len(part) for part in decoded] != [16, 64]:
            raise ValueError('Wrong PBKDF2 salt or digest length')
    except (AttributeError, TypeError, ValueError) as error:
        raise ValueError('Expected a qBittorrent PBKDF2 salt and digest') from error
    if (config['qbittorrent_username'] != 'admin'
            or config['qbittorrent_download_dir'] != '/srv/downloads'
            or config['anonymous_mount'] is not False
            or type(config['minimum_recommended_free_mib']) is not int
            or config['minimum_recommended_free_mib'] < 1024):
        raise ValueError('Unexpected device defaults policy')
    public = config['public_defaults']
    expected = {
        'qbittorrent_username': config['qbittorrent_username'],
        'qbittorrent_download_dir': config['qbittorrent_download_dir'],
        'minimum_recommended_free_mib': config['minimum_recommended_free_mib'],
        'wifi_password': WIFI_KEY, 'wifi_country': WIFI_COUNTRY,
        'wifi_ssids': ['SBE1V1K-2G', 'SBE1V1K-5G', 'SBE1V1K-6G'],
    }
    if (not isinstance(public, dict) or set(public) != set(expected) | {'root_password', 'qbittorrent_password'}
            or any(public.get(key) != value for key, value in expected.items())
            or not isinstance(public.get('root_password'), str)
            or not re.fullmatch(r'[ -~]{8,63}', public['root_password'])
            or public.get('qbittorrent_password') != public['root_password']):
        raise ValueError('Public defaults must match the declared device and wireless policy')


def integrate(source, config_path=ROOT / 'Config/device-defaults.json'):
    source, config_path = Path(source), Path(config_path)
    raw_config = config_path.read_bytes()
    config = json.loads(raw_config)
    validate(config)
    raw_template = TEMPLATE.read_bytes()
    rendered = raw_template.decode('utf-8')
    for token, value in {
        '@@ROOT_PASSWORD_HASH@@': config['root_password_hash'],
        '@@QBT_PASSWORD_PBKDF2@@': config['qbittorrent_password_pbkdf2'],
    }.items():
        if rendered.count(token) != 1:
            raise ValueError(f'Expected exactly one template marker {token}')
        rendered = rendered.replace(token, value)
    if '@@' in rendered:
        raise ValueError('Unresolved device defaults marker')
    output = source / 'files' / RELATIVE
    record = source / 'ci-build/device-defaults.json'
    if output.exists() or output.is_symlink() or record.exists():
        raise ValueError('Device defaults output already exists')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(rendered, encoding='utf-8', newline='\n')
    output.chmod(0o755)
    metadata = {
        'schema': 1,
        'config_sha256': hashlib.sha256(raw_config).hexdigest(),
        'template_sha256': hashlib.sha256(raw_template).hexdigest(),
        'public_defaults': config['public_defaults'],
        'files': {RELATIVE.as_posix(): hashlib.sha256(output.read_bytes()).hexdigest()},
    }
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
    print('Installed SBE1V1K first-boot device defaults')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--config', type=Path, default=ROOT / 'Config/device-defaults.json')
    args = parser.parse_args()
    integrate(args.source.resolve(), args.config.resolve())


if __name__ == '__main__':
    main()
