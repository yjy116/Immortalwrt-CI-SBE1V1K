"""Inspect the structure and partition capacity of an SBE1V1K sysupgrade image."""

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
import struct
import tarfile
import zlib

DEVICE = "askey_sbe1v1k"
MIB = 1024 * 1024
MAX_UPLOAD = 1024 * MIB
PARTITION_LIMITS = {
    "mainline": (7 * MIB, 122 * MIB),
    "large": (32 * MIB, 1024 * MIB),
}
DIRECTORY = f"sysupgrade-{DEVICE}"
MEMBERS = (DIRECTORY, f"{DIRECTORY}/CONTROL", f"{DIRECTORY}/kernel", f"{DIRECTORY}/root")
CONTROL_LIMIT = 4096
TAR_BLOCK = 512
ZERO_BLOCK = bytes(TAR_BLOCK)
USTAR_HEADERS = (b"ustar\x0000", b"ustar  \x00")
FWTOOL_FOOTER = struct.Struct(">4sIB3sI")
CHUNK_SIZE = 1024 * 1024
FDT_BEGIN_NODE, FDT_END_NODE, FDT_PROP, FDT_NOP, FDT_END = 1, 2, 3, 4, 9
FDT_HEADER = struct.Struct(">10I")
FDT_RESERVE_ENTRY = struct.Struct(">QQ")
UBOOT_HASHES = {b"sha1", b"sha256", b"sha384", b"sha512"}


@dataclass
class _FitNode:
    properties: dict[bytes, memoryview] = field(default_factory=dict)
    children: dict[bytes, "_FitNode"] = field(default_factory=dict)


def _tar_octal(raw, label, offset):
    if re.fullmatch(rb"[0-7]+[ \x00]*", raw) is None:
        raise ValueError(f"invalid tar header at byte {offset}: expected octal {label}")
    return int(raw.rstrip(b" \x00"), 8)


def _tar_header(header, offset):
    if len(header) != TAR_BLOCK or header[257:265] not in USTAR_HEADERS:
        raise ValueError(f"expected an uncompressed USTAR tar header at byte {offset}")
    checksum = _tar_octal(header[148:156], "checksum", offset)
    if checksum != sum(header[:148]) + 8 * ord(" ") + sum(header[156:]):
        raise ValueError(f"invalid tar header checksum at byte {offset}")
    size = _tar_octal(header[124:136], "size", offset)

    raw_name = header[:100].rstrip(b"\x00")
    if b"\x00" in raw_name or any(header[345:500]):
        raise ValueError(f"unexpected noncanonical tar member path at byte {offset}")
    try:
        name = raw_name.decode("ascii")
    except UnicodeError as error:
        raise ValueError(f"invalid tar header name at byte {offset}") from error

    kind = header[156:157]
    if kind == tarfile.DIRTYPE:
        if not name.endswith("/"):
            raise ValueError(f"tar directory {name!r} is missing a trailing slash")
        name = name.removesuffix("/")
    if kind in (tarfile.DIRTYPE, tarfile.REGTYPE, tarfile.AREGTYPE) and any(header[157:257]):
        raise ValueError(f"tar member {name} must have an empty link name")
    return name, kind, size


def _control_layout(stream, size):
    if size > CONTROL_LIMIT:
        raise ValueError(f"CONTROL exceeds {CONTROL_LIMIT} bytes")
    values = {}
    for line in stream.read(size).removesuffix(b"\n").split(b"\n"):
        key, separator, value = line.partition(b"=")
        if not separator or key not in (b"BOARD", b"SBE1V1K_LAYOUT"):
            raise ValueError(f"CONTROL expected BOARD or SBE1V1K_LAYOUT assignment, got {line!r}")
        if key in values:
            raise ValueError(f"CONTROL contains duplicate {key.decode('ascii')}")
        values[key] = value

    if values.get(b"BOARD") != DEVICE.encode("ascii"):
        raise ValueError(f"CONTROL BOARD must be {DEVICE}; got {values.get(b'BOARD')!r}")
    layout = values.get(b"SBE1V1K_LAYOUT")
    if layout is None:
        return None
    if layout not in (b"mainline", b"large"):
        raise ValueError(f"CONTROL SBE1V1K_LAYOUT must be mainline or large; got {layout!r}")
    return layout.decode("ascii")


def _fit_string(blob, start, limit):
    end = blob.find(b"\x00", start, limit)
    if end < 0:
        raise ValueError("kernel FIT has an unterminated structure string")
    return blob[start:end], end + 1


