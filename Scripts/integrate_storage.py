#!/usr/bin/env python3
"""Install and verify the SBE1V1K eMMC upgrade guard."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = Path("target/linux/qualcommbe/ipq95xx/base-files")
HELPER = Path("lib/upgrade/sbe1v1k.sh")
PLATFORM = Path("lib/upgrade/platform.sh")
CHECK = 'platform_check_image() {\n\tcase "$(board_name)" in\n'
CHECK_GUARDED = CHECK + '\taskey,sbe1v1k)\n\t\tsbe1v1k_preflight "$1"\n\t\t;;\n'
GROUP = '''\tarista,c-460|\\
\taskey,sbe1v1k)
\t\tCI_KERNPART="0:HLOS"
\t\tCI_ROOTPART="rootfs"
\t\tCI_DATAPART="rootfs_data"
\t\temmc_do_upgrade "$1"
\t\t;;
'''
SEPARATE = '''\taskey,sbe1v1k)
\t\tsbe1v1k_do_upgrade "$1" || exit 1
\t\t;;
''' + GROUP.replace("arista,c-460|\\\n\taskey,sbe1v1k)", "arista,c-460)")
# The JioRouter NAND additions leave the Askey eMMC routing unchanged.
AUDITED_PLATFORM_SHA256 = {
    "7c7f3f875b1a64514e4ff5da575920f3036965da27b4960ae537eec5c5e3d113",  # owrt blob 919e56b9
    "8a1bff54b7ea0b54cd587a372156143d27fa66586c097483657caef599002f99",  # owrt blob da185633
}


def patched_platform(original):
    """Only accept the audited branch shape, including on repeated integration."""
    upstream = original.replace(CHECK_GUARDED, CHECK).replace(SEPARATE, GROUP)
    if hashlib.sha256(upstream.encode()).hexdigest() not in AUDITED_PLATFORM_SHA256:
        raise ValueError("Unrecognized upstream ipq95xx platform.sh; review SBE1V1K upgrade routing")
    patched = upstream.replace(CHECK, CHECK_GUARDED).replace(GROUP, SEPARATE)
    if original not in (upstream, patched):
        raise ValueError("Incomplete SBE1V1K platform integration")
    return patched


def integrate(source: Path):
    base = source / BASE
    platform = base / PLATFORM
    helper = base / HELPER
    expected = (ROOT / "files" / HELPER).read_bytes()
    original = platform.read_bytes()
    patched = patched_platform(original.decode("utf-8")).encode("utf-8")
    if helper.exists() and helper.read_bytes() != expected:
        raise ValueError(f"Unexpected existing storage helper: {helper}")
    helper.write_bytes(expected)
    if original != patched:
        platform.write_bytes(patched)
    record = source / "ci-build/storage-integration.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    files = {name.as_posix(): hashlib.sha256((base / name).read_bytes()).hexdigest()
             for name in (PLATFORM, HELPER)}
    record.write_text(json.dumps({"schema": 1, "files": files}, indent=2) + "\n", encoding="utf-8")


def verify_packaged_scripts(rootfs, unsquashfs, files):
    for name, expected in files.items():
        extracted = subprocess.run([str(unsquashfs), "-cat", str(rootfs), name], capture_output=True)
        if extracted.returncode or hashlib.sha256(extracted.stdout).hexdigest() != expected:
            raise ValueError(f"Upgrade script missing or hash mismatch in {rootfs.name}: {name}")


def verify_storage(target: Path, record: Path, unsquashfs: Path):
    metadata = json.loads(record.read_text(encoding="utf-8"))
    names = {path.as_posix() for path in (PLATFORM, HELPER)}
    if metadata.get("schema") != 1 or set(metadata.get("files", {})) != names:
        raise ValueError("Invalid storage integration record")
    files = metadata["files"]
    factory = list(target.glob("*-squashfs-factory.bin"))
    upgrades = list(target.glob("*-squashfs-sysupgrade.bin"))
    if len(factory) != 1 or len(upgrades) != 1:
        raise ValueError("Expected one SBE1V1K factory rootfs and one sysupgrade")
    verify_packaged_scripts(factory[0], unsquashfs, files)
    with upgrades[0].open("rb") as image, tempfile.TemporaryDirectory() as temp:
        digest = hashlib.file_digest(image, "sha256").hexdigest()
        image.seek(0)
        root = Path(temp) / "sysupgrade-root.squashfs"
        with tarfile.open(fileobj=image, mode="r:") as archive:
            members = [m for m in archive if m.name == "sysupgrade-askey_sbe1v1k/root"]
            if len(members) != 1 or not members[0].isreg() or not 0 < members[0].size <= 1024**3:
                raise ValueError("Expected one bounded regular SBE1V1K sysupgrade root")
            with archive.extractfile(members[0]) as source, root.open("wb") as out:
                shutil.copyfileobj(source, out, length=1024**2)
        verify_packaged_scripts(root, unsquashfs, files)
    return {"schema": 1, "image": upgrades[0].name, "image_sha256": digest, "files": files}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    integrate(parser.parse_args().source.resolve())
