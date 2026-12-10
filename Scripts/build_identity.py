#!/usr/bin/env python3
"""Append one shared CI wall-clock build label to LuCI's firmware version row.

Run ``timestamp`` once in the matrix-selection job, then pass that same value to
``apply`` for every variant. SOURCE_DATE_EPOCH remains source provenance and is
neither read nor changed. Source revision, release files and kernel are untouched.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

VIEW_PATH = Path("feeds/luci/modules/luci-mod-status/htdocs/luci-static/resources/view/status/include/10_system.js")
RECORD_PATH = Path("ci-build/build-identity.json")
TIMEZONE = "Asia/Shanghai"
MARKER = " /* SBE1V1K_BUILD_IDENTITY */"
FIRMWARE_ROW = re.compile(
    r"(?m)^([ \t]*_\('Firmware Version'\),[^\r\n]*?)"
    r"(\(luciversion \|\| ''\))([ \t]*,[ \t]*\r?)$"
)
REFERENCE_URL = "https://github.com/yjy116/Immortalwrt-CI-CR1000A-OWRT/blob/06a185556de350909ef7736bd726fc12bf402d7f/Scripts/Settings.sh#L12"
REFERENCE_BLOB = "763096547b560cbd1c4dbbfe0c13cc08838684a5"


def sha256(content):
    return hashlib.sha256(content).hexdigest()


def current_timestamp():
    """Capture actual invocation time, independent of source reproducibility time."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def build_identity(timestamp, wifi, builder="yjy116"):
    if not isinstance(timestamp, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})", timestamp):
        raise ValueError("Build timestamp must be ISO 8601 with seconds and an explicit timezone")
    if wifi not in {"yes", "no"}:
        raise ValueError("Expected WiFi variant yes or no")
    if not isinstance(builder, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", builder):
        raise ValueError("Invalid build label owner")
    instant = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(timezone.utc)
    local = instant.astimezone(ZoneInfo(TIMEZONE))
    return {
        "schema": 1,
        "builder": builder,
        "build_timestamp": instant.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "build_time": local.isoformat(timespec="seconds"),
        "timezone": TIMEZONE,
        "display_tag": f"{builder}-{local.strftime('%y.%m.%d-%H.%M.%S')}",
        "wifi": wifi,
        "timestamp_semantics": "Shared CI build invocation wall clock; not SOURCE_DATE_EPOCH or source commit time",
    }


def local_path(source, relative):
    path = source / relative
    if not path.resolve().is_relative_to(source):
        raise ValueError(f"Build identity path escapes source checkout: {relative}")
    return path


def patch_view(text, display_tag):
    if MARKER in text:
        raise ValueError("View already contains a build identity without matching provenance")
    matches = list(FIRMWARE_ROW.finditer(text))
    if len(matches) != 1:
        raise ValueError("Expected exactly one upstream Firmware Version row ending in (luciversion || '')")
    expression_end = matches[0].end(2)
    suffix = MARKER + " + " + json.dumps(" / " + display_tag)
    return text[:expression_end] + suffix + text[expression_end:]


def apply_build_identity(source, timestamp, wifi, builder="yjy116"):
    identity = build_identity(timestamp, wifi, builder)
    source = Path(source).resolve(strict=True)
    view = local_path(source, VIEW_PATH)
    record_path = local_path(source, RECORD_PATH)
    original = view.read_bytes()
    if record_path.exists():
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if any(record.get(key) != value for key, value in identity.items()):
            raise ValueError("Source checkout already has a different build identity; use a clean checkout")
        if record.get("patched_sha256") != sha256(original):
            raise ValueError("Previously patched LuCI view changed after build identity injection")
        if record.get("script_sha256") != sha256(Path(__file__).read_bytes()):
            raise ValueError("Build identity script changed; use a clean checkout")
        return record
    text = original.decode("utf-8")
    patched = patch_view(text, identity["display_tag"]).encode("utf-8")
    provenance = local_path(source, Path("ci-source.json"))
    source_provenance = json.loads(provenance.read_text(encoding="utf-8")) if provenance.exists() else None
    record = {
        **identity,
        "view_path": VIEW_PATH.as_posix(),
        "original_sha256": sha256(original),
        "patched_sha256": sha256(patched),
        "script_sha256": sha256(Path(__file__).read_bytes()),
        "source_provenance": source_provenance,
        "reference_url": REFERENCE_URL,
        "reference_settings_blob_sha": REFERENCE_BLOB,
        "preserved_fields": ["firmware source description and revision", "LuCI branch and revision", "kernel version"],
    }
    serialized = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
    record_path.parent.mkdir(parents=True, exist_ok=True)
    view.write_bytes(patched)
    record_path.write_text(serialized, encoding="utf-8", newline="\n")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("timestamp", help="Capture once before starting the build matrix")
    apply = commands.add_parser("apply", help="Append the shared timestamp to the actual LuCI firmware row")
    apply.add_argument("--source", required=True, type=Path)
    apply.add_argument("--timestamp", required=True)
    apply.add_argument("--wifi", required=True, choices=["yes", "no"])
    apply.add_argument("--builder", default="yjy116")
    args = parser.parse_args()
    if args.command == "timestamp":
        print(current_timestamp())
    else:
        record = apply_build_identity(args.source, args.timestamp, args.wifi, args.builder)
        print(f"LuCI firmware build label: {record['display_tag']} (WiFi-{args.wifi})")


if __name__ == "__main__":
    main()
