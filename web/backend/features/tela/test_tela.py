from __future__ import annotations

import unittest
from pathlib import Path

from .tela import (
    TelaPikaRender,
    build_tela_pika_args,
    pika_tela_bundle_id,
    tela_prompt_text,
    tela_status_line,
)

MODEL_ROOT = Path("/models")


def render(**overrides: object) -> TelaPikaRender:
    values: dict[str, object] = {
        "prompt": "<Picture 1> walks.",
        "reference_images": (Path("/in/a.png"),),
        "reference_video": None,
        "reference_audios": (),
        "duration_seconds": 5.0,
        "resolution": "standard",
        "seed": 42,
        "ref_image_size": "match",
        "model_variant": "pruned",
        "realism_strength": None,
    }
    values.update(overrides)
    return TelaPikaRender(**values)  # pyright: ignore[reportArgumentType]


def args_for(**overrides: object) -> list[str]:
    return build_tela_pika_args(
        Path("/opt/tela/bin/tela"),
        MODEL_ROOT,
        render(**overrides),
        Path("/in/prompt.txt"),
        Path("/out/pika.mp4"),
    )


def flag_values(args: list[str], flag: str) -> list[str]:
    return [args[i + 1] for i, value in enumerate(args) if value == flag]


class TelaPikaArgsTests(unittest.TestCase):
    def test_mirrors_the_comfyui_pika_graph(self) -> None:
        args = args_for()

        self.assertEqual(args[:2], ["/opt/tela/bin/tela", "render"])
        self.assertEqual(
            flag_values(args, "--checkpoint"),
            [
                "/models/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors"
            ],
        )
        self.assertEqual(
            flag_values(args, "--text-encoder"),
            ["/models/text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors"],
        )
        self.assertEqual(
            flag_values(args, "--quant"),
            ["dit=int8", "vae-video-dec=int8:bf16"],
        )
        self.assertEqual(
            flag_values(args, "--lora"),
            ["/models/loras/pika_h3_flex_ref2va_comfy_bf16.safetensors:1.0:branch"],
        )
        self.assertEqual(flag_values(args, "--sampler"), ["lcm"])
        self.assertEqual(
            flag_values(args, "--knots"),
            ["1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0"],
        )
        self.assertEqual(flag_values(args, "--size"), ["1280x736"])
        self.assertEqual(flag_values(args, "--frames"), ["124"])
        self.assertEqual(flag_values(args, "--seed"), ["42"])
        self.assertEqual(flag_values(args, "--audio"), ["generate"])
        self.assertEqual(flag_values(args, "--prompt"), ["@/in/prompt.txt"])
        self.assertEqual(flag_values(args, "-o"), ["/out/pika.mp4"])

    def test_references_keep_order_and_match_scales_images_to_frame_area(
        self,
    ) -> None:
        args = args_for(
            reference_images=(Path("/in/a.png"), Path("/in/b.png")),
            reference_video=Path("/in/motion.mp4"),
            reference_audios=(Path("/in/voice.wav"),),
        )

        self.assertEqual(
            flag_values(args, "--ref"),
            [
                "/in/a.png:0.9421mp",
                "/in/b.png:0.9421mp",
                "/in/motion.mp4",
                "/in/voice.wav",
            ],
        )
        self.assertEqual(
            flag_values(args_for(ref_image_size="max"), "--ref"), ["/in/a.png"]
        )

    def test_pruned_variant_and_realism_lora(self) -> None:
        args = args_for(model_variant="pruned", realism_strength=0.8)

        self.assertEqual(
            flag_values(args, "--checkpoint"),
            [
                "/models/diffusion_models/"
                "minimax_h3_ref2va_pruned_int8_convrot.safetensors"
            ],
        )
        self.assertEqual(
            flag_values(args, "--lora")[1],
            "/models/loras/h3-realism-people-t2v-i2v-r2v.safetensors:0.8:fold",
        )
        self.assertEqual(
            tela_prompt_text(render(realism_strength=0.8)),
            "r34l1sm, <Picture 1> walks.",
        )
        self.assertEqual(tela_prompt_text(render()), "<Picture 1> walks.")
        self.assertEqual(
            pika_tela_bundle_id("pruned"), "pika_h3_flex_ref2va_pruned_tela"
        )

    def test_rejects_invalid_requests(self) -> None:
        for overrides, message in (
            ({"reference_images": ()}, "референс"),
            ({"ref_image_size": "huge"}, "match или max"),
            ({"realism_strength": 0.5}, "0.6, 0.8 или 1.0"),
            ({"model_variant": "tiny"}, "только pruned"),
        ):
            with (
                self.subTest(overrides=overrides),
                self.assertRaisesRegex(ValueError, message),
            ):
                _ = args_for(**overrides)

    def test_status_line_strips_terminal_escapes(self) -> None:
        self.assertEqual(
            tela_status_line("\x1b[2K\r\x1b[32mstep 3/6\x1b[0m\n"), "step 3/6"
        )
        self.assertIsNone(tela_status_line("\x1b[0m  \r\n"))
        self.assertEqual(len(tela_status_line("x" * 500) or ""), 200)


if __name__ == "__main__":
    unittest.main()
