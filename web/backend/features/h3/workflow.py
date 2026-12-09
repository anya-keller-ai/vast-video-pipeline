from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from ...platform.comfy import ComfyPrompt, JsonValue, node
from ...platform.config import PRESETS_PATH
from ...platform.model_registry import model_filename
from .guides import GuideFrame, apply_guides


@dataclass(frozen=True, slots=True)
class H3Preset:
    width: int
    height: int
    fps: int
    steps: int
    allocation: str


@dataclass(frozen=True, slots=True)
class H3GenerationConfig:
    min_duration_seconds: float
    max_duration_seconds: float
    min_frames: int
    max_frames: int
    frame_step: int
    frame_offset: int
    base: H3Preset
    production: H3Preset
    draft: H3Preset

    @property
    def fps(self) -> int:
        return self.base.fps


H3_MIN_REFERENCE_SECONDS = 2.0
H3_DEFAULT_RESOLUTION = "standard"
H3_RESOLUTIONS = ("standard", "draft")
H3_MAX_REFERENCE_AUDIOS = 3  # limit of MiniMaxH3ReferenceToVideo ref_audios
H3_MAX_REFERENCE_SECONDS = 15.0
# Manifest asset of the H3 transformer used by Pika Ref2VA.
H3_DIFFUSION_ASSET = "h3_diffusion_ref2v_int8"


def h3_frame_count_for_duration(duration_seconds: float) -> int:
    if not math.isfinite(duration_seconds):
        raise ValueError("Длительность H3 должна быть конечным числом.")
    if not H3_MIN_GENERATION_SECONDS <= duration_seconds <= H3_MAX_GENERATION_SECONDS:
        duration_range = (
            f"{H3_MIN_GENERATION_SECONDS:g}–{H3_MAX_GENERATION_SECONDS:.3f}"
        )
        raise ValueError(f"Длительность H3: {duration_range} секунд.")

    # The tolerance keeps exact grid durations (e.g. 328 frames / 24 fps) from
    # rounding up to the next grid step through floating-point error.
    requested_frames = math.ceil(
        duration_seconds * H3_VIDEO_FRAMES_PER_SECOND - FRAME_ROUNDING_TOLERANCE
    )
    increments = max(
        0,
        math.ceil(
            (requested_frames - H3_GENERATION_CONFIG.min_frames)
            / H3_GENERATION_CONFIG.frame_step
        ),
    )
    return min(
        H3_GENERATION_CONFIG.min_frames + increments * H3_GENERATION_CONFIG.frame_step,
        H3_GENERATION_CONFIG.max_frames,
    )


def h3_resolution_size(resolution: str) -> tuple[int, int]:
    if resolution == "standard":
        preset = H3_GENERATION_CONFIG.production
    elif resolution == "draft":
        preset = H3_GENERATION_CONFIG.draft
    else:
        raise ValueError("Разрешение H3: standard или draft.")
    return preset.width, preset.height


