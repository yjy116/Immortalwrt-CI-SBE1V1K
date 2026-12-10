"""Verify SBE1V1K sysupgrade archive validation and capacity reporting."""

import hashlib
from pathlib import Path
import struct
import sys
import tarfile
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts"))
from firmware_layout import inspect_sysupgrade

DIRECTORY = "sysupgrade-askey_sbe1v1k"
BOARD = b"BOARD=askey_sbe1v1k\n"
MIB = 1024 * 1024


def fdt_blob(tree):
    strings = bytearray()
    offsets = {}

    def word(value):
        return struct.pack(">I", value)

    def padded(content):
        return content + bytes(-len(content) % 4)

    def encode_node(name, node):
        properties, children = node
        parts = [word(1), padded(name.encode() + b"\x00")]
        for key, value in properties.items():
            if key not in offsets:
                offsets[key] = len(strings)
                strings.extend(key.encode() + b"\x00")
            parts.extend((word(3), word(len(value)), word(offsets[key]), padded(value)))
        for child_name, child in children.items():
            parts.append(encode_node(child_name, child))
        parts.append(word(2))
        return b"".join(parts)

    structure = encode_node("", tree) + word(9)
    string_offset = 56 + len(structure)
    header = struct.pack(">10I", 0xD00DFEED, string_offset + len(strings),
                         56, string_offset, 40, 17, 16, 0, len(strings), len(structure))
    return header + bytes(16) + structure + strings


def kernel_fit(*, default=b"conf-1\x00", reference=b"linux-1\x00", properties=None,
               configuration=None, bad_hash=False, include_hash=True):
    payload = b"fixture kernel bytes"
    digest = hashlib.sha1(payload).digest()
    if bad_hash:
        digest = bytes(len(digest))
    kernel = {
        "data": payload, "type": b"kernel\x00", "os": b"linux\x00", "arch": b"arm64\x00",
    }
    if properties:
        kernel.update(properties)
    hashes = {"hash-1": ({"algo": b"sha1\x00", "value": digest}, {})} if include_hash else {}
    return fdt_blob((
        {"description": b"ARM64 test FIT\x00", "timestamp": bytes(4)},
        {
            "images": ({}, {
                "linux-1": (kernel, hashes),
            }),
            "configurations": ({"default": default}, {
                "conf-1": ({"kernel": reference, **(configuration or {})}, {}),
            }),
        },
    ))


def squashfs_header(used=96):
    header = bytearray(96)
    header[:4] = b"hsqs"
    struct.pack_into("<HHQ", header, 28, 4, 0, 0)
    struct.pack_into("<Q", header, 40, used)
    return bytes(header)


