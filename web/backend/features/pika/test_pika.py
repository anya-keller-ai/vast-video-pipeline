from __future__ import annotations

import unittest

from ...platform.comfy import ComfyPrompt
from ...platform.model_registry import model_filename
from .pika import (
    PIKA_DRAFT_TO_FULL_NODE_CLASSES,
    PIKA_MAX_REFERENCE_IMAGES,
    PIKA_REFINEMENT_KNOTS,
    PIKA_SAMPLER,
    PIKA_SIGMAS,
    build_pika_ref2va_prompt,
    pika_bundle_id,
    validate_pika_draft_metadata,
)


class PikaWorkflowTests(unittest.TestCase):
    def build(self, images: list[str] | None = None) -> ComfyPrompt:
        return build_pika_ref2va_prompt(
            "A scene", "job-1", images or ["a.png", "b.png"], None, 5.0, 7
        )

    def test_uses_pika_lora_six_step_schedule_and_lcm_sampler(self) -> None:
        graph = self.build()
        lora = graph["6"]["inputs"]
        self.assertEqual(graph["6"]["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(
            graph["3"]["inputs"]["vae_name"],
            model_filename("h3_video_vae_comfy_org_fp16"),
        )
        self.assertEqual(lora["lora_name"], model_filename("pika_h3_flex_ref2va_lora"))
        self.assertEqual(graph["8"]["inputs"]["model"], ["6", 0])
        self.assertEqual(graph["9"]["class_type"], "ManualSigmas")
        self.assertEqual(graph["9"]["inputs"]["sigmas"], PIKA_SIGMAS)
        self.assertEqual(len(PIKA_SIGMAS.split(",")), 7)
        self.assertEqual(graph["10"]["inputs"]["sampler_name"], PIKA_SAMPLER)
        self.assertEqual(graph["12"]["inputs"]["sigmas"], ["9", 0])
        self.assertEqual(graph["11"]["inputs"]["noise_seed"], 7)

    def test_no_turbo_lora_and_output_prefix_marks_pika(self) -> None:
        graph = self.build()
        self.assertNotIn("h3_ref2v_turbo", str(graph))
        prefix = graph["16"]["inputs"]["filename_prefix"]
        self.assertEqual(prefix, "workbench/jobs/job-1/pika-ref2va")

    def test_accepts_up_to_twelve_references_and_rejects_more_or_none(self) -> None:
        names = [f"{index}.png" for index in range(PIKA_MAX_REFERENCE_IMAGES)]
        _ = self.build(names)
        with self.assertRaises(ValueError):
            _ = self.build([*names, "extra.png"])
        with self.assertRaises(ValueError):
            _ = build_pika_ref2va_prompt("p", "j", [], None, 5.0, 1)

    def test_passes_audio_references_to_the_shared_reference_node(self) -> None:
        graph = build_pika_ref2va_prompt(
            "<Picture 1> <Audio 1>",
            "j",
            ["a.png"],
            None,
            5.0,
            1,
            reference_audios=["voice.wav"],
        )
        self.assertEqual(graph["50"]["class_type"], "LoadAudio")
        self.assertEqual(graph["7"]["inputs"]["ref_audios.ref_audio_0"], ["50", 0])

    def test_draft_resolution_is_available_in_pika_without_changing_steps(
        self,
    ) -> None:
        standard = build_pika_ref2va_prompt("p", "j", ["a.png"], None, 5.0, 1)
        draft = build_pika_ref2va_prompt(
            "p", "j", ["a.png"], None, 5.0, 1, resolution="draft"
        )
        self.assertEqual(draft["7"]["inputs"]["width"], 832)
        self.assertEqual(draft["7"]["inputs"]["height"], 480)
        self.assertEqual(draft["9"], standard["9"])
        self.assertEqual(draft["6"], standard["6"])

    def test_draft_to_full_refines_uploaded_video_and_keeps_its_audio(self) -> None:
        graph = build_pika_ref2va_prompt(
            "p",
            "j",
            ["a.png"],
            None,
            124 / 24,
            1,
            draft_to_full=True,
            draft_video="draft.mp4",
        )
        self.assertEqual(graph["60"]["class_type"], "LoadVideo")
        self.assertEqual(graph["60"]["inputs"]["file"], "draft.mp4")
        self.assertEqual(graph["61"]["class_type"], "GetVideoComponents")
        self.assertEqual(graph["62"]["class_type"], "EncodeVideoComponents")
        self.assertEqual(graph["62"]["inputs"]["keep_proportion"], "stretch")
        self.assertEqual(graph["63"]["class_type"], "VAEEncodeAudio")
        self.assertEqual(graph["64"]["class_type"], "WorkbenchH3PackLatents")
        self.assertEqual(graph["65"]["class_type"], "ImageScale")
        self.assertEqual(graph["65"]["inputs"]["width"], 1280)
        self.assertEqual(graph["65"]["inputs"]["height"], 736)
        self.assertEqual(graph["66"]["class_type"], "WASH3HiresLatent")
        self.assertEqual(graph["66"]["inputs"]["latent"], ["64", 0])
        self.assertEqual(graph["69"]["class_type"], "WASPikaH3FlexSampling")
        self.assertEqual(graph["69"]["inputs"]["knots"], PIKA_REFINEMENT_KNOTS)
        self.assertEqual(graph["71"]["inputs"]["latent_image"], ["66", 0])
        self.assertEqual(graph["73"]["inputs"]["audio"], ["62", 1])
        self.assertEqual(graph["16"]["inputs"]["video"], ["73", 0])
        self.assertNotIn("12", graph)

    def test_draft_input_is_separate_from_motion_reference(self) -> None:
        graph = build_pika_ref2va_prompt(
            "p",
            "j",
            ["a.png"],
            "motion.mp4",
            124 / 24,
            1,
            draft_to_full=True,
            draft_video="draft.mp4",
        )
        self.assertEqual(graph["40"]["inputs"]["file"], "motion.mp4")
        self.assertEqual(graph["60"]["inputs"]["file"], "draft.mp4")

    def test_draft_guides_use_the_hires_latent(self) -> None:
        from ..h3 import GuideFrame

        graph = build_pika_ref2va_prompt(
            "p",
            "j",
            ["a.png"],
            None,
            124 / 24,
            1,
            guides=[GuideFrame("guide.png", 12)],
            draft_to_full=True,
            draft_video="draft.mp4",
        )
        self.assertEqual(graph["90"]["inputs"]["latent"], ["66", 0])
        self.assertEqual(graph["68"]["inputs"]["conditioning"], ["90", 0])

    def test_draft_to_full_requires_an_uploaded_source_video(self) -> None:
        with self.assertRaisesRegex(ValueError, "готовый draft MP4"):
            _ = build_pika_ref2va_prompt(
                "p", "j", ["a.png"], None, 5.0, 1, draft_to_full=True
            )

    def test_draft_metadata_must_match_h3_timing_and_preserve_audio(self) -> None:
        validate_pika_draft_metadata("draft.mp4", 24.0, True, 124)
        invalid_inputs = (
            ("draft.webm", 24.0, True, 124, "MP4"),
            ("draft.mp4", 30.0, True, 124, "24 fps"),
            ("draft.mp4", 24.0, False, 124, "аудиодорожки"),
            ("draft.mp4", 24.0, True, 125, "сетк"),
        )
        for filename, frame_rate, has_audio, frame_count, message in invalid_inputs:
            with (
                self.subTest(
                    filename=filename, frame_rate=frame_rate, frame_count=frame_count
                ),
                self.assertRaisesRegex(ValueError, message),
            ):
                validate_pika_draft_metadata(
                    filename, frame_rate, has_audio, frame_count
                )

    def test_draft_to_full_is_absent_by_default(self) -> None:
        graph = self.build()
        self.assertFalse(
            set(PIKA_DRAFT_TO_FULL_NODE_CLASSES)
            & {node["class_type"] for node in graph.values()}
        )

    def test_rejects_empty_prompt_and_bad_seed(self) -> None:
        with self.assertRaises(ValueError):
            _ = build_pika_ref2va_prompt(" ", "j", ["a.png"], None, 5.0, 1)
        with self.assertRaises(ValueError):
            _ = build_pika_ref2va_prompt("p", "j", ["a.png"], None, 5.0, -1)

    def test_accepts_motion_reference_video_with_or_without_images(self) -> None:
        with_video = build_pika_ref2va_prompt("p", "j", ["a.png"], "motion.mp4", 5.0, 1)
        self.assertEqual(with_video["40"]["inputs"]["file"], "motion.mp4")
        video_only = build_pika_ref2va_prompt("p", "j", [], "motion.mp4", 5.0, 1)
        self.assertEqual(video_only["40"]["class_type"], "LoadVideo")

    def test_ref_image_size_max_is_passed_and_validated(self) -> None:
        graph = build_pika_ref2va_prompt(
            "p", "j", ["a.png"], None, 5.0, 1, ref_image_size="max"
        )
        self.assertEqual(graph["7"]["inputs"]["ref_image_size"], "max")
        self.assertEqual(self.build()["7"]["inputs"]["ref_image_size"], "match")
        with self.assertRaises(ValueError):
            _ = build_pika_ref2va_prompt(
                "p", "j", ["a.png"], None, 5.0, 1, ref_image_size="huge"
            )


class PikaModelVariantTests(unittest.TestCase):
    def test_pruned_model_is_the_default(self) -> None:
        graph = build_pika_ref2va_prompt("scene", "job", ["r.png"], None, 5.0, 1)
        self.assertEqual(
            graph["1"]["inputs"]["unet_name"],
            model_filename("h3_diffusion_ref2va_pruned_int8"),
        )
        self.assertEqual(pika_bundle_id("pruned"), "pika_h3_flex_ref2va_pruned")

    def test_pruned_variant_loads_the_pruned_transformer_with_the_same_lora(
        self,
    ) -> None:
        graph = build_pika_ref2va_prompt(
            "scene", "job", ["r.png"], None, 5.0, 1, model_variant="pruned"
        )
        self.assertEqual(
            graph["1"]["inputs"]["unet_name"],
            "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
        )
        self.assertEqual(
            graph["6"]["inputs"]["lora_name"],
            model_filename("pika_h3_flex_ref2va_lora"),
        )
        self.assertEqual(pika_bundle_id("pruned"), "pika_h3_flex_ref2va_pruned")

    def test_rejects_non_pruned_variant(self) -> None:
        with self.assertRaisesRegex(ValueError, "только pruned"):
            _ = build_pika_ref2va_prompt(
                "scene", "job", ["r.png"], None, 5.0, 1, model_variant="full"
            )
        with self.assertRaisesRegex(ValueError, "только pruned"):
            _ = pika_bundle_id("tiny")


class PikaRealismLoraTests(unittest.TestCase):
    def test_graph_and_prompt_are_unchanged_without_realism(self) -> None:
        graph = build_pika_ref2va_prompt("scene", "job", ["r.png"], None, 5.0, 1)

        self.assertNotIn("17", graph)
        self.assertEqual(graph["8"]["inputs"]["model"], ["6", 0])
        self.assertNotIn("r34l1sm", str(graph))

    def test_realism_lora_follows_pika_lora_and_feeds_the_sampler(self) -> None:
        graph = build_pika_ref2va_prompt(
            "<Picture 1> smiles", "job", ["r.png"], None, 5.0, 1, realism_strength=0.8
        )

        realism = graph["17"]
        self.assertEqual(realism["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(realism["inputs"]["model"], ["6", 0])
        self.assertEqual(
            realism["inputs"]["lora_name"],
            "h3-realism-people-t2v-i2v-r2v.safetensors",
        )
        self.assertEqual(realism["inputs"]["strength_model"], 0.8)
        self.assertEqual(graph["8"]["inputs"]["model"], ["17", 0])
        self.assertIn("r34l1sm, <Picture 1> smiles", str(graph))

    def test_existing_trigger_is_not_duplicated(self) -> None:
        graph = build_pika_ref2va_prompt(
            "r34l1sm, a face", "job", ["r.png"], None, 5.0, 1, realism_strength=1.0
        )

        self.assertEqual(str(graph).count("r34l1sm"), 1)

    def test_draft_to_full_guider_uses_the_realism_model(self) -> None:
        graph = build_pika_ref2va_prompt(
            "scene",
            "job",
            ["r.png"],
            None,
            5.0,
            1,
            draft_to_full=True,
            draft_video="draft.mp4",
            realism_strength=0.6,
        )

        self.assertEqual(graph["68"]["inputs"]["model"], ["17", 0])

    def test_rejects_unknown_realism_strength(self) -> None:
        with self.assertRaisesRegex(ValueError, "0.6, 0.8 или 1.0"):
            _ = build_pika_ref2va_prompt(
                "scene", "job", ["r.png"], None, 5.0, 1, realism_strength=0.5
            )
