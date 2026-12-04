from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from .client import ComfyVideoResult
from .result_integrity import integrity_headers, local_result_path, sha256_of_file


class ResultIntegrityTests(unittest.TestCase):
    def test_header_matches_file_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as root_name:
            root = Path(root_name)
            folder = root / "exports"
            folder.mkdir()
            payload = b"video-bytes" * 1000
            (folder / "out.mp4").write_bytes(payload)
            result = ComfyVideoResult("out.mp4", "exports", "output")
            expected = hashlib.sha256(payload).hexdigest()
            self.assertEqual(
                integrity_headers(root, result), {"X-Content-SHA256": expected}
            )
            self.assertEqual(sha256_of_file(folder / "out.mp4"), expected)

    def test_missing_or_escaping_file_gets_no_header(self) -> None:
        with tempfile.TemporaryDirectory() as root_name:
            root = Path(root_name)
            self.assertIsNone(
                local_result_path(root, ComfyVideoResult("gone.mp4", "", "output"))
            )
            self.assertEqual(
                integrity_headers(root, ComfyVideoResult("gone.mp4", "", "output")), {}
            )
            self.assertIsNone(
                local_result_path(
                    root, ComfyVideoResult("x.mp4", "../outside", "output")
                )
            )


if __name__ == "__main__":
    _ = unittest.main()
