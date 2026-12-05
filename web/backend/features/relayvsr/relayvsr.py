"""RelayVSR upscaling graph built on the native ComfyUI nodes.

Mirrors the official Comfy-Org template `utility_relayvsr_video_x2_upscale.json`:
the Wan model paints sparse keyframes in one step and the Flash decoder
carries them across every frame of the low-quality video.
"""

from __future__ import annotations

from ...platform.comfy import ComfyPrompt, node
from ...platform.model_registry import model_filename

RELAYVSR_SCALES = (2, 4)
RELAYVSR_SAVE_NODE_ID = "9"
RELAYVSR_BUNDLE_PREFIX = "relayvsr_x"


def _validate_scale(scale: int) -> None:
    if scale not in RELAYVSR_SCALES:
        raise ValueError("RelayVSR: масштаб должен быть 2 или 4.")


def relayvsr_bundle_id(scale: int) -> str:
    _validate_scale(scale)
    return f"{RELAYVSR_BUNDLE_PREFIX}{scale}"


def build_relayvsr_prompt(
    job_id: str,
    video_filename: str,
    scale: int,
    seed: int = 0,
) -> ComfyPrompt:
    """Upscales the whole video by the scale baked into the chosen checkpoint pair."""
    _validate_scale(scale)
    if not job_id or "/" in job_id or "\\" in job_id or ".." in job_id:
        raise ValueError("Некорректный идентификатор задачи.")
    if not 0 <= seed <= 18_446_744_073_709_551_615:
        raise ValueError("Seed вне диапазона ComfyUI.")
    return {
        "1": node("LoadVideo", {"file": video_filename}),
        "2": node("GetVideoComponents", {"video": ["1", 0]}),
        "3": node(
            "UNETLoader",
            {
                "unet_name": model_filename(f"relayvsr_x{scale}_int8"),
                "weight_dtype": "default",
            },
        ),
        "4": node(
            "VAELoader",
            {"vae_name": model_filename(f"relayvsr_flash_vae_x{scale}")},
        ),
        "5": node("RelayVSRConditioning", {"model": ["3", 0], "images": ["2", 0]}),
        # The template wires the same conditioning into positive and negative.
        "6": node(
            "KSampler",
            {
                "model": ["3", 0],
                "positive": ["5", 0],
                "negative": ["5", 0],
                "latent_image": ["5", 1],
                "seed": seed,
                "steps": 1,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
            },
        ),
        "7": node(
            "VSRDecode",
            {"vae": ["4", 0], "samples": ["6", 0], "images": ["2", 0], "detail": 1.0},
        ),
        "8": node(
            "CreateVideo",
            {
                "images": ["7", 0],
                "audio": ["2", 1],
                "fps": ["2", 2],
                "codec": "none",
            },
        ),
        RELAYVSR_SAVE_NODE_ID: node(
            "SaveVideo",
            {
                "video": ["8", 0],
                "filename_prefix": f"workbench/jobs/{job_id}/relayvsr-x{scale}",
                "format": "mp4",
                "format.codec": "h264",
                "format.codec.encoding": "auto",
            },
        ),
    }
