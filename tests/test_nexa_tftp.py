import importlib.util
import tempfile
import threading
import time
import unittest
from pathlib import Path
import socket


def _load_tftp():
    path = Path(__file__).resolve().parents[1] / "tools" / "nexa-tftp-serve.py"
    spec = importlib.util.spec_from_file_location("nexa_tftp_serve", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class NexaTftpTests(unittest.TestCase):
    def test_rrq_roundtrip(self) -> None:
        tftp = _load_tftp()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = b"nexa-stage-" + (b"x" * 600)
            (root / "pkg.bin").write_bytes(payload)

            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
            probe.close()

            stop = {"done": False}

            def run() -> None:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.bind(("127.0.0.1", port))
                sock.settimeout(2.0)
                try:
                    packet, addr = sock.recvfrom(516)
                    name = tftp._parse_rrq(packet)
                    self.assertEqual(name, "pkg.bin")
                    data = (root / name).read_bytes()
                    block = 1
                    offset = 0
                    while True:
                        chunk = data[offset : offset + tftp.BLOCK_SIZE]
                        sock.sendto(tftp._u16(tftp.DATA) + tftp._u16(block) + chunk, addr)
                        ack, _ = sock.recvfrom(516)
                        self.assertEqual(int.from_bytes(ack[0:2], "big"), tftp.ACK)
                        if len(chunk) < tftp.BLOCK_SIZE:
                            break
                        offset += tftp.BLOCK_SIZE
                        block += 1
                finally:
                    sock.close()
                    stop["done"] = True

            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            time.sleep(0.05)

            client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            client.settimeout(2.0)
            rrq = tftp._u16(tftp.RRQ) + b"pkg.bin\0octet\0"
            client.sendto(rrq, ("127.0.0.1", port))
            received = bytearray()
            expected_block = 1
            while True:
                packet, addr = client.recvfrom(516)
                self.assertEqual(int.from_bytes(packet[0:2], "big"), tftp.DATA)
                block = int.from_bytes(packet[2:4], "big")
                self.assertEqual(block, expected_block)
                chunk = packet[4:]
                received.extend(chunk)
                client.sendto(tftp._u16(tftp.ACK) + tftp._u16(block), addr)
                if len(chunk) < tftp.BLOCK_SIZE:
                    break
                expected_block += 1
            client.close()
            thread.join(timeout=2)
            self.assertEqual(bytes(received), payload)
            self.assertTrue(stop["done"])


if __name__ == "__main__":
    unittest.main()