def write_archive(path, members, format=tarfile.USTAR_FORMAT):
    """Write real tar headers and leave gaps for large fixture payloads."""
    with path.open("wb") as archive:
        for name, kind, size, prefix in members:
            member = tarfile.TarInfo(name)
            member.type = kind
            member.size = size
            if kind == tarfile.SYMTYPE:
                member.linkname = f"{DIRECTORY}/root"
            archive.write(member.tobuf(format=format))
            archive.write(prefix)
            archive.seek((size + 511) // 512 * 512 - len(prefix), 1)
        archive.write(bytes(1024))
    return path


def standard_members(*, kernel_size=512, rootfs_size=96, control=None):
    if control is None:
        control = BOARD
    return [
        (DIRECTORY, tarfile.DIRTYPE, 0, b""),
        (f"{DIRECTORY}/CONTROL", tarfile.REGTYPE, len(control), control),
        (f"{DIRECTORY}/kernel", tarfile.REGTYPE, kernel_size, kernel_fit()),
        (f"{DIRECTORY}/root", tarfile.REGTYPE, rootfs_size, squashfs_header()),
    ]


def make_valid_sysupgrade(path, *, kernel_size=512, rootfs_size=96, control=None):
    return write_archive(path, standard_members(
        kernel_size=kernel_size, rootfs_size=rootfs_size, control=control
    ))


def append_fwtool_chunk(path, kind, payload):
    preceding = path.read_bytes() + payload
    crc = zlib.crc32(preceding) ^ 0xFFFFFFFF
    path.write_bytes(preceding + struct.pack(">4sIB3xI", b"FWx0", crc, kind, len(payload) + 16))


class FirmwareLayoutTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.image = Path(temporary.name) / "sysupgrade.bin"

    def test_reports_exact_byte_counts_and_layout_limits(self):
        for format in (tarfile.USTAR_FORMAT, tarfile.GNU_FORMAT):
            with self.subTest(format=format):
                write_archive(self.image, standard_members(), format)
                report = inspect_sysupgrade(self.image)
                self.assertEqual(report, {
                    "schema_version": 1,
                    "image": "sysupgrade.bin",
                    "device": "askey_sbe1v1k",
                    "kernel_bytes": 512,
                    "rootfs_bytes": 96,
                    "image_bytes": 4608,
                    "compatible_layouts": ["mainline", "large"],
                    "layouts": {
                        "mainline": {
                            "compatible": True, "reasons": [],
                            "kernel_limit_bytes": 7_340_032,
                            "rootfs_limit_bytes": 127_926_272,
                            "upload_limit_bytes": 135_266_304,
                        },
                        "large": {
                            "compatible": True, "reasons": [],
                            "kernel_limit_bytes": 33_554_432,
                            "rootfs_limit_bytes": 1_073_741_824,
                            "upload_limit_bytes": 1_073_741_824,
                        },
                    },
                })

    def test_board_is_required_and_matches_exactly_once(self):
        for control in (b"", b"BOARD=other_router\n", BOARD * 2,
                        b"BOARD=askey,sbe1v1k\n", b"BOARD=askey_sbe1v1k\r\n"):
            with self.subTest(control=control):
                make_valid_sysupgrade(self.image, control=control)
                with self.assertRaisesRegex(ValueError, "CONTROL.*BOARD"):
                    inspect_sysupgrade(self.image)

    def test_layout_marker_restricts_report(self):
        for layout, excluded in (("mainline", "large"), ("large", "mainline")):
            with self.subTest(layout=layout):
                control = BOARD + f"SBE1V1K_LAYOUT={layout}\n".encode()
                make_valid_sysupgrade(self.image, control=control)
                report = inspect_sysupgrade(self.image)
                self.assertEqual(report["compatible_layouts"], [layout])
                self.assertRegex(report["layouts"][excluded]["reasons"][0], "SBE1V1K_LAYOUT")

    def test_layout_marker_cannot_override_capacity(self):
        control = BOARD + b"SBE1V1K_LAYOUT=mainline\n"
        make_valid_sysupgrade(self.image, kernel_size=7 * MIB + 1, control=control)
        with self.assertRaisesRegex(ValueError, "mainline.*kernel.*large.*SBE1V1K_LAYOUT"):
            inspect_sysupgrade(self.image)

    def test_malformed_or_duplicate_layout_markers_fail(self):
        for marker in (b"SBE1V1K_LAYOUT=other\n", b"SBE1V1K_LAYOUT=\n",
                       b"SBE1V1K_LAYOUT =large\n", b"SBE1V1K_LAYOUT\n",
                       b"SBE1V1K_LAYOUT=mainline\nSBE1V1K_LAYOUT=large\n",
                       b"export SBE1V1K_LAYOUT=large\n"):
            with self.subTest(marker=marker):
                make_valid_sysupgrade(self.image, control=BOARD + marker)
                with self.assertRaisesRegex(ValueError, "CONTROL.*SBE1V1K_LAYOUT"):
                    inspect_sysupgrade(self.image)

    def test_missing_or_duplicate_members_fail(self):
        members = standard_members()
        for entries, error in (
            (members[1:], "expected.*sysupgrade-askey_sbe1v1k"),
            (members[:-1], "missing.*root"),
            (members[:2] + members[1:], "duplicate.*CONTROL"),
            (members + members[-1:], "duplicate.*root"),
        ):
            with self.subTest(error=error):
                write_archive(self.image, entries)
                with self.assertRaisesRegex(ValueError, error):
                    inspect_sysupgrade(self.image)

    def test_member_type_order_and_paths_are_exact(self):
        members = standard_members()
        for entries, error in (
            (members[:2] + [members[3], members[2]], "expected.*kernel"),
            (members[:2] + [(f"{DIRECTORY}/kernel", tarfile.SYMTYPE, 0, b"")] + members[3:],
             "kernel.*regular"),
            (members[:2] + [(f"./{DIRECTORY}/kernel", *members[2][1:])] + members[3:],
             "unexpected.*kernel"),
            (members[:2] + [(f"{DIRECTORY}/../{DIRECTORY}/kernel", *members[2][1:])] + members[3:],
             "unexpected.*kernel"),
            (members + [(f"{DIRECTORY}/dtb", tarfile.REGTYPE, 0, b"")],
             "unexpected.*dtb"),
        ):
            with self.subTest(error=error):
                write_archive(self.image, entries)
                with self.assertRaisesRegex(ValueError, error):
                    inspect_sysupgrade(self.image)

    def test_tar_requires_ustar_headers_and_valid_checksums(self):
        make_valid_sysupgrade(self.image)
        original = self.image.read_bytes()
        self.image.write_bytes(zlib.compress(original, wbits=31))
        with self.assertRaisesRegex(ValueError, "uncompressed USTAR"):
            inspect_sysupgrade(self.image)
        tampered = bytearray(original)
        tampered[512 + 100] = ord("1")
        self.image.write_bytes(tampered)
        with self.assertRaisesRegex(ValueError, "tar header.*checksum"):
            inspect_sysupgrade(self.image)

    def test_rejects_tar_numeric_fields_that_recovery_parses_differently(self):
        make_valid_sysupgrade(self.image)
        valid = self.image.read_bytes()
        for encoded_size in (b" " + b"0000001000\0", b"\x80" + (512).to_bytes(11, "big")):
            with self.subTest(encoded_size=encoded_size):
                header = bytearray(valid[1536:2048])
                header[124:136] = encoded_size
                header[148:156] = b" " * 8
                header[148:156] = f"{sum(header):06o}\0 ".encode()
                self.image.write_bytes(valid[:1536] + header + valid[2048:])
                with self.assertRaisesRegex(ValueError, "tar header.*octal size"):
                    inspect_sysupgrade(self.image)

    def test_requires_canonical_tar_directory_and_regular_links_are_empty(self):
        make_valid_sysupgrade(self.image)
        valid = self.image.read_bytes()
        for offset, field, new, diagnostic in (
            (0, len(DIRECTORY), b"\0", "directory.*slash"),
            (1536, 157, b"root\0", "link.*kernel|kernel.*link"),
        ):
            with self.subTest(diagnostic=diagnostic):
                header = bytearray(valid[offset:offset + 512])
                header[field:field + len(new)] = new
                header[148:156] = b" " * 8
                header[148:156] = f"{sum(header):06o}\0 ".encode()
                self.image.write_bytes(valid[:offset] + header + valid[offset + 512:])
                with self.assertRaisesRegex(ValueError, diagnostic):
                    inspect_sysupgrade(self.image)

    def test_truncated_payload_and_end_markers_fail(self):
        make_valid_sysupgrade(self.image)
        valid = self.image.read_bytes()
        self.image.write_bytes(valid[: 3072 + 95])
        with self.assertRaisesRegex(ValueError, "root.*truncated"):
            inspect_sysupgrade(self.image)
        self.image.write_bytes(valid[:-512])
        with self.assertRaisesRegex(ValueError, "tar end"):
            inspect_sysupgrade(self.image)

    def test_nonzero_member_padding_fails(self):
        make_valid_sysupgrade(self.image)
        with self.image.open("r+b") as archive:
            archive.seek(1024 + len(BOARD))
            archive.write(b"x")
        with self.assertRaisesRegex(ValueError, "CONTROL.*padding"):
            inspect_sysupgrade(self.image)

    def test_appended_fwtool_chunks_are_included_in_image_size(self):
        make_valid_sysupgrade(self.image)
        with self.image.open("ab") as archive:
            archive.write(bytes(512))
        append_fwtool_chunk(self.image, 1, bytes(8) + b'{"supported_devices":["askey,sbe1v1k"]}\n')
        append_fwtool_chunk(self.image, 0, b"signature")
        self.assertEqual(inspect_sysupgrade(self.image)["image_bytes"], self.image.stat().st_size)

    def test_bad_fwtool_checksum_fails(self):
        make_valid_sysupgrade(self.image)
        append_fwtool_chunk(self.image, 1, bytes(8) + b"metadata")
        with self.image.open("r+b") as archive:
            archive.seek(-12, 2)
            archive.write(bytes(4))
        with self.assertRaisesRegex(ValueError, "fwtool.*checksum"):
            inspect_sysupgrade(self.image)

    def test_invalid_trailer_and_hidden_tar_header_fail(self):
        make_valid_sysupgrade(self.image)
        original = self.image.read_bytes()
        for tail in (b"surprise", original[-2048:-1024]):
            with self.subTest(tail_size=len(tail)):
                self.image.write_bytes(original + tail)
                with self.assertRaisesRegex(ValueError, "trailing data|tar padding"):
                    inspect_sysupgrade(self.image)

    def write_kernel(self, kernel):
        members = standard_members()
        name, kind, _, _ = members[2]
        write_archive(self.image, members[:2] + [(name, kind, len(kernel), kernel)] + members[3:])

    def test_fit_magic_and_declared_fdt_size_are_checked(self):
        fit = kernel_fit()
        for bad_fit in (b"x" * 40, fit[:4] + struct.pack(">I", 39) + fit[8:],
                        fit[:4] + struct.pack(">I", len(fit) + 1) + fit[8:], fit[:8]):
            with self.subTest(fit_size=len(bad_fit)):
                self.write_kernel(bad_fit)
                with self.assertRaisesRegex(ValueError, "FIT.*(magic|size|header)"):
                    inspect_sysupgrade(self.image)

    def test_standalone_dtb_is_not_a_kernel_fit(self):
        self.write_kernel(fdt_blob(({"compatible": b"askey,sbe1v1k\0"}, {})))
        with self.assertRaisesRegex(ValueError, "FIT.*(/images|description)"):
            inspect_sysupgrade(self.image)

    def test_fit_default_resolves_to_arm64_linux_kernel(self):
        invalid_kernels = [
            (kernel_fit(default=b"unknown\0"), "default configuration"),
            (kernel_fit(reference=b"unknown\0"), "default configuration.*kernel"),
            (kernel_fit(properties={"type": b"flat_dt\0"}), "type=kernel"),
            (kernel_fit(properties={"os": b"u-boot\0"}), "os=linux"),
            (kernel_fit(properties={"arch": b"arm\0"}), "arch=arm64"),
        ]
        for fit, diagnostic in invalid_kernels:
            with self.subTest(diagnostic=diagnostic):
                self.write_kernel(fit)
                with self.assertRaisesRegex(ValueError, f"FIT.*{diagnostic}"):
                    inspect_sysupgrade(self.image)

    def test_fit_default_references_must_resolve_to_embedded_images(self):
        for properties in ({"fdt": b"missing\0"}, {"loadables": b"linux-1\0missing\0"}):
            with self.subTest(properties=properties):
                self.write_kernel(kernel_fit(configuration=properties))
                with self.assertRaisesRegex(ValueError, "FIT.*default configuration.*missing"):
                    inspect_sysupgrade(self.image)

    def test_fit_rejects_malformed_node_structure(self):
        fit = bytearray(kernel_fit())
        struct.pack_into(">I", fit, 64, 0xDEADBEEF)
        self.write_kernel(bytes(fit))
        with self.assertRaisesRegex(ValueError, "FIT.*(structure|token)"):
            inspect_sysupgrade(self.image)

    def test_fit_rejects_bad_kernel_hash(self):
        self.write_kernel(kernel_fit(bad_hash=True))
        with self.assertRaisesRegex(ValueError, "FIT.*hash.*mismatch"):
            inspect_sysupgrade(self.image)

    def test_fit_requires_each_image_to_have_a_hash(self):
        self.write_kernel(kernel_fit(include_hash=False))
        with self.assertRaisesRegex(ValueError, "FIT.*image.*no hash"):
            inspect_sysupgrade(self.image)

    def test_rejects_external_fit_data_for_recovery_readback(self):
        self.write_kernel(kernel_fit(properties={"data-offset": bytes(4), "data-size": bytes(4)}))
        with self.assertRaisesRegex(ValueError, "FIT.*external data"):
            inspect_sysupgrade(self.image)

    def test_squashfs_superblock_magic_and_declared_size_are_checked(self):
        members = standard_members()
        name, kind, size, _ = members[3]
        for header in (b"x" * 96, squashfs_header(95), squashfs_header(97), b"hsqs"):
            with self.subTest(header=header):
                member_size = len(header) if len(header) < 96 else size
                write_archive(self.image, members[:3] + [(name, kind, member_size, header)])
                with self.assertRaisesRegex(ValueError, "SquashFS.*(magic|size|superblock)"):
                    inspect_sysupgrade(self.image)

    def test_squashfs_superblock_uses_version_four_offsets(self):
        members = standard_members()
        name, kind, size, _ = members[3]
        header = bytearray(squashfs_header())
        struct.pack_into("<HH", header, 28, 3, 0)
        write_archive(self.image, members[:3] + [(name, kind, size, bytes(header))])
        with self.assertRaisesRegex(ValueError, "SquashFS.*version"):
            inspect_sysupgrade(self.image)

    def test_mainline_member_limits_are_independent_and_inclusive(self):
        for key, limit in (("kernel", 7 * MIB), ("rootfs", 122 * MIB)):
            with self.subTest(member=key):
                make_valid_sysupgrade(self.image, **{f"{key}_size": limit})
                self.assertEqual(inspect_sysupgrade(self.image)["compatible_layouts"], ["mainline", "large"])
                make_valid_sysupgrade(self.image, **{f"{key}_size": limit + 1})
                report = inspect_sysupgrade(self.image)
                self.assertEqual(report["compatible_layouts"], ["large"])
                self.assertRegex(report["layouts"]["mainline"]["reasons"][0], f"{key}.*{limit}")

    def test_mainline_total_upload_limit_includes_tar_overhead(self):
        make_valid_sysupgrade(self.image, kernel_size=7 * MIB, rootfs_size=122 * MIB - 3584)
        report = inspect_sysupgrade(self.image)
        self.assertEqual(report["image_bytes"], 129 * MIB)
        self.assertEqual(report["compatible_layouts"], ["mainline", "large"])

        make_valid_sysupgrade(self.image, kernel_size=7 * MIB, rootfs_size=122 * MIB)
        report = inspect_sysupgrade(self.image)
        self.assertEqual(report["compatible_layouts"], ["large"])
        self.assertEqual(len(report["layouts"]["mainline"]["reasons"]), 1)
        self.assertRegex(report["layouts"]["mainline"]["reasons"][0], "upload.*135266304")

    def test_large_kernel_limit_is_inclusive(self):
        make_valid_sysupgrade(self.image, kernel_size=32 * MIB)
        self.assertEqual(inspect_sysupgrade(self.image)["compatible_layouts"], ["large"])
        make_valid_sysupgrade(self.image, kernel_size=32 * MIB + 1)
        with self.assertRaisesRegex(ValueError, "large.*kernel.*33554432"):
            inspect_sysupgrade(self.image)

    def test_large_upload_limit_is_inclusive(self):
        cap = 1_073_741_824
        make_valid_sysupgrade(self.image, rootfs_size=cap - 4096)
        self.assertEqual(inspect_sysupgrade(self.image)["image_bytes"], cap)
        with self.image.open("ab") as archive:
            archive.write(bytes(512))
        with self.assertRaisesRegex(ValueError, "upload.*1073741824"):
            inspect_sysupgrade(self.image)


if __name__ == "__main__":
    unittest.main()
