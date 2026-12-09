"""Command line for rendering Pika Ref2VA with the sfumato-ai/tela engine."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ...platform.model_registry import model_target
from ..h3 import h3_frame_count_for_duration, h3_resolution_size
from ..pika import (
    PIKA_LORA_ASSET,
    PIKA_REALISM_LORA_ASSET,
    PIKA_SAMPLER,
    PIKA_SIGMAS,
    pika_bundle_id,
    pika_diffusion_asset,
    pika_prompt,
)

COMFYUI_ENGINE = "comfyui"
TELA_ENGINE = "tela"
PIKA_ENGINES = (COMFYUI_ENGINE, TELA_ENGINE)
TELA_TEXT_ENCODER_ASSET = "h3_text_encoder_int8"
TELA_VIDEO_VAE_DECODER_QUANTIZATION = "vae-video-dec=int8:bf16"
TELA_BUNDLE_SUFFIX = "_tela"
TELA_STATUS_LIMIT = 200
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


@dataclass(frozen=True, slots=True)
class TelaPikaRender:
    prompt: str
    reference_images: Sequence[Path]
    reference_video: Path | None
    reference_audios: Sequence[Path]
    duration_seconds: float
    resolution: str
    seed: int
    ref_image_size: str
    model_variant: str
    realism_strength: float | None


def pika_tela_bundle_id(variant: str) -> str:
    return pika_bundle_id(variant) + TELA_BUNDLE_SUFFIX


def tela_prompt_text(render: TelaPikaRender) -> str:
    return pika_prompt(render.prompt, render.realism_strength)


def build_tela_pika_args(
    binary: Path,
    model_root: Path,
    render: TelaPikaRender,
    prompt_file: Path,
    output: Path,
) -> list[str]:
    """Use Comfy's sampler with high-fidelity Tela VAE decoding."""
    if not render.reference_images and render.reference_video is None:
        raise ValueError("Pika Ref2VA требует изображение или видео-референс.")
    if render.ref_image_size not in ("match", "max"):
        raise ValueError("ref_image_size должен быть match или max.")
    width, height = h3_resolution_size(render.resolution)
    frames = h3_frame_count_for_duration(render.duration_seconds)
    _ = pika_prompt(render.prompt, render.realism_strength)

    def model_path(asset: str) -> str:
        return str(model_root / model_target(asset))

    args = [
        str(binary),
        "render",
        "--checkpoint",
        model_path(pika_diffusion_asset(render.model_variant)),
        "--text-encoder",
        model_path(TELA_TEXT_ENCODER_ASSET),
        "--quant",
        "dit=int8",
        "--quant",
        TELA_VIDEO_VAE_DECODER_QUANTIZATION,
        "--lora",
        f"{model_path(PIKA_LORA_ASSET)}:1.0:branch",
    ]
    if render.realism_strength is not None:
        args += [
            "--lora",
            f"{model_path(PIKA_REALISM_LORA_ASSET)}:{render.realism_strength}:fold",
        ]
    # "match" scales references to the output area, as the ComfyUI graph does.
    image_size = (
        f":{width * height / 1_000_000:.4f}mp"
        if render.ref_image_size == "match"
        else ""
    )
    for image in render.reference_images:
        args += ["--ref", f"{image}{image_size}"]
    if render.reference_video is not None:
        args += ["--ref", str(render.reference_video)]
    for audio in render.reference_audios:
        args += ["--ref", str(audio)]
    args += [
        "--sampler",
        PIKA_SAMPLER,
        "--knots",
        PIKA_SIGMAS.replace(" ", ""),
        "--size",
        f"{width}x{height}",
        "--frames",
        str(frames),
        "--seed",
        str(render.seed),
        "--audio",
        "generate",
        "--preview",
        "off",
        "--prompt",
        f"@{prompt_file}",
        "-o",
        str(output),
    ]
    return args


def tela_status_line(raw: str) -> str | None:
    """Readable progress line from Tela output, without terminal escapes."""
    text = _ANSI_ESCAPE.sub("", raw).replace("\r", " ").strip()
    if not text:
        return None
    return text[:TELA_STATUS_LIMIT]
