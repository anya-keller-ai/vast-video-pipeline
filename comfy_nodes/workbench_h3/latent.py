"""Helpers for packing a MiniMax H3 video and audio latent."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol, cast


class ShapedValue(Protocol):
    @property
    def shape(self) -> Sequence[int]: ...


class NestedTensorFactory(Protocol):
    def __call__(self, tensors: tuple[object, object], /) -> object: ...


def pack_h3_latents(
    video_latent: Mapping[str, object],
    audio_latent: Mapping[str, object],
    nested_tensor: NestedTensorFactory,
) -> dict[str, object]:
    """Combine separate H3 video/audio VAE outputs into the joint latent format."""
    video = _samples(video_latent, "video")
    audio = _samples(audio_latent, "audio")
    video_shape = _shape(video, "video")
    audio_shape = _shape(audio, "audio")
    if len(video_shape) != 5 or video_shape[1] != 24:
        raise ValueError("H3 video latent must have shape [B, 24, T, H, W].")
    if len(audio_shape) != 4 or audio_shape[1:3] != (32, 2):
        raise ValueError("H3 audio latent must have shape [B, 32, 2, L].")
    if video_shape[0] != audio_shape[0]:
        raise ValueError("H3 video and audio latent batch sizes must match.")
    return {"samples": nested_tensor((video, audio))}


def _samples(latent: Mapping[str, object], name: str) -> object:
    samples = latent.get("samples")
    if samples is None:
        raise ValueError(f"H3 {name} latent must contain samples.")
    return samples


def _shape(value: object, name: str) -> tuple[int, ...]:
    shape = getattr(value, "shape", None)
    if not isinstance(shape, Sequence) or not all(
        isinstance(dimension, int) and not isinstance(dimension, bool)
        for dimension in shape
    ):
        raise ValueError(f"H3 {name} latent samples must expose an integer shape.")
    return cast(tuple[int, ...], tuple(shape))