def _load_h3_generation_config() -> H3GenerationConfig:
    presets_path = PRESETS_PATH
    try:
        raw_presets: object = cast(
            object, json.loads(presets_path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Cannot read H3 presets: {presets_path}") from error

    presets = _as_string_mapping(raw_presets)
    if presets is None:
        raise ValueError("H3 presets must be a JSON object.")
    gpu_profiles = _required_mapping(presets, "gpu_profiles")
    active_profile = _required_string(presets, "active_gpu_profile")
    gpu_profile = _required_mapping(gpu_profiles, active_profile)
    h3_profiles = _required_mapping(gpu_profile, "h3")
    base_profile = _read_h3_preset(_required_mapping(h3_profiles, "hero_base"))
    production_profile = _read_h3_preset(_required_mapping(h3_profiles, "production"))
    draft_profile = _read_h3_preset(_required_mapping(h3_profiles, "draft"))
    if draft_profile.fps != base_profile.fps:
        raise ValueError("H3 draft preset must share the FPS of the base preset.")

    rules = _required_mapping(presets, "rules")
    duration = _required_mapping(rules, "h3_generation_duration")
    result = H3GenerationConfig(
        min_duration_seconds=_required_number(duration, "min_seconds"),
        max_duration_seconds=_required_number(duration, "max_seconds"),
        min_frames=_required_positive_int(duration, "min_frames"),
        max_frames=_required_positive_int(duration, "max_frames"),
        frame_step=_required_positive_int(duration, "frame_step"),
        frame_offset=_required_nonnegative_int(duration, "frame_offset"),
        base=base_profile,
        production=production_profile,
        draft=draft_profile,
    )
    if (
        result.min_duration_seconds <= 0
        or result.min_duration_seconds > result.max_duration_seconds
        or result.min_frames > result.max_frames
        or result.min_frames % result.frame_step
        != result.frame_offset % result.frame_step
        or result.max_frames % result.frame_step
        != result.frame_offset % result.frame_step
    ):
        raise ValueError("H3 generation duration configuration is inconsistent.")
    return result


def _read_h3_preset(entry: dict[str, object]) -> H3Preset:
    return H3Preset(
        width=_required_positive_int(entry, "width"),
        height=_required_positive_int(entry, "height"),
        fps=_required_positive_int(entry, "fps"),
        steps=_required_positive_int(entry, "steps"),
        allocation=_required_string(entry, "allocation"),
    )


def _required_mapping(entry: dict[str, object], key: str) -> dict[str, object]:
    value = _as_string_mapping(entry.get(key))
    if value is None:
        raise ValueError(f"H3 preset field {key} must be an object.")
    return value


def _required_string(entry: dict[str, object], key: str) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"H3 preset field {key} must be a non-empty string.")
    return value


def _required_nullable_string(entry: dict[str, object], key: str) -> str | None:
    value = entry.get(key)
    if value is not None and (not isinstance(value, str) or not value):
        raise ValueError(f"H3 preset field {key} must be a string or null.")
    return value


def _required_positive_int(entry: dict[str, object], key: str) -> int:
    value = entry.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError(f"H3 preset field {key} must be a positive integer.")
    return value


def _required_nonnegative_int(entry: dict[str, object], key: str) -> int:
    value = entry.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"H3 preset field {key} must be a nonnegative integer.")
    return value


def _required_number(entry: dict[str, object], key: str) -> float:
    value = entry.get(key)
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
    ):
        raise ValueError(f"H3 preset field {key} must be a finite number.")
    return float(value)


