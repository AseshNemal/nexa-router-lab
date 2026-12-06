"""File-only inspection for the verified Balong sample."""

from pathlib import Path
import re
from struct import Struct, unpack_from
import zlib

# BalongFlash ptable.h describes a packed 98-byte record. Only read its
# structural fields through the stored payload length.
PARTITION_PREFIX = Struct("<III8xII")
PARTITION_MAGIC = 0xA55AAA55
MIN_HEADER_BYTES = 98


def inspect_image(path: Path, first_partition: int, image_bytes: int) -> dict:
    partitions = []
    offset = first_partition
    with path.open("rb") as source:
        first_word = int.from_bytes(source.read(4), "little")
        while offset < image_bytes:
            source.seek(offset)
            prefix = source.read(PARTITION_PREFIX.size)
            if len(prefix) < PARTITION_PREFIX.size:
                break
            magic, header_bytes, version, code, payload_bytes = PARTITION_PREFIX.unpack(prefix)
            if magic != PARTITION_MAGIC:
                break
            payload_offset = offset + header_bytes
            end = payload_offset + payload_bytes
            if header_bytes < MIN_HEADER_BYTES or end > image_bytes:
                raise ValueError("Balong partition extends beyond validated image bounds")
            partitions.append({
                "header_offset": offset,
                "header_version": version,
                "code": f"0x{code:08x}",
                "stored_payload_offset": payload_offset,
                "stored_payload_bytes": payload_bytes,
            })
            offset = min((end + 3) & ~3, image_bytes)
    if not partitions:
        raise ValueError("recorded Balong partition chain is missing")
    return {
        "first_word_le": first_word,
        "partitions": partitions,
        "bytes_after_partition_chain": image_bytes - offset,
    }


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
