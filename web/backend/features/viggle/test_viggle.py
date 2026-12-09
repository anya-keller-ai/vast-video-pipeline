from __future__ import annotations

import unittest

from .viggle import (
    ViggleModelFiles,
    ViggleRequest,
    build_viggle_comfy_prompt,
    load_viggle_workflow,
)


def request(**overrides: object) -> ViggleRequest:
    values: dict[str, object] = {
        "mode": "swap",
        "width": 832,
        "height": 480,
        "frames": 124,
        "seed": 0,
        "prompt": "subject_definitions: <Video 1> is the source.",
        "pins": (12, 96),
        "refs": ("a.png", "b.png"),
        "source": "source.mp4",
    }
    values.update(overrides)
    return ViggleRequest(**values)  # pyright: ignore[reportArgumentType]


class ViggleRequestTests(unittest.TestCase):
    def test_accepts_the_documented_settings(self) -> None:
        request().validate()

    def test_rejects_invalid_requests(self) -> None:
        cases = (
            ({"mode": "remove"}, "swap или edit"),
            ({"width": 640, "height": 360}, "разрешение 832×480"),
            ({"width": 1344, "height": 768}, "разрешение 832×480"),
            ({"frames": 100}, r"17n\+5"),
            ({"frames": 350}, r"17n\+5"),
            ({"refs": ()}, "от 1 до 4"),
            ({"pins": (12,)}, "один pin"),
            ({"pins": (12, 400)}, "вне диапазона"),
            ({"prompt": "  "}, "промт"),
        )
        for overrides, message in cases:
            with (
                self.subTest(overrides=overrides),
                self.assertRaisesRegex(ValueError, message),
            ):
                request(**overrides).validate()


class ViggleComfyPromptTests(unittest.TestCase):
    def test_fills_the_pinned_workflow_by_class(self) -> None:
        graph = build_viggle_comfy_prompt(
            request(),
            "source.mp4",
            ("a.png", "b.png"),
            "viggle_remake/swap/job",
            ViggleModelFiles(
                "minimax_h3_int8.safetensors",
                "qwen_int8.safetensors",
                "video_fp16.safetensors",
                "audio_fp32.safetensors",
            ),
        )

        conditioning = next(
            node["inputs"]
            for node in graph.values()
            if node["class_type"] == "RemakeConditioning"
        )
        self.assertEqual(conditioning["frames"], 124)
        self.assertEqual(conditioning["short_edge"], 480)
        self.assertEqual(conditioning["pins"], "12,96")
        self.assertEqual(conditioning["ref_1"], ["ref_image_1", 0])
        self.assertEqual(conditioning["ref_2"], ["ref_image_2", 0])
        self.assertNotIn("ref_3", conditioning)
        load_video = next(
            n["inputs"] for n in graph.values() if n["class_type"] == "LoadVideo"
        )
        self.assertEqual(load_video["file"], "source.mp4")
        self.assertEqual(
            next(
                n["inputs"]["unet_name"]
                for n in graph.values()
                if n["class_type"] == "UNETLoader"
            ),
            "minimax_h3_int8.safetensors",
        )
        self.assertNotIn(
            "LoraLoaderBypassModelOnly", [n["class_type"] for n in graph.values()]
        )

    def test_edit_uses_its_own_sigmas_and_the_template_is_not_mutated(self) -> None:
        before = load_viggle_workflow("edit")
        graph = build_viggle_comfy_prompt(
            request(mode="edit", pins=()),
            "source.mp4",
            ("a.png", "b.png"),
            "p",
            ViggleModelFiles(
                "minimax_h3_int8.safetensors",
                "qwen_int8.safetensors",
                "video_fp16.safetensors",
                "audio_fp32.safetensors",
            ),
        )

        sigmas = next(
            n["inputs"]["sigmas"]
            for n in graph.values()
            if n["class_type"] == "ManualSigmas"
        )
        self.assertEqual(
            sigmas, "1.0, 0.983607, 0.96, 0.923077, 0.857143, 0.705882, 0.0"
        )
        self.assertEqual(load_viggle_workflow("edit"), before)


if __name__ == "__main__":
    import unittest as _u

    _u.main()