def _fit_tree(blob, start, end, strings, strings_end):
    view = memoryview(blob)
    stack = []
    root = None
    cursor = start
    while cursor + 4 <= end:
        token = struct.unpack_from(">I", blob, cursor)[0]
        cursor += 4
        if token == FDT_BEGIN_NODE:
            name, following = _fit_string(blob, cursor, end)
            cursor = (following + 3) & ~3
            node = _FitNode()
            if stack:
                parent = stack[-1]
                if not name or b"/" in name or name in parent.children:
                    raise ValueError(f"kernel FIT has an invalid or duplicate node {name!r}")
                parent.children[name] = node
            elif root is None and not name:
                root = node
            else:
                raise ValueError("kernel FIT structure must contain a single unnamed root")
            stack.append(node)
        elif token == FDT_PROP and stack and cursor + 8 <= end:
            length, name_offset = struct.unpack_from(">II", blob, cursor)
            value_start = cursor + 8
            cursor = (value_start + length + 3) & ~3
            prop = stack[-1]
            if cursor > end or strings + name_offset >= strings_end or prop.children:
                raise ValueError("kernel FIT has invalid property bounds or ordering")
            name, _ = _fit_string(blob, strings + name_offset, strings_end)
            if not name or name in prop.properties:
                raise ValueError(f"kernel FIT has an invalid or duplicate property {name!r}")
            prop.properties[name] = view[value_start:value_start + length]
        elif token == FDT_END_NODE and stack:
            stack.pop()
        elif token == FDT_END and root is not None and not stack and cursor == end:
            return root
        elif token != FDT_NOP:
            raise ValueError(f"kernel FIT has an invalid structure token {token:#x}")
    raise ValueError("kernel FIT structure is truncated or missing its end token")


def _fit_property_string(node, key):
    raw = node.properties.get(key)
    if raw is None:
        return None
    value = bytes(raw)
    if not value or value[-1:] != b"\x00" or b"\x00" in value[:-1]:
        raise ValueError(f"kernel FIT property {key!r} must be a single string")
    return value[:-1]


def _verify_fit_image(name, node):
    if node.properties.keys() & {b"data-position", b"data-offset", b"data-size"}:
        raise ValueError(f"kernel FIT image {name!r} uses external data outside recovery readback")
    payload = node.properties.get(b"data")
    if not payload:
        raise ValueError(f"kernel FIT image {name!r} has no embedded data")
    checks = [child for name, child in node.children.items() if name.startswith(b"hash")]
    if not checks:
        raise ValueError(f"kernel FIT image {name!r} has no hash nodes")
    for check in checks:
        algorithm = _fit_property_string(check, b"algo")
        if algorithm == b"crc32":
            digest = struct.pack(">I", zlib.crc32(payload))
        elif algorithm in UBOOT_HASHES:
            digest = hashlib.new(algorithm.decode("ascii"), payload).digest()
        else:
            raise ValueError(f"kernel FIT image {name!r} uses unsupported hash {algorithm!r}")
        if digest != check.properties.get(b"value"):
            raise ValueError(f"kernel FIT image {name!r} hash {algorithm!r} mismatch")


