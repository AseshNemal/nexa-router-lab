"""Extract regular files from the bounded SVR4 newc format."""

from pathlib import Path
import re
import stat
import unicodedata


def extract_newc(data: bytes, destination: Path) -> dict:
    destination.mkdir(mode=0o700)
    offset = 0
    seen = set()
    files = []
    directories = 0
    skipped = []
    while offset + 110 <= len(data):
        header = data[offset:offset + 110]
        if not re.fullmatch(rb"070701[0-9a-fA-F]{104}", header):
            raise ValueError("invalid newc header")
        fields = [int(header[i:i + 8], 16) for i in range(6, 110, 8)]
        mode, links, size, name_size = (fields[i] for i in (1, 4, 6, 11))
        name_end = offset + 110 + name_size
        start = (name_end + 3) & ~3
        end = start + size
        raw_name = data[offset + 110:name_end]
        if not 1 <= name_size <= 4096 or end > len(data) or not raw_name.endswith(b"\0"):
            raise ValueError("newc entry exceeds archive bounds")
        name = raw_name[:-1].decode()
        offset = (end + 3) & ~3
        if name == "TRAILER!!!":
            if size or offset > len(data) or data[offset:].strip(b"\0"):
                raise ValueError("unexpected data after newc trailer")
            return {
                "regular_files": len(files),
                "directories": directories,
                "files": files,
                "skipped_entries": skipped,
            }
        if name == "." and stat.S_ISDIR(mode) and size == 0:
            continue
        parts = name.split("/")
        if any(part in ("", ".", "..") for part in parts) or any(
            ord(char) < 32 or char == "\\" for char in name
        ):
            raise ValueError("unsafe newc entry path")
        identity = unicodedata.normalize("NFD", name).casefold()
        if identity in seen:
            raise ValueError("duplicate or case-colliding newc entry")
        seen.add(identity)
        target = destination.joinpath(*parts)
        if stat.S_ISDIR(mode) and size == 0:
            target.mkdir(parents=True, exist_ok=True, mode=0o700)
            directories += 1
        elif stat.S_ISREG(mode) and links == 1:
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with target.open("xb") as output:
                output.write(memoryview(data)[start:end])
            target.chmod(0o600)
            files.append(name)
        else:
            entry = {"path": name, "type_bits": oct(stat.S_IFMT(mode)), "link_count": links}
            if stat.S_ISLNK(mode):
                entry["link_target"] = data[start:end].decode(errors="replace")
            skipped.append(entry)
    raise ValueError("missing newc trailer")
