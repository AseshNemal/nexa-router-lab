"""Extract, materialize and pack the bounded SVR4 newc format."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import stat
import unicodedata


@dataclass(frozen=True)
class NewcEntry:
    name: str
    mode: int
    links: int
    data: bytes
    fields: tuple[int, ...]  # 13 newc fields excluding the magic


MANIFEST_NAME = "cpio-manifest.json"


def _align4(value: int) -> int:
    return (value + 3) & ~3


def _trailer_and_padding(data: bytes) -> tuple[tuple[int, ...], bytes]:
    offset = 0
    while offset + 110 <= len(data):
        header = data[offset:offset + 110]
        if not re.fullmatch(rb"070701[0-9a-fA-F]{104}", header):
            raise ValueError("invalid newc header")
        fields = tuple(int(header[i:i + 8], 16) for i in range(6, 110, 8))
        size, name_size = fields[6], fields[11]
        name_end = offset + 110 + name_size
        end = _align4(name_end) + size
        name = data[offset + 110:name_end - 1].decode()
        offset = _align4(end)
        if name == "TRAILER!!!":
            trailing = data[offset:]
            if size or set(trailing) - {0}:
                raise ValueError("unexpected data after newc trailer")
            return fields, trailing
    raise ValueError("missing newc trailer")


def _validate_name(name: str) -> None:
    if name == ".":
        return
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts) or any(
        ord(char) < 32 or char == "\\" for char in name
    ):
        raise ValueError("unsafe newc entry path")


def parse_newc(data: bytes, *, include_dot: bool = False) -> list[NewcEntry]:
    """Parse a complete newc archive into ordered entries (excluding TRAILER!!!)."""
    offset = 0
    seen = set()
    entries: list[NewcEntry] = []
    while offset + 110 <= len(data):
        header = data[offset:offset + 110]
        if not re.fullmatch(rb"070701[0-9a-fA-F]{104}", header):
            raise ValueError("invalid newc header")
        fields = tuple(int(header[i:i + 8], 16) for i in range(6, 110, 8))
        mode, links, size, name_size = fields[1], fields[4], fields[6], fields[11]
        name_end = offset + 110 + name_size
        start = _align4(name_end)
        end = start + size
        raw_name = data[offset + 110:name_end]
        if not 1 <= name_size <= 4096 or end > len(data) or not raw_name.endswith(b"\0"):
            raise ValueError("newc entry exceeds archive bounds")
        name = raw_name[:-1].decode()
        offset = _align4(end)
        if name == "TRAILER!!!":
            if size or offset > len(data) or data[offset:].strip(b"\0"):
                raise ValueError("unexpected data after newc trailer")
            return entries
        if name == "." and stat.S_ISDIR(mode) and size == 0 and not include_dot:
            continue
        _validate_name(name)
        identity = unicodedata.normalize("NFD", name).casefold()
        if identity in seen:
            raise ValueError("duplicate or case-colliding newc entry")
        seen.add(identity)
        entries.append(
            NewcEntry(name=name, mode=mode, links=links, data=bytes(data[start:end]), fields=fields)
        )
    raise ValueError("missing newc trailer")


def _encode_entry(name: str, fields: tuple[int, ...], payload: bytes) -> bytes:
    raw_name = name.encode() + b"\0"
    if fields[11] != len(raw_name):
        raise ValueError("newc name size does not match path")
    if fields[6] != len(payload):
        raise ValueError("newc payload size does not match data")
    header = b"070701" + b"".join(f"{value:08X}".encode() for value in fields) + raw_name
    return header + (b"\0" * ((-len(header)) % 4)) + payload + (b"\0" * ((-len(payload)) % 4))


def pack_newc(
    entries: list[NewcEntry],
    trailer_fields: tuple[int, ...] | None = None,
    trailing_padding: bytes = b"",
) -> bytes:
    """Pack entries into a newc archive. Preserves original field tuples when present."""
    chunks = [_encode_entry(entry.name, entry.fields, entry.data) for entry in entries]
    trailer = trailer_fields or (0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 11, 0)
    chunks.append(_encode_entry("TRAILER!!!", trailer, b""))
    return b"".join(chunks) + trailing_padding


def roundtrip_newc(data: bytes) -> tuple[bytes, dict]:
    """Parse then repack with preserved field tuples and trailing NUL padding."""
    offset = 0
    seen = set()
    entries: list[NewcEntry] = []
    while offset + 110 <= len(data):
        header = data[offset:offset + 110]
        if not re.fullmatch(rb"070701[0-9a-fA-F]{104}", header):
            raise ValueError("invalid newc header")
        fields = tuple(int(header[i:i + 8], 16) for i in range(6, 110, 8))
        mode, links, size, name_size = fields[1], fields[4], fields[6], fields[11]
        name_end = offset + 110 + name_size
        start = _align4(name_end)
        end = start + size
        raw_name = data[offset + 110:name_end]
        if not 1 <= name_size <= 4096 or end > len(data) or not raw_name.endswith(b"\0"):
            raise ValueError("newc entry exceeds archive bounds")
        name = raw_name[:-1].decode()
        offset = _align4(end)
        if name == "TRAILER!!!":
            trailing = data[offset:]
            if size or set(trailing) - {0}:
                raise ValueError("unexpected data after newc trailer")
            rebuilt = pack_newc(entries, trailer_fields=fields, trailing_padding=trailing)
            return rebuilt, {
                "entries": len(entries),
                "original_bytes": len(data),
                "repacked_bytes": len(rebuilt),
                "exact_match": rebuilt == data,
                "trailing_padding_bytes": len(trailing),
            }
        _validate_name(name)
        if name != ".":
            identity = unicodedata.normalize("NFD", name).casefold()
            if identity in seen:
                raise ValueError("duplicate or case-colliding newc entry")
            seen.add(identity)
        entries.append(
            NewcEntry(name=name, mode=mode, links=links, data=bytes(data[start:end]), fields=fields)
        )
    raise ValueError("missing newc trailer")


def extract_newc(data: bytes, destination: Path) -> dict:
    """Materialize directories, regular files and symbolic links; keep full metadata."""
    destination.mkdir(mode=0o700)
    entries = parse_newc(data, include_dot=True)
    files = []
    directories = 0
    symlinks = []
    skipped = []
    manifest_entries = []
    for entry in entries:
        inode, mode, uid, gid, links, mtime, size, _, _, _, _, name_size, checksum = entry.fields
        record = {
            "name": entry.name,
            "mode": entry.mode,
            "uid": uid,
            "gid": gid,
            "links": links,
            "mtime": mtime,
            "inode": inode,
            "checksum": checksum,
            "name_size": name_size,
            "size": size,
            "fields": list(entry.fields),
        }
        if entry.name == ".":
            record["kind"] = "dot"
            manifest_entries.append(record)
            continue
        target = destination.joinpath(*entry.name.split("/"))
        if stat.S_ISDIR(entry.mode) and not entry.data:
            target.mkdir(parents=True, exist_ok=True, mode=0o700)
            directories += 1
            record["kind"] = "directory"
        elif stat.S_ISREG(entry.mode) and entry.links == 1:
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with target.open("xb") as output:
                output.write(entry.data)
            target.chmod(0o600)
            files.append(entry.name)
            record["kind"] = "file"
        elif stat.S_ISLNK(entry.mode):
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            link_target = entry.data.decode("utf-8")
            if "\0" in link_target or link_target.startswith("/") or ".." in Path(link_target).parts:
                # Keep absolute or odd vendor link texts as metadata only when unsafe on host.
                if link_target.startswith("/") or ".." in Path(link_target).parts:
                    skipped.append({
                        "path": entry.name,
                        "type_bits": oct(stat.S_IFMT(entry.mode)),
                        "link_count": entry.links,
                        "link_target": link_target,
                        "reason": "symlink target not materialized on host",
                    })
                    record["kind"] = "symlink-metadata"
                    record["link_target"] = link_target
                    manifest_entries.append(record)
                    continue
            if target.exists() or target.is_symlink():
                raise ValueError(f"refusing to overwrite path for symlink {entry.name}")
            target.symlink_to(link_target)
            symlinks.append({"path": entry.name, "target": link_target})
            record["kind"] = "symlink"
            record["link_target"] = link_target
        else:
            skipped.append({
                "path": entry.name,
                "type_bits": oct(stat.S_IFMT(entry.mode)),
                "link_count": entry.links,
            })
            record["kind"] = "skipped"
        manifest_entries.append(record)

    rebuilt, stats = roundtrip_newc(data)
    if not stats["exact_match"]:
        raise ValueError("internal CPIO parse lost information before filesystem extract")
    trailer_fields, trailing = _trailer_and_padding(data)

    manifest = {
        "schema_version": 1,
        "entries": manifest_entries,
        "trailer_fields": list(trailer_fields),
        "trailing_padding_bytes": len(trailing),
        "trailing_padding_sha256": (
            __import__("hashlib").sha256(trailing).hexdigest() if trailing else None
        ),
    }
    (destination / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (destination / MANIFEST_NAME).chmod(0o600)
    return {
        "regular_files": len(files),
        "directories": directories,
        "symlinks": len(symlinks),
        "files": files,
        "symlink_entries": symlinks,
        "skipped_entries": skipped,
        "manifest": MANIFEST_NAME,
    }


def _updated_fields(fields: tuple[int, ...], payload: bytes, name: str) -> tuple[int, ...]:
    values = list(fields)
    values[6] = len(payload)
    values[11] = len(name.encode()) + 1
    return tuple(values)


def upsert_regular_file(tree: Path, relative_path: str, content: bytes, mode: int = 0o100644) -> dict:
    """Create or replace a regular file and sync cpio-manifest.json field sizes."""
    _validate_name(relative_path)
    manifest_path = tree / MANIFEST_NAME
    if not manifest_path.is_file():
        raise ValueError("filesystem tree is missing cpio-manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    target = tree.joinpath(*relative_path.split("/"))
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if target.exists() or target.is_symlink():
        if target.is_symlink() or target.is_dir():
            raise ValueError(f"refusing to replace non-file path {relative_path}")
        target.chmod(0o600)
        target.write_bytes(content)
    else:
        with target.open("xb") as output:
            output.write(content)
        target.chmod(0o600)

    updated = False
    for record in manifest["entries"]:
        if record["name"] != relative_path:
            continue
        if record["kind"] != "file":
            raise ValueError(f"manifest entry {relative_path} is not a regular file")
        fields = _updated_fields(tuple(record["fields"]), content, relative_path)
        record["fields"] = list(fields)
        record["size"] = len(content)
        record["mode"] = fields[1]
        updated = True
        break
    if not updated:
        inode = max((entry["fields"][0] for entry in manifest["entries"]), default=1) + 1
        raw_name_len = len(relative_path.encode()) + 1
        fields = (inode, mode, 0, 0, 1, 0, len(content), 0, 0, 0, 0, raw_name_len, 0)
        # Ensure parent directories exist in the manifest when newly introduced.
        parts = relative_path.split("/")
        for index in range(1, len(parts)):
            parent = "/".join(parts[:index])
            if any(entry["name"] == parent for entry in manifest["entries"]):
                continue
            parent_inode = max((entry["fields"][0] for entry in manifest["entries"]), default=1) + 1
            parent_fields = (
                parent_inode,
                stat.S_IFDIR | 0o755,
                0,
                0,
                2,
                0,
                0,
                0,
                0,
                0,
                0,
                len(parent.encode()) + 1,
                0,
            )
            manifest["entries"].append({
                "name": parent,
                "mode": parent_fields[1],
                "uid": 0,
                "gid": 0,
                "links": 2,
                "mtime": 0,
                "inode": parent_inode,
                "checksum": 0,
                "name_size": parent_fields[11],
                "size": 0,
                "fields": list(parent_fields),
                "kind": "directory",
            })
            (tree.joinpath(*parent.split("/"))).mkdir(parents=True, exist_ok=True, mode=0o700)
        manifest["entries"].append({
            "name": relative_path,
            "mode": mode,
            "uid": 0,
            "gid": 0,
            "links": 1,
            "mtime": 0,
            "inode": inode,
            "checksum": 0,
            "name_size": raw_name_len,
            "size": len(content),
            "fields": list(fields),
            "kind": "file",
        })
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"path": relative_path, "bytes": len(content), "mode": mode}


def rebuild_newc_from_tree(tree: Path, *, allow_size_updates: bool = False) -> bytes:
    """Deterministic filesystem→CPIO reconstruction using the extraction manifest."""
    manifest_path = tree / MANIFEST_NAME
    if not manifest_path.is_file():
        raise ValueError("filesystem tree is missing cpio-manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries: list[NewcEntry] = []
    for record in manifest["entries"]:
        name = record["name"]
        fields = tuple(record["fields"])
        kind = record["kind"]
        if kind in {"dot", "directory"}:
            payload = b""
        elif kind == "file":
            payload = (tree.joinpath(*name.split("/"))).read_bytes()
        elif kind in {"symlink", "symlink-metadata"}:
            payload = record["link_target"].encode()
        else:
            raise ValueError(f"unsupported manifest entry kind: {kind}")
        if fields[6] != len(payload):
            if not allow_size_updates or kind != "file":
                raise ValueError(f"payload size drift for {name}")
            fields = _updated_fields(fields, payload, name)
            record["fields"] = list(fields)
            record["size"] = len(payload)
        entries.append(
            NewcEntry(name=name, mode=fields[1], links=fields[4], data=payload, fields=fields)
        )
    if allow_size_updates:
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    trailing = b"\0" * int(manifest.get("trailing_padding_bytes") or 0)
    trailer = tuple(manifest["trailer_fields"]) if manifest.get("trailer_fields") else None
    return pack_newc(entries, trailer_fields=trailer, trailing_padding=trailing)
