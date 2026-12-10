"""Backward-compatible entry point; canonical tests live under tests/. """

import unittest

from tests.test_cpio import CpioTests  # noqa: F401


if __name__ == "__main__":
    unittest.main()
