from __future__ import annotations

from collections.abc import Sequence

from .h3_guides import GuideFrame, validate_guides
from .workflows import (
    H3_DEFAULT_RESOLUTION,
    H3_GENERATION_CONFIG,
    H3_VIDEO_FRAMES_PER_SECOND,
    ComfyPrompt,
    JsonValue,
    _node,  # pyright: ignore[reportPrivateUsage]
    build_h3_ref2v_prompt,
    h3_frame_count_for_duration,
    h3_resolution_size,
    model_filename,
)

PIKA_MAX_REFERENCE_IMAGES = 9  # limit of MiniMaxH3ReferenceToVideo ref_images
PIKA_REF_IMAGE_SIZES = ("match", "max")
PIKA_LORA_ASSET = "pika_h3_flex_ref2va_lora"
PIKA_SAMPLER = "lcm"
# Exact six-step schedule from the official Pika H3 Flex ComfyUI template.
PIKA_SIGMAS = "1.0, 0.972973, 0.923077, 0.8, 0.571429, 0.333333, 0.0"
PIKA_OUTPUT_PREFIX = "pika-ref2va"
PIKA_SAVE_NODE_ID = "16"
PIKA_DRAFT_TO_FULL_NODE_CLASSES = (
    "EncodeVideoComponents",
    "VAEEncodeAudio",
    "WorkbenchH3PackLatents",
    "WASH3HiresLatent",
    "WASPikaH3FlexSampling",
    "ImageScale",
)
PIKA_REFINEMENT_KNOTS = "100, 40, 0"


def validate_pika_draft_metadata(
    filename: str, frame_rate: float, has_audio: bool, frame_count: int
) -> None:
    if not filename.lower().endswith(".mp4"):
        raise ValueError("Исходный draft должен быть файлом MP4.")
    if abs(frame_rate - H3_GENERATION_CONFIG.fps) > 0.01:
        raise ValueError(f"Draft должен быть {H3_GENERATION_CONFIG.fps} fps.")
    if not has_audio:
        raise ValueError("В draft нет аудиодорожки; нельзя сохранить исходный звук.")
    if (
        frame_count < H3_GENERATION_CONFIG.min_frames
        or frame_count > H3_GENERATION_CONFIG.max_frames
        or (frame_count - H3_GENERATION_CONFIG.frame_offset)
        % H3_GENERATION_CONFIG.frame_step
        != 0
    ):
        raise ValueError(
            "Число кадров draft вне сетки H3 "
            + f"({H3_GENERATION_CONFIG.min_frames}–{H3_GENERATION_CONFIG.max_frames}, "
            + f"шаг {H3_GENERATION_CONFIG.frame_step})."
        )


def build_pika_ref2va_prompt(
    prompt: str,
    job_id: str,
    reference_images: Sequence[str],
    reference_video: str | None,
    duration_seconds: float,
    seed: int,
    ref_image_size: str = "match",
    reference_audios: Sequence[str] = (),
    resolution: str = H3_DEFAULT_RESOLUTION,
    guides: Sequence[GuideFrame] = (),
    draft_to_full: bool = False,
    draft_video: str | None = None,
) -> ComfyPrompt:
    """Build Pika Ref2VA or refine an uploaded draft at full resolution."""
    if not reference_images and reference_video is None:
        raise ValueError("Pika Ref2VA требует изображение или видео-референс.")
    if draft_to_full and draft_video is None:
        raise ValueError("Для refinement загрузите готовый draft MP4.")
    if not draft_to_full and draft_video is not None:
        raise ValueError("draft_video доступен только в режиме refinement.")
    frame_count = h3_frame_count_for_duration(duration_seconds)
    if ref_image_size not in PIKA_REF_IMAGE_SIZES:
        raise ValueError("ref_image_size должен быть match или max.")
    graph = build_h3_ref2v_prompt(
        prompt,
        job_id,
        reference_images,
        reference_video,
        duration_seconds,
        False,
        seed,
        max_reference_images=PIKA_MAX_REFERENCE_IMAGES,
        ref_image_size=ref_image_size,
        reference_audios=reference_audios,
        resolution=H3_DEFAULT_RESOLUTION if draft_to_full else resolution,
        guides=() if draft_to_full else guides,
    )
    graph["6"] = _node(
        "LoraLoaderModelOnly",
        {
            "model": ["5", 0],
            "lora_name": model_filename(PIKA_LORA_ASSET),
            "strength_model": 1.0,
        },
    )
    graph["8"]["inputs"]["model"] = ["6", 0]
    graph["9"] = _node("ManualSigmas", {"sigmas": PIKA_SIGMAS})
    graph["10"]["inputs"]["sampler_name"] = PIKA_SAMPLER
    graph[PIKA_SAVE_NODE_ID]["inputs"]["filename_prefix"] = (
        f"workbench/jobs/{job_id}/{PIKA_OUTPUT_PREFIX}"
    )
    if draft_to_full:
        graph.update(
            _build_draft_to_full_nodes(graph, seed, guides, draft_video, frame_count)
        )
    return graph


