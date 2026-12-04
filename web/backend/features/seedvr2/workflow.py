from __future__ import annotations

import math

from ...platform.comfy import ComfyPrompt, node
from ...platform.model_registry import model_filename

SEEDVR2_MODEL_ASSETS = {
    "3b": "seedvr2_3b_fp8",
    "7b": "seedvr2_7b_mixed_fp8",
    "7b_sharp": "seedvr2_sharp_7b_mixed_fp8",
}
SEEDVR2_DEFAULT_MODEL = "7b_sharp"
SEEDVR2_MAX_BATCH_SIZE = 33
SEEDVR2_MAX_TEMPORAL_OVERLAP = 4
SEEDVR2_MODEL = model_filename(SEEDVR2_MODEL_ASSETS[SEEDVR2_DEFAULT_MODEL])
SEEDVR2_VAE = model_filename("seedvr2_vae_fp16")


def seedvr2_target_resolution(short_edge: int, scale: int) -> int:
    if short_edge <= 0:
        raise ValueError("Не удалось определить короткую сторону исходного видео.")
    if scale not in {2, 4}:
        raise ValueError("Поддерживаются только коэффициенты upscale x2 и x4.")

    resolution = math.ceil(short_edge * scale / 2) * 2
    if resolution > 16_384:
        raise ValueError("Целевое разрешение превышает предел SeedVR2: 16384 пикселя.")
    return resolution


def build_seedvr2_prompt(
    job_id: str,
    video_filename: str,
    scale: int,
    short_edge: int,
    seed: int = 42,
    model_key: str = SEEDVR2_DEFAULT_MODEL,
    batch_size: int = 1,
    temporal_overlap: int = 0,
) -> ComfyPrompt:
    if (
        batch_size < 1
        or (batch_size - 1) % 4 != 0
        or batch_size > SEEDVR2_MAX_BATCH_SIZE
    ):
        raise ValueError("SeedVR2: batch_size должен иметь вид 4n+1 (1, 5, 9, 13…).")
    if not 0 <= temporal_overlap <= SEEDVR2_MAX_TEMPORAL_OVERLAP:
        raise ValueError("SeedVR2: temporal_overlap должен быть от 0 до 4.")
    if temporal_overlap >= batch_size:
        raise ValueError("SeedVR2: temporal_overlap должен быть меньше batch_size.")
    if model_key not in SEEDVR2_MODEL_ASSETS:
        raise ValueError("SeedVR2: модель должна быть 3b, 7b или 7b_sharp.")
    resolution = seedvr2_target_resolution(short_edge, scale)
    return {
        "1": node("LoadVideo", {"file": video_filename}),
        "2": node("GetVideoComponents", {"video": ["1", 0]}),
        "3": node(
            "SeedVR2LoadDiTModel",
            {
                "model": model_filename(SEEDVR2_MODEL_ASSETS[model_key]),
                "device": "cuda:0",
                "blocks_to_swap": 0,
                "swap_io_components": False,
                "offload_device": "cpu",
                "cache_model": False,
                "attention_mode": "sdpa",
            },
        ),
        "4": node(
            "SeedVR2LoadVAEModel",
            {
                "model": SEEDVR2_VAE,
                "device": "cuda:0",
                "encode_tiled": True,
                "encode_tile_size": 1_024,
                "encode_tile_overlap": 128,
                "decode_tiled": True,
                "decode_tile_size": 768,
                "decode_tile_overlap": 128,
                "tile_debug": "false",
                "offload_device": "cpu",
                "cache_model": False,
            },
        ),
        "5": node(
            "SeedVR2VideoUpscaler",
            {
                "image": ["2", 0],
                "dit": ["3", 0],
                "vae": ["4", 0],
                "seed": seed,
                "resolution": resolution,
                "max_resolution": 0,
                "batch_size": batch_size,
                "uniform_batch_size": False,
                "color_correction": "lab",
                "temporal_overlap": temporal_overlap,
                "prepend_frames": 0,
                "input_noise_scale": 0.0,
                "latent_noise_scale": 0.0,
                "offload_device": "cpu",
                "enable_debug": False,
            },
        ),
        "6": node(
            "CreateVideo",
            {
                "images": ["5", 0],
                "fps": ["2", 2],
                "audio": ["2", 1],
                "bit_depth": ["2", 3],
                "color_space": ["2", 4],
                "codec": "none",
            },
        ),
        "7": node(
            "SaveVideo",
            {
                "video": ["6", 0],
                "filename_prefix": f"workbench/jobs/{job_id}/upscale-x{scale}",
                "format": "mp4",
                "format.codec": "h264",
                "format.codec.encoding": "auto",
            },
        ),
    }