def _check_fit(stream, size):
    header = stream.read(min(size, FDT_HEADER.size))
    if len(header) != FDT_HEADER.size:
        raise ValueError("kernel FIT header is truncated")
    (magic, total, structure, strings, reservations, version, last_compatible,
     _, strings_size, structure_size) = FDT_HEADER.unpack(header)
    if magic != 0xD00DFEED:
        raise ValueError("kernel FIT magic does not match an FDT image")
    if not FDT_HEADER.size <= total <= size:
        raise ValueError(f"kernel FIT declared size {total} is outside member size {size}")

    # An oversized member already fails each layout. Bound FIT data reads to
    # the largest supported kernel partition.
    if size > PARTITION_LIMITS["large"][0]:
        return

    structure_end = structure + structure_size
    strings_end = strings + strings_size
    if (not FDT_HEADER.size <= reservations < structure < structure_end <= strings <= strings_end <= total
            or reservations % 8 or structure % 4 or structure_end % 4
            or version < 17 or last_compatible > 17):
        raise ValueError("kernel FIT header has invalid FDT version or block bounds")
    stream.seek(-FDT_HEADER.size, 1)
    blob = stream.read(total)
    if len(blob) != total:
        raise ValueError("kernel FIT payload is truncated")

    for offset in range(reservations, structure - FDT_RESERVE_ENTRY.size + 1, FDT_RESERVE_ENTRY.size):
        if FDT_RESERVE_ENTRY.unpack_from(blob, offset) == (0, 0):
            break
    else:
        raise ValueError("kernel FIT memory reservation block has no terminator")
    root = _fit_tree(blob, structure, structure_end, strings, strings_end)

    if not _fit_property_string(root, b"description"):
        raise ValueError("kernel FIT has no root description")
    images = root.children.get(b"images")
    if not images or not images.children:
        raise ValueError("kernel FIT has no /images payloads")
    configurations = root.children.get(b"configurations")
    default = _fit_property_string(configurations, b"default") if configurations else None
    if not default or default not in configurations.children:
        raise ValueError("kernel FIT has no usable default configuration")
    config = configurations.children[default]
    kernel_name = _fit_property_string(config, b"kernel")
    if not kernel_name or kernel_name not in images.children:
        raise ValueError("kernel FIT default configuration has no matching kernel image")
    kernel = images.children[kernel_name]
    for prop, expected in ((b"type", b"kernel"), (b"os", b"linux"), (b"arch", b"arm64")):
        if _fit_property_string(kernel, prop) != expected:
            raise ValueError("kernel FIT default configuration must select type=kernel, os=linux, arch=arm64")
    for prop in (b"fdt", b"ramdisk", b"loadables"):
        value = config.properties.get(prop)
        if value is None:
            continue
        references = bytes(value).split(b"\x00")
        if references[-1] or len(references) < 2:
            raise ValueError(f"kernel FIT default configuration has an invalid {prop!r} list")
        for reference in references[:-1]:
            if reference not in images.children:
                raise ValueError(f"kernel FIT default configuration references missing image {reference!r}")
    for name, image in images.children.items():
        _verify_fit_image(name, image)


def _check_squashfs(stream, size):
    header = stream.read(min(size, 96))
    if len(header) != 96:
        raise ValueError("root SquashFS superblock is truncated")
    if header[:4] != b"hsqs":
        raise ValueError("root SquashFS magic is invalid")
    major, minor = struct.unpack_from("<HH", header, 28)
    if (major, minor) != (4, 0):
        raise ValueError(f"root SquashFS version {major}.{minor} is unsupported")
    used = struct.unpack_from("<Q", header, 40)[0]
    if not 96 <= used <= size:
        raise ValueError(f"root SquashFS declared size {used} is outside member size {size}")


def _read_members(stream, image_bytes):
    sizes = {}
    layout = None
    for expected in MEMBERS:
        offset = stream.tell()
        header = stream.read(TAR_BLOCK)
        if not header or header == ZERO_BLOCK:
            raise ValueError(f"missing tar member {expected}")
        name, kind, size = _tar_header(header, offset)
        if name in sizes:
            raise ValueError(f"duplicate tar member {name}")
        if name != expected:
            raise ValueError(f"unexpected tar member {name!r}; expected {expected!r}")
        if name == DIRECTORY:
            if kind != tarfile.DIRTYPE or size != 0:
                raise ValueError(f"tar member {DIRECTORY} must be an empty directory header")
        elif kind not in (tarfile.REGTYPE, tarfile.AREGTYPE):
            raise ValueError(f"tar member {name} must be a regular file")

        data_end = stream.tell() + size
        padding = -size % TAR_BLOCK
        if data_end + padding > image_bytes:
            raise ValueError(f"tar member {name} payload or padding is truncated")
        if name == MEMBERS[1]:
            layout = _control_layout(stream, size)
        elif name == MEMBERS[2]:
            _check_fit(stream, size)
        elif name == MEMBERS[3]:
            _check_squashfs(stream, size)
        stream.seek(data_end)
        if stream.read(padding) != bytes(padding):
            raise ValueError(f"tar member {name} has invalid padding")
        sizes[name] = size

    offset = stream.tell()
    first_end_block = stream.read(TAR_BLOCK)
    if first_end_block != ZERO_BLOCK:
        if len(first_end_block) != TAR_BLOCK:
            raise ValueError("missing or truncated tar end marker")
        name, _, _ = _tar_header(first_end_block, offset)
        if name in sizes:
            raise ValueError(f"duplicate tar member {name}")
        raise ValueError(f"unexpected tar member {name!r} after root")
    if stream.read(TAR_BLOCK) != ZERO_BLOCK:
        raise ValueError("missing or invalid second tar end block")
    return sizes[MEMBERS[2]], sizes[MEMBERS[3]], layout


