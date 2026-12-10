import json
import stat
import tempfile
import unittest
from pathlib import Path

from routerlab.cpio import (
    NewcEntry,
    extract_newc,
    pack_newc,
    parse_newc,
    rebuild_newc_from_tree,
    roundtrip_newc,
)


def record(name: str, payload: bytes = b"", mode: int = stat.S_IFREG | 0o644, links: int = 1) -> bytes:
    raw_name = name.encode() + b"\0"
    fields = (1, mode, 0, 0, links, 0, len(payload), 0, 0, 0, 0, len(raw_name), 0)
    header = b"070701" + b"".join(f"{value:08X}".encode() for value in fields) + raw_name
    return header + (b"\0" * ((-len(header)) % 4)) + payload + (b"\0" * ((-len(payload)) % 4))


def archive(*records: bytes) -> bytes:
    return b"".join(records) + record("TRAILER!!!", mode=0, links=1)


class CpioTests(unittest.TestCase):
    def test_extract_regular_symlink_and_manifest(self) -> None:
        data = archive(
            record("folder", mode=stat.S_IFDIR | 0o755),
            record("folder/file", b"hello"),
            record("link", b"folder/file", mode=stat.S_IFLNK | 0o777),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "output"
            result = extract_newc(data, root)
            self.assertEqual((root / "folder/file").read_bytes(), b"hello")
            self.assertTrue((root / "link").is_symlink())
            self.assertEqual((root / "link").readlink().as_posix(), "folder/file")
            self.assertEqual(result["symlinks"], 1)
            rebuilt = rebuild_newc_from_tree(root)
            self.assertEqual(rebuilt, data)

    def test_rejects_traversal(self) -> None:
        for name in ("../bad", "/tmp/bad", "a/../bad", "a\\bad"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                parse_newc(archive(record(name)))

    def test_rejects_absolute_symlink_materialization(self) -> None:
        data = archive(record("evil", b"/etc/passwd", mode=stat.S_IFLNK | 0o777))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "output"
            result = extract_newc(data, root)
            self.assertFalse((root / "evil").exists())
            self.assertEqual(result["skipped_entries"][0]["path"], "evil")
            # Manifest still enables exact rebuild.
            self.assertEqual(rebuild_newc_from_tree(root), data)

    def test_roundtrip_preserves_bytes(self) -> None:
        data = archive(
            record("dir", mode=stat.S_IFDIR | 0o755),
            record("dir/a", b"abc"),
            record("link", b"target", mode=stat.S_IFLNK | 0o777),
        )
        rebuilt, stats = roundtrip_newc(data)
        self.assertTrue(stats["exact_match"])
        self.assertEqual(rebuilt, data)

    def test_pack_uses_preserved_fields(self) -> None:
        entry = NewcEntry(
            name="x",
            mode=stat.S_IFREG | 0o600,
            links=1,
            data=b"z",
            fields=(9, stat.S_IFREG | 0o600, 0, 0, 1, 0, 1, 0, 0, 0, 0, 2, 0),
        )
        blob = pack_newc([entry])
        self.assertTrue(blob.startswith(b"070701"))
        self.assertIn(b"x\0", blob)

    def test_manifest_json_shape(self) -> None:
        data = archive(record("a", b"1"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "output"
            extract_newc(data, root)
            manifest = json.loads((root / "cpio-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["schema_version"], 1)
            self.assertEqual(manifest["entries"][0]["name"], "a")


if __name__ == "__main__":
    unittest.main()
