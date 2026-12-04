from __future__ import annotations

import json
import unittest
from typing import cast

from ...platform.config import PROJECT_ROOT
from ...platform.model_registry import model_filename
from .workflow import (
    SEEDVR2_MODEL,
    SEEDVR2_MODEL_ASSETS,
    build_seedvr2_prompt,
    seedvr2_target_resolution,
)


class SeedVR2WorkflowTests(unittest.TestCase):
    def test_builds_7b_sharp_x2_workflow_and_preserves_audio(self) -> None:
        prompt = build_seedvr2_prompt("job-8", "source.mp4", 2, 1_080)

        self.assertEqual(prompt["3"]["inputs"]["model"], SEEDVR2_MODEL)
        self.assertEqual(prompt["5"]["inputs"]["resolution"], 2_160)
        self.assertEqual(prompt["5"]["inputs"]["batch_size"], 1)
        self.assertEqual(prompt["6"]["inputs"]["audio"], ["2", 1])
        self.assertEqual(prompt["7"]["inputs"]["format"], "mp4")
        self.assertEqual(prompt["7"]["inputs"]["format.codec"], "h264")
        self.assertEqual(prompt["7"]["inputs"]["format.codec.encoding"], "auto")
        self.assertNotIn("codec", prompt["7"]["inputs"])

    def test_builds_x4_workflow_with_single_frame_batches(self) -> None:
        prompt = build_seedvr2_prompt("job-9", "source.mp4", 4, 1_080)

        self.assertEqual(prompt["5"]["inputs"]["resolution"], 4_320)
        self.assertEqual(prompt["5"]["inputs"]["batch_size"], 1)

    def test_static_example_uses_single_frame_batches(self) -> None:
        example_path = PROJECT_ROOT / "workflows" / "seedvr2-sharp-video-example.json"
        raw_workflow = cast(
            object, json.loads(example_path.read_text(encoding="utf-8"))
        )
        if not isinstance(raw_workflow, dict):
            self.fail("SeedVR2 example must be a JSON object.")
        workflow = cast(dict[str, object], raw_workflow)
        raw_nodes = workflow.get("nodes")
        if not isinstance(raw_nodes, list):
            self.fail("SeedVR2 example must contain a nodes list.")

        batch_sizes: list[object] = []
        for raw_node in cast(list[object], raw_nodes):
            if not isinstance(raw_node, dict):
                continue
            node = cast(dict[str, object], raw_node)
            if node.get("type") != "SeedVR2VideoUpscaler":
                continue
            raw_values = node.get("widgets_values")
            if isinstance(raw_values, list):
                values = cast(list[object], raw_values)
                if len(values) > 4:
                    batch_sizes.append(values[4])

        self.assertEqual(batch_sizes, [1])

    def test_rounds_target_resolution_to_even_pixel_count(self) -> None:
        self.assertEqual(seedvr2_target_resolution(721, 2), 1_442)

    def test_rejects_invalid_scale_and_excessive_resolution(self) -> None:
        with self.assertRaisesRegex(ValueError, "x2 и x4"):
            _ = seedvr2_target_resolution(1_080, 3)
        with self.assertRaisesRegex(ValueError, "16384"):
            _ = seedvr2_target_resolution(4_100, 4)


class SeedVr2ModelSelectionTests(unittest.TestCase):
    def test_each_model_key_uses_its_own_locked_file(self) -> None:
        names = set()
        for key, asset_id in SEEDVR2_MODEL_ASSETS.items():
            prompt = build_seedvr2_prompt("j", "v.mp4", 2, 1_080, model_key=key)
            self.assertEqual(prompt["3"]["inputs"]["model"], model_filename(asset_id))
            self.assertEqual(prompt["3"]["inputs"]["blocks_to_swap"], 0)
            names.add(prompt["3"]["inputs"]["model"])
        self.assertEqual(len(names), 3)

    def test_default_is_sharp_7b_and_unknown_key_is_rejected(self) -> None:
        default = build_seedvr2_prompt("j", "v.mp4", 2, 1_080)
        self.assertEqual(default["3"]["inputs"]["model"], SEEDVR2_MODEL)
        with self.assertRaises(ValueError):
            build_seedvr2_prompt("j", "v.mp4", 2, 1_080, model_key="13b")


class SeedVr2BatchTests(unittest.TestCase):
    def test_batch_size_and_overlap_are_passed(self) -> None:
        prompt = build_seedvr2_prompt(
            "j", "v.mp4", 2, 1_080, batch_size=5, temporal_overlap=2
        )
        self.assertEqual(prompt["5"]["inputs"]["batch_size"], 5)
        self.assertEqual(prompt["5"]["inputs"]["temporal_overlap"], 2)

    def test_rejects_invalid_batch_size_and_overlap(self) -> None:
        for batch, overlap in ((2, 0), (0, 0), (37, 0), (5, 5), (5, -1), (1, 1)):
            with (
                self.subTest(batch=batch, overlap=overlap),
                self.assertRaises(ValueError),
            ):
                build_seedvr2_prompt(
                    "j", "v.mp4", 2, 1_080, batch_size=batch, temporal_overlap=overlap
                )


if __name__ == "__main__":
    _ = unittest.main()
