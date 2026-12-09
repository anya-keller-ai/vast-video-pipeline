from __future__ import annotations

import io
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from comfy_nodes.workbench_video import (
    VideoInfo,
    build_h264_command,
    encode_frames,
    parse_ffprobe,
)


class _Pipe:
    def __init__(self, value: bytes = b"") -> None:
        self._source = io.BytesIO(value)
        self.writes: list[bytes] = []
        self.closed = False

    def write(self, value: bytes) -> int:
        self.writes.append(value)
        return len(value)

    def read(self) -> bytes:
        return self._source.read()

    def close(self) -> None:
        self.closed = True


class _Process:
    def __init__(self, return_code: int = 0, stderr: bytes = b"") -> None:
        self.stdin = _Pipe()
        self.stderr = _Pipe(stderr)
        self.return_code: int | None = None
        self.final_return_code = return_code
        self.kill_calls = 0
        self.wait_calls = 0

    def poll(self) -> int | None:
        return self.return_code

    def kill(self) -> None:
        self.kill_calls += 1
        self.return_code = -9

    def wait(self) -> int:
        self.wait_calls += 1
        if self.return_code is None:
            self.return_code = self.final_return_code
        return self.return_code


class RelayVsrStreamingTests(unittest.TestCase):
    def test_ffprobe_metadata_keeps_rational_fps_and_audio(self) -> None:
        info = parse_ffprobe(
            {
                "streams": [
                    {
                        "codec_type": "video",
                        "width": 1280,
                        "height": 720,
                        "avg_frame_rate": "24000/1001",
                        "nb_frames": "362",
                        "color_space": "bt709",
                    },
                    {"codec_type": "audio"},
                ]
            }
        )

        self.assertEqual(info.fps, Fraction(24000, 1001))
        self.assertEqual(info.estimated_frames, 362)
        self.assertTrue(info.has_audio)
        self.assertEqual(info.color_matrix, "bt709")

    def test_ffmpeg_command_preserves_fps_audio_and_h264(self) -> None:
        info = VideoInfo(1280, 720, Fraction(24000, 1001), 362, True, "bt709")

        command = build_h264_command(
            "ffmpeg", "source.mp4", "target.mp4", info, 5120, 2880, 18
        )

        self.assertEqual(command[0], "ffmpeg")
        self.assertIn("24000/1001", command)
        self.assertIn("1:a:0", command)
        self.assertIn("libx264", command)
        self.assertIn("+faststart", command)
        self.assertIn("passthrough", command)
        self.assertIn("bt709", command)

    def test_ffmpeg_command_omits_audio_input_when_source_has_none(self) -> None:
        info = VideoInfo(640, 480, Fraction(30, 1), None, False, "bt601")

        command = build_h264_command(
            "ffmpeg", "source.mp4", "target.mp4", info, 1280, 960, 18
        )

        self.assertNotIn("1:a:0", command)
        self.assertEqual(command.count("-i"), 1)

    def test_encoder_writes_one_frame_at_a_time_in_order(self) -> None:
        process = _Process()
        with patch(
            "comfy_nodes.workbench_video.streaming.subprocess.Popen",
            return_value=process,
        ) as popen:
            written = encode_frames(
                (bytes([value]) for value in (1, 2, 3)),
                ("ffmpeg",),
                Path("unused.mp4"),
                expected_frames=3,
                frame_bytes=1,
            )

        self.assertEqual(written, 3)
        self.assertEqual(process.stdin.writes, [b"\x01", b"\x02", b"\x03"])
        self.assertTrue(process.stdin.closed)
        popen.assert_called_once()

    def test_decoder_failure_kills_encoder_and_removes_partial_output(self) -> None:
        process = _Process()
        target = Path("unused.mp4")

        def broken_frames():
            yield b"a"
            raise RuntimeError("decode failed")

        with (
            patch(
                "comfy_nodes.workbench_video.streaming.subprocess.Popen",
                return_value=process,
            ),
            patch.object(Path, "unlink") as unlink,
            self.assertRaisesRegex(RuntimeError, "decode failed"),
        ):
            _ = encode_frames(
                broken_frames(), ("ffmpeg",), target, expected_frames=2, frame_bytes=1
            )

        self.assertEqual(process.kill_calls, 1)
        unlink.assert_called_once_with(missing_ok=True)

    def test_wrong_frame_size_cleans_up_partial_output(self) -> None:
        process = _Process()
        target = Path("unused.mp4")

        with (
            patch(
                "comfy_nodes.workbench_video.streaming.subprocess.Popen",
                return_value=process,
            ),
            patch.object(Path, "unlink") as unlink,
            self.assertRaisesRegex(RuntimeError, "ожидалось 2"),
        ):
            _ = encode_frames(
                (b"bad",), ("ffmpeg",), target, expected_frames=1, frame_bytes=2
            )

        self.assertEqual(process.kill_calls, 1)
        unlink.assert_called_once_with(missing_ok=True)

    def test_ffmpeg_failure_reports_stderr_and_removes_partial_output(self) -> None:
        process = _Process(return_code=1, stderr=b"encode failed")
        target = Path("unused.mp4")

        with (
            patch(
                "comfy_nodes.workbench_video.streaming.subprocess.Popen",
                return_value=process,
            ),
            patch.object(Path, "unlink") as unlink,
            self.assertRaisesRegex(RuntimeError, "encode failed"),
        ):
            _ = encode_frames(
                (b"a",), ("ffmpeg",), target, expected_frames=1, frame_bytes=1
            )

        unlink.assert_called_once_with(missing_ok=True)


if __name__ == "__main__":
    _ = unittest.main()