def _fwtool_trailers(stream, image_end, tar_min_end):
    # fwtool appends an optional info chunk and then an optional signature.
    # Each footer covers its payload plus the 16-byte footer itself.
    trailers = []
    end = image_end
    for allowed in ((0, 1), (1,)):
        footer_offset = end - FWTOOL_FOOTER.size
        if footer_offset < tar_min_end:
            break
        stream.seek(footer_offset)
        footer = stream.read(FWTOOL_FOOTER.size)
        if len(footer) != FWTOOL_FOOTER.size:
            raise ValueError("truncated tail while checking for a fwtool trailer")
        magic, crc, kind, padding, size = FWTOOL_FOOTER.unpack(footer)
        if magic != b"FWx0":
            break
        minimum, maximum = (8, 8 + 30 * 1024) if kind == 1 else (0, 1024)
        if (kind not in allowed or padding != bytes(3) or end - size < tar_min_end
                or not minimum <= size - FWTOOL_FOOTER.size <= maximum):
            raise ValueError("invalid fwtool trailer type or size")
        end -= size
        if kind == 1:
            stream.seek(end)
            if stream.read(4) != bytes(4):
                raise ValueError("invalid fwtool metadata version")
        trailers.append((footer_offset, crc))
        if kind == 1:
            break
    return end, reversed(trailers)


def _check_archive_end(stream, image_end):
    tar_min_end = stream.tell()
    tar_end, trailers = _fwtool_trailers(stream, image_end, tar_min_end)
    if tar_end % TAR_BLOCK:
        raise ValueError("unrecognized trailing data after tar end marker")
    stream.seek(tar_min_end)
    while stream.tell() < tar_end:
        size = min(tar_end - stream.tell(), CHUNK_SIZE)
        if stream.read(size) != bytes(size):
            raise ValueError("nonzero tar padding or unexpected appended data after tar end marker")

    # fwtool stores the running CRC32 before complementing it.
    stream.seek(0)
    crc = 0
    for footer_offset, expected in trailers:
        while stream.tell() < footer_offset:
            chunk = stream.read(min(footer_offset - stream.tell(), CHUNK_SIZE))
            if not chunk:
                raise ValueError("image truncated while checking fwtool checksum")
            crc = zlib.crc32(chunk, crc)
        if (crc ^ 0xFFFFFFFF) != expected:
            raise ValueError("fwtool trailer checksum mismatch")


def _report(path, image_bytes, kernel_bytes, rootfs_bytes, layout):
    layouts = {}
    for name, (kernel_limit, rootfs_limit) in PARTITION_LIMITS.items():
        upload_limit = min(kernel_limit + rootfs_limit, MAX_UPLOAD)
        reasons = [
            f"{member} exceeds the {limit}-byte limit ({size} bytes)"
            for member, size, limit in (
                ("kernel", kernel_bytes, kernel_limit),
                ("rootfs", rootfs_bytes, rootfs_limit),
                ("image upload", image_bytes, upload_limit),
            )
            if size > limit
        ]
        if layout is not None and layout != name:
            reasons.append(f"CONTROL SBE1V1K_LAYOUT requires {layout}")
        layouts[name] = {
            "compatible": not reasons,
            "reasons": reasons,
            "kernel_limit_bytes": kernel_limit,
            "rootfs_limit_bytes": rootfs_limit,
            "upload_limit_bytes": upload_limit,
        }

    compatible = [name for name, profile in layouts.items() if profile["compatible"]]
    if not compatible:
        detail = " | ".join(f"{name}: {', '.join(profile['reasons'])}" for name, profile in layouts.items())
        raise ValueError(f"{path.name} has no compatible layout. {detail}")
    return {
        "schema_version": 1,
        "image": path.name,
        "device": DEVICE,
        "kernel_bytes": kernel_bytes,
        "rootfs_bytes": rootfs_bytes,
        "image_bytes": image_bytes,
        "compatible_layouts": compatible,
        "layouts": layouts,
    }


def inspect_sysupgrade(path: Path) -> dict:
    """Return the image's capacity report, or raise ValueError on invalid or oversized data."""
    with path.open("rb") as stream:
        image_bytes = stream.seek(0, 2)
        if image_bytes > MAX_UPLOAD:
            raise ValueError(f"{path.name} image upload exceeds the {MAX_UPLOAD}-byte recovery cap "
                             f"({image_bytes} bytes)")
        stream.seek(0)
        kernel_bytes, rootfs_bytes, layout = _read_members(stream, image_bytes)
        _check_archive_end(stream, image_bytes)
    return _report(path, image_bytes, kernel_bytes, rootfs_bytes, layout)
