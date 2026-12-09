from __future__ import annotations

import unittest

from .workflow import (
    H3_GENERATION_CONFIG,
    H3_MAX_GENERATION_SECONDS,
    H3_MIN_GENERATION_SECONDS,
    build_h3_ref2v_prompt,
    h3_frame_count_for_duration,
)


class H3WorkflowTests(unittest.TestCase):
    def test_builds_base_reference_workflow_at_fixed_production_resolution(
        self,
    ) -> None:
        prompt = build_h3_ref2v_prompt(
            "A cinematic scene with <Picture 1> and <Video 1>",
            "job-1",
            ["image-1.png", "image-2.png"],
            "reference.mp4",
            7.0,
            42,
        )

        self.assertEqual(prompt["1"]["class_type"], "UNETLoaderDisTorch2MultiGPU")
        self.assertEqual(
            prompt["1"]["inputs"]["unet_name"],
            "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
        )
        self.assertEqual(
            prompt["1"]["inputs"]["expert_mode_allocations"],
            H3_GENERATION_CONFIG.base.allocation,
        )
        self.assertNotIn("6", prompt)
        self.assertEqual(prompt["7"]["class_type"], "MiniMaxH3ReferenceToVideo")
        self.assertEqual(prompt["7"]["inputs"]["ref_images.ref_image_0"], ["21", 0])
        self.assertEqual(prompt["7"]["inputs"]["ref_images.ref_image_1"], ["22", 0])
        self.assertEqual(prompt["7"]["inputs"]["ref_videos.ref_video_0"], ["41", 0])
        self.assertEqual(
            prompt["7"]["inputs"]["ref_video_audios.ref_video_audio_0"], ["41", 1]
        )
        self.assertEqual(prompt["7"]["inputs"]["width"], 1280)
        self.assertEqual(prompt["7"]["inputs"]["height"], 736)
        self.assertEqual(prompt["7"]["inputs"]["length"], 175)
        self.assertEqual(prompt["8"]["inputs"]["model"], ["5", 0])
        self.assertEqual(prompt["9"]["inputs"]["steps"], 20)
        self.assertEqual(prompt["15"]["inputs"]["fps"], 24.0)
        self.assertEqual(prompt["16"]["inputs"]["format"], "mp4")
        self.assertEqual(prompt["16"]["inputs"]["format.codec"], "h264")
        self.assertEqual(prompt["16"]["inputs"]["format.codec.encoding"], "auto")
        self.assertNotIn("codec", prompt["16"]["inputs"])

    def test_uses_base_model_without_lora_and_with_twenty_steps(self) -> None:
        prompt = build_h3_ref2v_prompt("scene", "job-2", [], None, 5.0, 42)

        self.assertNotIn("6", prompt)
        self.assertEqual(prompt["7"]["inputs"]["length"], 124)
        self.assertEqual(prompt["8"]["inputs"]["model"], ["5", 0])
        self.assertEqual(prompt["9"]["inputs"]["model"], ["5", 0])
        self.assertEqual(prompt["9"]["inputs"]["steps"], 20)
        self.assertEqual(prompt["10"]["inputs"]["sampler_name"], "res_multistep")

    def test_supports_nine_reference_images(self) -> None:
        images = [f"image-{index}.png" for index in range(1, 10)]
        prompt = build_h3_ref2v_prompt("<Picture 9>", "job-3", images, None, 5.0, 1)

        self.assertEqual(prompt["7"]["inputs"]["ref_images.ref_image_8"], ["29", 0])
        self.assertNotIn("40", prompt)

    def test_rejects_more_than_nine_reference_images(self) -> None:
        with self.assertRaisesRegex(ValueError, "9 изображений"):
            _ = build_h3_ref2v_prompt(
                "scene", "job-4", ["image.png"] * 10, None, 5.0, 1
            )

    def test_wires_standalone_audio_references_through_load_audio_nodes(self) -> None:
        prompt = build_h3_ref2v_prompt(
            "<Audio 1> <Audio 2>",
            "job-5",
            [],
            None,
            5.0,
            1,
            reference_audios=["voice.wav", "music.mp3"],
        )

        self.assertEqual(prompt["50"]["class_type"], "LoadAudio")
        self.assertEqual(prompt["50"]["inputs"]["audio"], "voice.wav")
        self.assertEqual(prompt["7"]["inputs"]["ref_audios.ref_audio_0"], ["50", 0])
        self.assertEqual(prompt["7"]["inputs"]["ref_audios.ref_audio_1"], ["51", 0])
        self.assertNotIn("52", prompt)

    def test_rejects_more_than_three_audio_references(self) -> None:
        with self.assertRaisesRegex(ValueError, "3 аудио"):
            _ = build_h3_ref2v_prompt(
                "scene", "job-6", [], None, 5.0, 1, reference_audios=["a.wav"] * 4
            )

    def test_snaps_requested_duration_up_to_model_frame_grid(self) -> None:
        self.assertEqual(h3_frame_count_for_duration(H3_MIN_GENERATION_SECONDS), 124)
        self.assertEqual(h3_frame_count_for_duration(7.0), 175)
        self.assertEqual(h3_frame_count_for_duration(H3_MAX_GENERATION_SECONDS), 362)
        self.assertEqual(h3_frame_count_for_duration(5.5), 141)

    def test_draft_resolution_changes_only_the_frame_size(self) -> None:
        standard = build_h3_ref2v_prompt("scene", "j", [], None, 5.0, 1)
        draft = build_h3_ref2v_prompt(
            "scene", "j", [], None, 5.0, 1, resolution="draft"
        )

        self.assertEqual(standard["7"]["inputs"]["width"], 1280)
        self.assertEqual(standard["7"]["inputs"]["height"], 736)
        self.assertEqual(draft["7"]["inputs"]["width"], 832)
        self.assertEqual(draft["7"]["inputs"]["height"], 480)
        self.assertEqual(
            draft["7"]["inputs"]["length"], standard["7"]["inputs"]["length"]
        )
        self.assertEqual(draft["9"], standard["9"])

    def test_rejects_unknown_resolution(self) -> None:
        with self.assertRaisesRegex(ValueError, "standard или draft"):
            _ = build_h3_ref2v_prompt("scene", "j", [], None, 5.0, 1, resolution="4k")

    def test_every_frame_grid_duration_maps_to_itself(self) -> None:
        for frames in range(124, 363, 17):
            with self.subTest(frames=frames):
                self.assertEqual(h3_frame_count_for_duration(frames / 24), frames)

    def test_generation_length_does_not_depend_on_reference_video_duration(
        self,
    ) -> None:
        without_reference = build_h3_ref2v_prompt("scene", "job-5", [], None, 8.0, 1)
        with_reference = build_h3_ref2v_prompt(
            "scene", "job-6", [], "reference.mp4", 8.0, 1
        )

        self.assertEqual(
            without_reference["7"]["inputs"]["length"],
            with_reference["7"]["inputs"]["length"],
        )

    def test_rejects_generation_durations_outside_range_or_non_finite(self) -> None:
        for duration in (4.99, 15.1, float("nan"), float("inf")):
            with (
                self.subTest(duration=duration),
                self.assertRaises(ValueError),
            ):
                _ = h3_frame_count_for_duration(duration)


if __name__ == "__main__":
    _ = unittest.main()
