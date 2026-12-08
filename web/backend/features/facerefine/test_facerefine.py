from __future__ import annotations

import unittest
from typing import cast

from .facerefine import FaceRefineRequest, build_facerefine_ui_workflow


def request(**overrides: object) -> FaceRefineRequest:
    values: dict[str, object] = {
        "video_path": "/in/clip.mp4",
        "character_filename": "face.png",
        "prompt": "a woman turns her head",
        "seed": 7,
        "output_prefix": "video/FaceRefined/job",
        "diffusion_model": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
        "text_encoder": "qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
        "video_vae": "minimax_h3_video_vae_fp16.safetensors",
        "audio_vae": "minimax_h3_audio_vae_fp32.safetensors",
        "lora": "pika_h3_flex_fl2va_comfy_bf16.safetensors",
    }
    values.update(overrides)
    return FaceRefineRequest(**values)  # pyright: ignore[reportArgumentType]


def widgets(workflow: dict[str, object], node_id: str) -> object:
    for raw in cast(list[object], workflow["nodes"]):
        node = cast(dict[str, object], raw)
        if str(node["id"]) == node_id:
            return node["widgets_values"]
    raise AssertionError(node_id)


class FaceRefineWorkflowTests(unittest.TestCase):
    def test_retunes_sampling_for_pika_and_keeps_face_selection(self) -> None:
        workflow = build_facerefine_ui_workflow(request())

        self.assertEqual(widgets(workflow, "15"), ["lcm"])
        self.assertEqual(cast(list[object], widgets(workflow, "16"))[1], 6)
        self.assertEqual(
            cast(list[object], widgets(workflow, "12"))[0],
            "pika_h3_flex_fl2va_comfy_bf16.safetensors",
        )
        self.assertEqual(cast(list[object], widgets(workflow, "2"))[12], "largest_face")

    def test_fills_inputs_and_builds_each_graph_from_the_template(self) -> None:
        first = build_facerefine_ui_workflow(request())
        second = build_facerefine_ui_workflow(request(seed=8, prompt="other"))

        video = cast(dict[str, object], widgets(first, "1"))
        self.assertEqual(video["video"], "/in/clip.mp4")
        self.assertEqual(cast(list[object], widgets(first, "6"))[0], "face.png")
        self.assertEqual(
            cast(list[object], widgets(first, "9"))[0], "a woman turns her head"
        )
        self.assertEqual(cast(list[object], widgets(first, "17"))[0], 7)
        self.assertEqual(cast(list[object], widgets(second, "17"))[0], 8)

    def test_rejects_empty_prompt_and_out_of_range_seed(self) -> None:
        with self.assertRaisesRegex(ValueError, "промт"):
            _ = build_facerefine_ui_workflow(request(prompt=" "))
        with self.assertRaisesRegex(ValueError, "seed"):
            _ = build_facerefine_ui_workflow(request(seed=-1))


if __name__ == "__main__":
    _ = unittest.main()
