#!/usr/bin/env python3
"""Backport ttyd's owned-libuv-loop fix into the reviewed 1.7.7 feed package.

The source archive is pinned by PKG_HASH; configure runs before package sources
are downloaded. Tests apply the real feed patches to that version's server.c.
A changed recipe or patch set requires review instead of a guessed backport.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

SOURCE_VERSION = "1.7.7"
SOURCE_HASH = "039dd995229377caee919898b7bd54484accec3bba49c118e2d5cd6ec51e3650"
RECIPE_HASH = "88320a3ff42b4ad17ec4c2ced77a3c6c1b15337eb2a16e0cf8530cec0ac6352f"
SYSLOG_PATCH_HASH = "736949ba86037b5801d58fe82ddc72c309f115babe9f7a9b16c252d966009a6e"
PATCH_NAME = "110-run-libuv-loop-directly.patch"
UPSTREAM = "https://github.com/tsl0922/ttyd/commit/fddd63815631223a794f3474869d5685362d5017"
FEED_COMMIT = "aac448d2694378962936c3f2b5cb5b45b68f489f"
PATCH = """From fddd63815631223a794f3474869d5685362d5017 Mon Sep 17 00:00:00 2001
From: Daeho Ro <40587651+daeho-ro@users.noreply.github.com>
Date: Sat, 31 Oct 2026 21:08:38 +0900
Subject: [PATCH] run the uv loop directly for libwebsockets 5.1

With libwebsockets 5.1, lws_service() can return after one libuv loop
iteration, allowing ttyd to enter shutdown just after it starts listening.
Run the loop owned by ttyd until its existing signal handler stops it.

Upstream: https://github.com/tsl0922/ttyd/pull/1589
OpenWrt issue: https://github.com/openwrt/packages/issues/31418

--- a/src/server.c
+++ b/src/server.c
@@ -610,7 +610,7 @@ int main(int argc, char **argv) {
     uv_signal_start(&signals[i], signal_cb, sig_nums[i]);
   }
 
-  lws_service(context, 0);
+  uv_run(server->loop, UV_RUN_DEFAULT);
 
   for (int i = 0; i < sig_count; i++) {
     uv_signal_stop(&signals[i]);
"""


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def recipe_release(text):
    releases = re.findall(r"^PKG_RELEASE:=(\d+)$", text, re.M)
    if len(releases) != 1 or int(releases[0]) < 1:
        raise ValueError("ttyd PKG_RELEASE changed; review the feed recipe")
    normalized = re.sub(r"^PKG_RELEASE:=\d+$", "PKG_RELEASE:=1", text, flags=re.M)
    if sha256(normalized) != RECIPE_HASH:
        raise ValueError("ttyd recipe/source changed; review version, hash and build instructions")
    return int(releases[0])


def patch_body(text):
    """Allow mail headers and rebased line numbers, never changed C context."""
    marker = "--- a/src/server.c\n"
    if text.count(marker) != 1:
        return None
    header, body = text.split(marker, 1)
    if re.search(r"^(--- |\+\+\+ |@@ |diff --git )", header, re.M):
        return None
    return re.sub(r"^@@ -\d+(,\d+)? \+\d+(,\d+)? @@",
                  r"@@ -LINE\1 +LINE\2 @@", marker + body, flags=re.M)


def existing_fix(package):
    patches = package / "patches"
    fixes = []
    for path in sorted(patches.iterdir()) if patches.exists() else []:
        if not path.is_file() or path.is_symlink() or path.suffix != ".patch":
            raise ValueError(f"Unknown ttyd patch entry: {path.name}")
        text = path.read_text(encoding="utf-8")
        if path.name == "100-log-to-syslog.patch" and sha256(text) == SYSLOG_PATCH_HASH:
            continue
        if path_body := patch_body(text):
            if path_body == patch_body(PATCH):
                fixes.append(path.name)
                continue
        raise ValueError(f"Unknown ttyd patch/context: {path.name}; review before backporting")
    if len(fixes) > 1:
        raise ValueError("Duplicate ttyd libuv loop patches; refusing to apply twice")
    return fixes[0] if fixes else None


def integrate_ttyd(source):
    source = Path(source)
    package = source / "feeds/packages/utils/ttyd"
    recipe = package / "Makefile"
    original = recipe.read_text(encoding="utf-8")
    release = recipe_release(original)
    present = existing_fix(package)
    # All drift checks complete before changing any build input.
    if present:
        action = "already-fixed"
        updated = original
        patch_path = package / "patches" / present
    else:
        action = "backported"
        updated = re.sub(r"^PKG_RELEASE:=\d+$", f"PKG_RELEASE:={release + 1}", original, flags=re.M)
        patch_path = package / "patches" / PATCH_NAME
        patch_path.parent.mkdir(parents=True, exist_ok=True)
        patch_path.write_text(PATCH, encoding="utf-8", newline="\n")
        recipe.write_text(updated, encoding="utf-8", newline="\n")
    record = {
        "schema": 1, "package": "ttyd", "action": action,
        "version": SOURCE_VERSION, "source_sha256": SOURCE_HASH,
        "reviewed_feed_commit": FEED_COMMIT, "upstream_commit": UPSTREAM,
        "package_release": recipe_release(updated),
        "recipe_sha256": sha256(updated),
        "patch": patch_path.name,
        "patch_sha256": sha256(patch_path.read_text(encoding="utf-8")),
    }
    output = source / "ci-build/ttyd-integration.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    record = integrate_ttyd(parser.parse_args().source.resolve())
    print(f"ttyd libuv loop: {record['action']} ({record['version']}-r{record['package_release']})")


if __name__ == "__main__":
    main()
