"""Shared, bounded inspection of explicitly selected firmware samples."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile


@dataclass(frozen=True)
class Sample:
    kind: str
    size: int
    sha256: str


def identify(path: Path, samples: tuple[Sample, ...]) -> Sample:
    if not path.is_file():
        raise ValueError("input must be a regular file")
    size = path.stat().st_size
    candidates = [sample for sample in samples if sample.size == size]
    if candidates:
        with path.open("rb") as source:
            digest = sha256()
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        for sample in candidates:
            if digest.hexdigest() == sample.sha256:
                return sample
    raise ValueError("input does not match a recorded sample for the selected device")


def inspect_zip(path: Path, member: str) -> dict:
    with ZipFile(path) as archive:
        with archive.open(member) as source:
            digest = sha256()
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        return {
            "members": [
                {"name": entry.filename, "bytes": entry.file_size}
                for entry in archive.infolist()
            ],
            "image_sha256": digest.hexdigest(),
        }


def write_partition(destination: Path, data: bytes) -> dict:
    with destination.open("xb") as output:
        output.write(data)
    destination.chmod(0o600)
    return {"path": destination.name, "bytes": len(data), "sha256": sha256(data).hexdigest()}
