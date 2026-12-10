"""File-only inspection and reconstruction for verified Balong update images.

Header layout follows BalongFlash ptable.h (commit bf43faa4):
  magic, hdsize, hdversion, unlock[8], code, psize, date[16], time[16],
  version[32], crc (CRC-16 of header with crc field zeroed), blocksize.
Bytes after the 98-byte fixed header are a CRC-16 block covering the payload
in blocksize chunks. That block is an integrity checksum, not a cryptographic
signature. Embedded digital signatures, when present, appear inside selected
payloads and end with the BalongFlash marker 0xffaaaffa.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re
from struct import Struct, pack, unpack_from
import zlib

PARTITION_PREFIX = Struct("<III8xII")
PARTITION_MAGIC = 0xA55AAA55
PARTITION_TAG = b"HWEW11.1"
MIN_HEADER_BYTES = 98
HEADER_CRC_OFFSET = 92
SIGN_MARKER = 0xFFAAAFFA
FIRST_PARTITION_DEFAULT = 0x5C

# CRC-16 table from BalongFlash util.c (reflected poly 0x1021, init 0xffff, final xor).
_CRCTAB = (
    0x0000, 0x1189, 0x2312, 0x329B, 0x4624, 0x57AD, 0x6536, 0x74BF,
    0x8C48, 0x9DC1, 0xAF5A, 0xBED3, 0xCA6C, 0xDBE5, 0xE97E, 0xF8F7,
    0x1081, 0x0108, 0x3393, 0x221A, 0x56A5, 0x472C, 0x75B7, 0x643E,
    0x9CC9, 0x8D40, 0xBFDB, 0xAE52, 0xDAED, 0xCB64, 0xF9FF, 0xE876,
    0x2102, 0x308B, 0x0210, 0x1399, 0x6726, 0x76AF, 0x4434, 0x55BD,
    0xAD4A, 0xBCC3, 0x8E58, 0x9FD1, 0xEB6E, 0xFAE7, 0xC87C, 0xD9F5,
    0x3183, 0x200A, 0x1291, 0x0318, 0x77A7, 0x662E, 0x54B5, 0x453C,
    0xBDCB, 0xAC42, 0x9ED9, 0x8F50, 0xFBEF, 0xEA66, 0xD8FD, 0xC974,
    0x4204, 0x538D, 0x6116, 0x709F, 0x0420, 0x15A9, 0x2732, 0x36BB,
    0xCE4C, 0xDFC5, 0xED5E, 0xFCD7, 0x8868, 0x99E1, 0xAB7A, 0xBAF3,
    0x5285, 0x430C, 0x7197, 0x601E, 0x14A1, 0x0528, 0x37B3, 0x263A,
    0xDECD, 0xCF44, 0xFDDF, 0xEC56, 0x98E9, 0x8960, 0xBBFB, 0xAA72,
    0x6306, 0x728F, 0x4014, 0x519D, 0x2522, 0x34AB, 0x0630, 0x17B9,
    0xEF4E, 0xFEC7, 0xCC5C, 0xDDD5, 0xA96A, 0xB8E3, 0x8A78, 0x9BF1,
    0x7387, 0x620E, 0x5095, 0x411C, 0x35A3, 0x242A, 0x16B1, 0x0738,
    0xFFCF, 0xEE46, 0xDCDD, 0xCD54, 0xB9EB, 0xA862, 0x9AF9, 0x8B70,
    0x8408, 0x9581, 0xA71A, 0xB693, 0xC22C, 0xD3A5, 0xE13E, 0xF0B7,
    0x0840, 0x19C9, 0x2B52, 0x3ADB, 0x4E64, 0x5FED, 0x6D76, 0x7CFF,
    0x9489, 0x8500, 0xB79B, 0xA612, 0xD2AD, 0xC324, 0xF1BF, 0xE036,
    0x18C1, 0x0948, 0x3BD3, 0x2A5A, 0x5EE5, 0x4F6C, 0x7DF7, 0x6C7E,
    0xA50A, 0xB483, 0x8618, 0x9791, 0xE32E, 0xF2A7, 0xC03C, 0xD1B5,
    0x2942, 0x38CB, 0x0A50, 0x1BD9, 0x6F66, 0x7EEF, 0x4C74, 0x5DFD,
    0xB58B, 0xA402, 0x9699, 0x8710, 0xF3AF, 0xE226, 0xD0BD, 0xC134,
    0x39C3, 0x284A, 0x1AD1, 0x0B58, 0x7FE7, 0x6E6E, 0x5CF5, 0x4D7C,
    0xC60C, 0xD785, 0xE51E, 0xF497, 0x8028, 0x91A1, 0xA33A, 0xB2B3,
    0x4A44, 0x5BCD, 0x6956, 0x78DF, 0x0C60, 0x1DE9, 0x2F72, 0x3EFB,
    0xD68D, 0xC704, 0xF59F, 0xE416, 0x90A9, 0x8120, 0xB3BB, 0xA232,
    0x5AC5, 0x4B4C, 0x79D7, 0x685E, 0x1CE1, 0x0D68, 0x3FF3, 0x2E7A,
    0xE70E, 0xF687, 0xC41C, 0xD595, 0xA12A, 0xB0A3, 0x8238, 0x93B1,
    0x6B46, 0x7ACF, 0x4854, 0x59DD, 0x2D62, 0x3CEB, 0x0E70, 0x1FF9,
    0xF78F, 0xE606, 0xD49D, 0xC514, 0xB1AB, 0xA022, 0x92B9, 0x8330,
    0x7BC7, 0x6A4E, 0x58D5, 0x495C, 0x3DE3, 0x2C6A, 0x1EF1, 0x0F78,
)


def crc16(data: bytes) -> int:
    """BalongFlash CRC-16 used for headers and payload checksum blocks."""
    crc = 0xFFFF
    for value in data:
        crc = _CRCTAB[(value ^ crc) & 0xFF] ^ ((crc >> 8) & 0xFF)
    return (~crc) & 0xFFFF


@dataclass(frozen=True)
class PartitionRecord:
    header_offset: int
    header: bytes
    checksum_block: bytes
    payload: bytes
    code: int
    header_version: int
    date: str
    time: str
    version: str
    header_crc: int
    blocksize: int
    header_crc_ok: bool
    checksum_block_ok: bool
    embedded_signature_bytes: int | None
    embedded_signature_pubkey_hash: str | None


def _cstring(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("ascii", errors="replace")


def signature_info(payload: bytes) -> tuple[int | None, str | None]:
    """Return (signature_bytes, pubkey_hash_hex) when a Balong signature trailer is present."""
    if len(payload) < 12:
        return None, None
    marker = unpack_from("<I", payload, len(payload) - 4)[0]
    if marker != SIGN_MARKER:
        return None, None
    sign_size = unpack_from("<I", payload, len(payload) - 12)[0]
    if not 38 <= sign_size <= len(payload):
        return sign_size, None
    start = len(payload) - sign_size
    digest = payload[start + 6:start + 38]
    if len(digest) != 32:
        return sign_size, None
    return sign_size, digest.hex().upper()


_signature_info = signature_info  # backward-compatible alias


def parse_partitions(data: bytes, first_partition: int = FIRST_PARTITION_DEFAULT) -> list[PartitionRecord]:
    offset = first_partition
    records: list[PartitionRecord] = []
    while offset + MIN_HEADER_BYTES <= len(data):
        magic, header_bytes, version, code, payload_bytes = PARTITION_PREFIX.unpack_from(data, offset)
        if magic != PARTITION_MAGIC:
            break
        if data[offset + 12:offset + 20] != PARTITION_TAG:
            raise ValueError("Balong partition tag is not HWEW11.1")
        if header_bytes < MIN_HEADER_BYTES:
            raise ValueError("Balong header shorter than pheader")
        payload_offset = offset + header_bytes
        end = payload_offset + payload_bytes
        if end > len(data):
            raise ValueError("Balong partition extends beyond image bounds")
        header = data[offset:offset + MIN_HEADER_BYTES]
        checksum_block = data[offset + MIN_HEADER_BYTES:payload_offset]
        payload = data[payload_offset:end]
        header_crc, blocksize = unpack_from("<HI", header, HEADER_CRC_OFFSET)
        probe = bytearray(header)
        pack_into = probe
        pack_into[HEADER_CRC_OFFSET:HEADER_CRC_OFFSET + 2] = b"\0\0"
        header_crc_ok = crc16(bytes(probe)) == header_crc
        expected_words = (payload_bytes + blocksize - 1) // blocksize if blocksize else 0
        checksum_ok = len(checksum_block) == expected_words * 2
        if checksum_ok and blocksize:
            for index in range(expected_words):
                start = index * blocksize
                chunk = payload[start:start + blocksize]
                stored = unpack_from("<H", checksum_block, index * 2)[0]
                if crc16(chunk) != stored:
                    checksum_ok = False
                    break
        sign_size, pubkey_hash = _signature_info(payload)
        records.append(
            PartitionRecord(
                header_offset=offset,
                header=header,
                checksum_block=checksum_block,
                payload=payload,
                code=code,
                header_version=version,
                date=_cstring(header[28:44]),
                time=_cstring(header[44:60]),
                version=_cstring(header[60:92]),
                header_crc=header_crc,
                blocksize=blocksize,
                header_crc_ok=header_crc_ok,
                checksum_block_ok=checksum_ok,
                embedded_signature_bytes=sign_size,
                embedded_signature_pubkey_hash=pubkey_hash,
            )
        )
        offset = min((end + 3) & ~3, len(data))
    if not records:
        raise ValueError("recorded Balong partition chain is missing")
    if offset != len(data) and any(data[offset:]):
        raise ValueError("unexpected non-zero bytes after partition chain")
    return records


def inspect_image(path: Path, first_partition: int, image_bytes: int) -> dict:
    data = path.read_bytes()
    if len(data) != image_bytes:
        raise ValueError("image size changed during inspection")
    records = parse_partitions(data, first_partition=first_partition)
    partitions = []
    for record in records:
        payload_offset = record.header_offset + len(record.header) + len(record.checksum_block)
        partitions.append({
            "header_offset": record.header_offset,
            "header_version": record.header_version,
            "header_bytes": len(record.header) + len(record.checksum_block),
            "header_extension_bytes": len(record.checksum_block),
            "checksum_block_bytes": len(record.checksum_block),
            "checksum_kind": "crc16-blocksize",
            "blocksize": record.blocksize,
            "header_crc": f"0x{record.header_crc:04x}",
            "header_crc_ok": record.header_crc_ok,
            "checksum_block_ok": record.checksum_block_ok,
            "date": record.date,
            "time": record.time,
            "version": record.version,
            "code": f"0x{record.code:08x}",
            "stored_payload_offset": payload_offset,
            "stored_payload_bytes": len(record.payload),
            "embedded_signature_bytes": record.embedded_signature_bytes,
            "embedded_signature_pubkey_hash": record.embedded_signature_pubkey_hash,
        })
    last = records[-1]
    last_end = last.header_offset + len(last.header) + len(last.checksum_block) + len(last.payload)
    last_end = (last_end + 3) & ~3
    return {
        "first_word_le": int.from_bytes(data[:4], "little"),
        "dload_id": data[0],
        "partitions": partitions,
        "bytes_after_partition_chain": len(data) - last_end,
    }


def build_checksum_block(payload: bytes, blocksize: int) -> bytes:
    if blocksize <= 0:
        raise ValueError("invalid Balong CRC block size")
    words = (len(payload) + blocksize - 1) // blocksize
    out = bytearray()
    for index in range(words):
        chunk = payload[index * blocksize:(index + 1) * blocksize]
        out += pack("<H", crc16(chunk))
    return bytes(out)


def rebuild_header(header: bytes, checksum_block: bytes) -> bytes:
    if len(header) != MIN_HEADER_BYTES:
        raise ValueError("Balong fixed header must be 98 bytes")
    rebuilt = bytearray(header)
    rebuilt[4:8] = pack("<I", MIN_HEADER_BYTES + len(checksum_block))
    rebuilt[HEADER_CRC_OFFSET:HEADER_CRC_OFFSET + 2] = b"\0\0"
    rebuilt[HEADER_CRC_OFFSET:HEADER_CRC_OFFSET + 2] = pack("<H", crc16(bytes(rebuilt)))
    return bytes(rebuilt) + checksum_block


def _assemble_image(prefix: bytes, parts: list[tuple[bytes, bytes, bytes]]) -> bytes:
    """Assemble prefix + (header, checksum_block, payload) tuples with 4-byte alignment."""
    chunks: list[bytes] = [prefix]
    for header, checksum_block, payload in parts:
        piece = header + checksum_block + payload
        absolute = sum(len(part) for part in chunks) + len(piece)
        chunks.append(piece + (b"\0" * ((-absolute) % 4)))
    return b"".join(chunks)


def reconstruct_image(data: bytes, first_partition: int = FIRST_PARTITION_DEFAULT) -> tuple[bytes, dict]:
    """Exact unmodified reconstruction: prefix + headers + CRC blocks + payloads + padding."""
    records = parse_partitions(data, first_partition=first_partition)
    regenerated_headers = 0
    parts = []
    for record in records:
        regenerated = rebuild_header(record.header, record.checksum_block)
        original_header_block = record.header + record.checksum_block
        if regenerated != original_header_block:
            regenerated_headers += 1
        parts.append((record.header, record.checksum_block, record.payload))
    rebuilt = _assemble_image(data[:first_partition], parts)
    if len(rebuilt) > len(data) and set(rebuilt[len(data):]) <= {0}:
        rebuilt = rebuilt[: len(data)]
    report = {
        "original_sha256": sha256(data).hexdigest(),
        "rebuilt_sha256": sha256(rebuilt).hexdigest(),
        "exact_match": rebuilt == data,
        "partition_count": len(records),
        "regenerated_header_mismatches": regenerated_headers,
        "all_header_crc_ok": all(record.header_crc_ok for record in records),
        "all_checksum_blocks_ok": all(record.checksum_block_ok for record in records),
        "embedded_signatures": [
            {
                "code": f"0x{record.code:08x}",
                "bytes": record.embedded_signature_bytes,
                "pubkey_hash": record.embedded_signature_pubkey_hash,
            }
            for record in records
            if record.embedded_signature_bytes
        ],
        "integrity_model": {
            "header_crc": "CRC-16 over 98-byte pheader with crc field zeroed",
            "payload_checksum_block": "CRC-16 words covering payload in blocksize chunks",
            "cryptographic_signature": (
                "optional blob inside payload ending with 0xffaaaffa; not regenerated here"
            ),
        },
        "deployable": False,
    }
    return rebuilt, report


def splice_partition_payload(
    data: bytes,
    partition_code: int,
    new_payload: bytes,
    first_partition: int = FIRST_PARTITION_DEFAULT,
) -> tuple[bytes, dict]:
    """Replace one partition payload, recompute its CRC metadata, keep others byte-identical."""
    records = parse_partitions(data, first_partition=first_partition)
    if not any(record.code == partition_code for record in records):
        raise ValueError(f"partition code 0x{partition_code:08x} not found")
    parts: list[tuple[bytes, bytes, bytes]] = []
    comparison = []
    for record in records:
        if record.code != partition_code:
            parts.append((record.header, record.checksum_block, record.payload))
            comparison.append({
                "code": f"0x{record.code:08x}",
                "replaced": False,
                "payload_identical": True,
                "header_identical": True,
                "checksum_identical": True,
                "embedded_signature_bytes": record.embedded_signature_bytes,
                "payload_sha256": sha256(record.payload).hexdigest(),
            })
            continue
        header = bytearray(record.header)
        header[24:28] = pack("<I", len(new_payload))
        checksum = build_checksum_block(new_payload, record.blocksize)
        rebuilt_header_block = rebuild_header(bytes(header), checksum)
        new_header = rebuilt_header_block[:MIN_HEADER_BYTES]
        new_checksum = rebuilt_header_block[MIN_HEADER_BYTES:]
        parts.append((new_header, new_checksum, new_payload))
        comparison.append({
            "code": f"0x{record.code:08x}",
            "replaced": True,
            "payload_identical": new_payload == record.payload,
            "header_identical": new_header == record.header,
            "checksum_identical": new_checksum == record.checksum_block,
            "original_payload_bytes": len(record.payload),
            "experimental_payload_bytes": len(new_payload),
            "original_payload_sha256": sha256(record.payload).hexdigest(),
            "experimental_payload_sha256": sha256(new_payload).hexdigest(),
            "blocksize": record.blocksize,
            "embedded_signature_bytes": signature_info(new_payload)[0],
        })
    rebuilt = _assemble_image(data[:first_partition], parts)
    validated = parse_partitions(rebuilt, first_partition=first_partition)
    # Detailed binary comparison summary.
    limit = max(len(data), len(rebuilt))
    changed = 0
    first_diff = None
    last_diff = None
    for offset in range(limit):
        left = data[offset] if offset < len(data) else None
        right = rebuilt[offset] if offset < len(rebuilt) else None
        if left != right:
            changed += 1
            if first_diff is None:
                first_diff = offset
            last_diff = offset
    untouched = [
        row for row in comparison if not row["replaced"] and row["payload_identical"] and row["header_identical"]
    ]
    original_sigs = [
        {
            "code": f"0x{record.code:08x}",
            "bytes": record.embedded_signature_bytes,
            "pubkey_hash": record.embedded_signature_pubkey_hash,
        }
        for record in records
        if record.embedded_signature_bytes
    ]
    rebuilt_sigs = [
        {
            "code": f"0x{record.code:08x}",
            "bytes": record.embedded_signature_bytes,
            "pubkey_hash": record.embedded_signature_pubkey_hash,
        }
        for record in validated
        if record.embedded_signature_bytes
    ]
    report = {
        "schema_version": 1,
        "deployable": False,
        "operation": "splice_partition_payload",
        "partition_code": f"0x{partition_code:08x}",
        "original_sha256": sha256(data).hexdigest(),
        "experimental_sha256": sha256(rebuilt).hexdigest(),
        "original_bytes": len(data),
        "experimental_bytes": len(rebuilt),
        "byte_delta": len(rebuilt) - len(data),
        "partitions": comparison,
        "untouched_partition_count": len(untouched),
        "all_header_crc_ok": all(record.header_crc_ok for record in validated),
        "all_checksum_blocks_ok": all(record.checksum_block_ok for record in validated),
        "cryptographic_metadata_preserved": original_sigs == rebuilt_sigs,
        "embedded_signatures_original": original_sigs,
        "embedded_signatures_experimental": rebuilt_sigs,
        "binary_comparison": {
            "first_diff_offset": first_diff,
            "last_diff_offset": last_diff,
            "changed_bytes": changed,
            "unchanged_prefix_bytes": first_diff if first_diff is not None else min(len(data), len(rebuilt)),
        },
        "warnings": [
            "Experimental image is NON-DEPLOYABLE.",
            "CRC consistency is not cryptographic authentication.",
            "Original signature blob was preserved only if its host partition was not replaced.",
            "Device acceptance of a spliced image is unverified and must not be assumed.",
        ],
    }
    return rebuilt, report


def inspect_kernel(payload: bytes, gzip_offset: int) -> tuple[dict, bytes]:
    """Validate the recorded ARM zImage and inspect its bounded gzip member."""
    if not payload.startswith(b"KERNEL"):
        raise ValueError("missing Huawei kernel wrapper")
    zimage_offset = 0x1080
    magic, start, end = unpack_from("<III", payload, zimage_offset + 0x24)
    if magic != 0x016F2818 or not zimage_offset < gzip_offset < zimage_offset + end - start <= len(payload):
        raise ValueError("invalid ARM zImage bounds")
    decoder = zlib.decompressobj(wbits=31)
    try:
        kernel = decoder.decompress(payload[gzip_offset:zimage_offset + end - start], 64 << 20)
    except zlib.error as error:
        raise ValueError("invalid kernel gzip member") from error
    if not decoder.eof:
        raise ValueError("kernel gzip stream is incomplete or exceeds 64 MiB")
    version = re.search(rb"Linux version ([0-9][A-Za-z0-9.+_-]*) ", kernel)
    if version is None:
        raise ValueError("decompressed kernel version marker missing")
    return {
        "architecture": "ARM",
        "version": version[1].decode(),
        "zimage_offset": zimage_offset,
        "gzip_offset": gzip_offset,
        "decompressed_bytes": len(kernel),
    }, kernel


def classify_payload(name: str, data: bytes) -> dict:
    """Identify stored payload format from magic bytes without executing content."""
    info = {"bytes": len(data), "magic": data[:16].hex() if data else ""}
    if data.startswith(b"070701"):
        info["format"] = "CPIO newc"
    elif data.startswith(b"KERNEL"):
        info["format"] = "Huawei KERNEL wrapper"
        info["android_boot_magic_offset"] = data.find(b"ANDROID!")
    elif data.startswith(b"VXWORKS"):
        info["format"] = "VXWORKS-tagged image"
        gzip_at = data.find(b"\x1f\x8b\x08", 0, 256)
        info["gzip_offset"] = gzip_at if gzip_at >= 0 else None
    elif data.startswith(b"M3IMAGE"):
        info["format"] = "M3IMAGE-tagged image"
    elif data.startswith(b"DSP"):
        info["format"] = "DSP-tagged image"
    elif data.startswith(b"nv"):
        info["format"] = "nv-tagged records"
    elif data.startswith(b"pTableHead"):
        info["format"] = "pTableHead partition table"
        if b"HI6921" in data[:512]:
            info["platform_string"] = "HI6921"
    elif len(data) >= 4 and (
        data[:4] == b"\x00\x00\xa0\xe1"
        or int.from_bytes(data[:4], "little") & 0xFF000000 == 0xEA000000
    ):
        info["format"] = "ARM boot image candidate"
        sign_size, pubkey_hash = _signature_info(data)
        if sign_size:
            info["embedded_signature_bytes"] = sign_size
            info["embedded_signature_pubkey_hash"] = pubkey_hash
    else:
        info["format"] = "opaque vendor payload"
    info["name"] = name
    return info