def _build_draft_to_full_nodes(
    graph: ComfyPrompt,
    seed: int,
    guides: Sequence[GuideFrame],
    draft_video: str | None,
    frame_count: int,
) -> ComfyPrompt:
    if draft_video is None:
        raise ValueError("Для refinement загрузите готовый draft MP4.")
    validate_guides(guides, frame_count)
    full_width, full_height = h3_resolution_size(H3_DEFAULT_RESOLUTION)
    full_conditioning = dict(graph["7"]["inputs"])
    full_conditioning["width"] = full_width
    full_conditioning["height"] = full_height
    full_conditioning["length"] = frame_count
    for node_id in map(str, range(8, 16)):
        _ = graph.pop(node_id, None)

    nodes: ComfyPrompt = {
        "60": _node("LoadVideo", {"file": draft_video}),
        "61": _node("GetVideoComponents", {"video": _link("60")}),
        "62": _node(
            "EncodeVideoComponents",
            {
                "video": _link("60"),
                "vae": _link("3"),
                "width": 0,
                "height": 0,
                "max_frames": frame_count,
                "upscale_method": "lanczos",
                "keep_proportion": "stretch",
            },
        ),
        "63": _node("VAEEncodeAudio", {"audio": _link("62", 1), "vae": _link("4")}),
        "64": _node(
            "WorkbenchH3PackLatents",
            {"video_latent": _link("62"), "audio_latent": _link("63")},
        ),
        "65": _node(
            "ImageScale",
            {
                "image": _link("61"),
                "upscale_method": "bicubic",
                "width": full_width,
                "height": full_height,
                "crop": "center",
            },
        ),
        "66": _node(
            "WASH3HiresLatent",
            {"latent": _link("64"), "images": _link("65"), "vae": _link("3")},
        ),
        "67": _node("MiniMaxH3ReferenceToVideo", full_conditioning),
        "68": _node(
            "BasicGuider",
            {"model": _link("6"), "conditioning": _link("67")},
        ),
        "69": _node("WASPikaH3FlexSampling", {"knots": PIKA_REFINEMENT_KNOTS}),
        "70": _node("RandomNoise", {"noise_seed": seed}),
        "71": _node(
            "SamplerCustomAdvanced",
            {
                "noise": _link("70"),
                "guider": _link("68"),
                "sampler": _link("69"),
                "sigmas": _link("69", 1),
                "latent_image": _link("66"),
            },
        ),
        "72": _node("VAEDecode", {"samples": _link("71"), "vae": _link("3")}),
        "73": _node(
            "CreateVideo",
            {
                "images": _link("72"),
                "fps": float(H3_VIDEO_FRAMES_PER_SECOND),
                "audio": _link("62", 1),
                "codec": "none",
            },
        ),
    }
    previous_guide: JsonValue = _link("67")
    for index, guide in enumerate(guides):
        node_id = str(90 + index)
        image_id = str(80 + index)
        nodes[image_id] = _node("LoadImage", {"image": guide.filename})
        nodes[node_id] = _node(
            "MiniMaxH3AddGuide",
            {
                "positive": previous_guide,
                "vae": _link("3"),
                "latent": _link("66"),
                "image": _link(image_id),
                "frame_idx": guide.frame,
            },
        )
        previous_guide = _link(node_id)
    if guides:
        nodes["68"]["inputs"]["conditioning"] = previous_guide
    graph[PIKA_SAVE_NODE_ID]["inputs"]["video"] = _link("73")
    return nodes


def _link(node_id: str, output: int = 0) -> JsonValue:
    return [node_id, output]
