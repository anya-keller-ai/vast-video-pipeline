from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_PLAN_PATH = (
    Path(__file__).resolve().parents[1]
    / "comfy_nodes"
    / "workbench_relayvsr"
    / "plan.py"
)
_PLAN_SPEC = importlib.util.spec_from_file_location("relayvsr_plan", _PLAN_PATH)
assert _PLAN_SPEC is not None and _PLAN_SPEC.loader is not None
_PLAN = importlib.util.module_from_spec(_PLAN_SPEC)
sys.modules["relayvsr_plan"] = _PLAN
_PLAN_SPEC.loader.exec_module(_PLAN)
relay_decode_windows = _PLAN.relay_decode_windows


class RelayVsrDecodePlanTests(unittest.TestCase):
    def test_windows_emit_each_output_frame_once(self) -> None:
        windows = tuple(relay_decode_windows((0, 3, 7)))

        self.assertEqual(
            [
                (window.first_frame, window.last_frame, window.first_output_frame)
                for window in windows
            ],
            [(0, 3, 0), (3, 7, 4)],
        )
        output_frames = [
            frame
            for window in windows
            for frame in range(window.first_output_frame, window.last_frame + 1)
        ]
        self.assertEqual(output_frames, list(range(8)))

    def test_single_frame_video_has_one_output_window(self) -> None:
        windows = tuple(relay_decode_windows((0,)))

        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0].first_output_frame, 0)
        self.assertEqual(windows[0].last_frame, 0)

    def test_rejects_empty_nonzero_start_and_repeated_keyframes(self) -> None:
        for keyframes in ((), (1, 3), (0, 2, 2)):
            with self.subTest(keyframes=keyframes), self.assertRaises(ValueError):
                _ = tuple(relay_decode_windows(keyframes))


if __name__ == "__main__":
    _ = unittest.main()