def _as_string_mapping(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return None
    entries = cast(dict[object, object], value)
    if not all(isinstance(key, str) for key in entries):
        return None
    return cast(dict[str, object], entries)


H3_GENERATION_CONFIG = _load_h3_generation_config()
H3_VIDEO_FRAMES_PER_SECOND = H3_GENERATION_CONFIG.fps
H3_MIN_GENERATION_SECONDS = H3_GENERATION_CONFIG.min_duration_seconds
# The last frame-grid step (362 frames) lasts a little over the nominal 15 s.
H3_MAX_GENERATION_SECONDS = H3_GENERATION_CONFIG.max_frames / H3_GENERATION_CONFIG.fps
FRAME_ROUNDING_TOLERANCE = 1e-6


def build_h3_ref2v_prompt(
    prompt: str,
    job_id: str,
    reference_images: Sequence[str],
    reference_video: str | None,
    duration_seconds: float,
    seed: int,
    max_reference_images: int = 9,
    ref_image_size: str = "match",
    reference_audios: Sequence[str] = (),
    resolution: str = H3_DEFAULT_RESOLUTION,
    guides: Sequence[GuideFrame] = (),
    diffusion_asset: str = H3_DIFFUSION_ASSET,
) -> ComfyPrompt:
    if not prompt.strip():
        raise ValueError("Для генерации нужен непустой промт.")
    if len(reference_audios) > H3_MAX_REFERENCE_AUDIOS:
        raise ValueError(
            f"H3 Ref2V поддерживает не больше {H3_MAX_REFERENCE_AUDIOS} "
            + "аудио-референсов."
        )
    if len(reference_images) > max_reference_images:
        raise ValueError(
            f"H3 Ref2V поддерживает не больше {max_reference_images} изображений."
        )
    frame_count = h3_frame_count_for_duration(duration_seconds)
    width, height = h3_resolution_size(resolution)
    if not 0 <= seed <= 18_446_744_073_709_551_615:
        raise ValueError("Seed вне диапазона ComfyUI.")

    selected_preset = H3_GENERATION_CONFIG.base
    model_path: JsonValue = ["5", 0]
    graph: ComfyPrompt = {
        "1": node(
            "UNETLoaderDisTorch2MultiGPU",
            {
                "unet_name": model_filename(diffusion_asset),
                "weight_dtype": "default",
                "compute_device": "cuda:0",
                "virtual_vram_gb": 0.0,
                "donor_device": "cpu",
                "expert_mode_allocations": selected_preset.allocation,
                "eject_models": True,
            },
        ),
        "2": node(
            "CLIPLoaderDisTorch2MultiGPU",
            {
                "clip_name": model_filename("h3_text_encoder_int8"),
                "type": "minimax",
                "device": "cuda:0",
                "virtual_vram_gb": 0.0,
                "donor_device": "cpu",
                "expert_mode_allocations": "cuda:0,8gb;cpu,*",
                "eject_models": False,
            },
        ),
        "3": node(
            "VAELoaderMultiGPU",
            {
                "vae_name": model_filename("h3_video_vae"),
                "device": "cuda:0",
            },
        ),
        "4": node(
            "VAELoaderMultiGPU",
            {
                "vae_name": model_filename("h3_audio_vae"),
                "device": "cuda:0",
            },
        ),
        "5": node(
            "PathchSageAttentionKJ",
            {
                "model": ["1", 0],
                "sage_attention": "auto",
                "allow_compile": False,
            },
        ),
        "7": node(
            "MiniMaxH3ReferenceToVideo",
            {
                "clip": ["2", 0],
                "vae": ["3", 0],
                "audio_vae": ["4", 0],
                "prompt": prompt.strip(),
                "width": width,
                "height": height,
                "length": frame_count,
                "ref_image_size": ref_image_size,
            },
        ),
        "8": node(
            "BasicGuider",
            {
                "model": model_path,
                "conditioning": ["7", 0],
            },
        ),
        "9": node(
            "BasicScheduler",
            {
                "model": model_path,
                "scheduler": "simple",
                "steps": selected_preset.steps,
                "denoise": 1.0,
            },
        ),
        "10": node("KSamplerSelect", {"sampler_name": "res_multistep"}),
        "11": node("RandomNoise", {"noise_seed": seed}),
        "12": node(
            "SamplerCustomAdvanced",
            {
                "noise": ["11", 0],
                "guider": ["8", 0],
                "sampler": ["10", 0],
                "sigmas": ["9", 0],
                "latent_image": ["7", 1],
            },
        ),
        "12f": node(
            "WorkbenchH3FreeBeforeDecode",
            {"samples": ["12", 0]},
        ),
        "13": node(
            "VAEDecode",
            {
                "samples": ["12f", 0],
                "vae": ["3", 0],
            },
        ),
        "14": node(
            "VAEDecodeAudio",
            {
                "samples": ["12", 0],
                "vae": ["4", 0],
            },
        ),
        "15": node(
            "CreateVideo",
            {
                "images": ["13", 0],
                "fps": float(selected_preset.fps),
                "audio": ["14", 0],
                "codec": "none",
            },
        ),
        "16": node(
            "SaveVideo",
            {
                "video": ["15", 0],
                "filename_prefix": f"workbench/jobs/{job_id}/generation",
                "format": "mp4",
                "format.codec": "h264",
                "format.codec.encoding": "auto",
            },
        ),
    }

    for index, filename in enumerate(reference_images, start=1):
        node_id = str(20 + index)
        graph[node_id] = node("LoadImage", {"image": filename})
        graph["7"]["inputs"][f"ref_images.ref_image_{index - 1}"] = [node_id, 0]

    for index, filename in enumerate(reference_audios):
        node_id = str(50 + index)
        graph[node_id] = node("LoadAudio", {"audio": filename})
        graph["7"]["inputs"][f"ref_audios.ref_audio_{index}"] = [node_id, 0]

    if reference_video is not None:
        graph["40"] = node("LoadVideo", {"file": reference_video})
        graph["41"] = node("GetVideoComponents", {"video": ["40", 0]})
        graph["7"]["inputs"]["ref_videos.ref_video_0"] = ["41", 0]
        graph["7"]["inputs"]["ref_video_audios.ref_video_audio_0"] = ["41", 1]

    apply_guides(graph, guides, frame_count)
    return graph
