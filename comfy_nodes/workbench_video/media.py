"""Pure video metadata parsing shared by Workbench ComfyUI nodes."""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import cast

COLOR_TAGS: dict[str, tuple[str, str, str]] = {
    "bt709": ("bt709", "bt709", "bt709"),
    "bt601": ("smpte170m", "smpte170m", "smpte170m"),
}
_BT601_TAGS = frozenset({"bt601", "smpte170m", "bt470bg", "bt470m"})


@dataclass(frozen=True, slots=True)
class VideoInfo:
    width: int
    height: int
    fps: Fraction
    estimated_frames: int | None
    has_audio: bool
    color_matrix: str


def choose_color_matrix(tag: str | None, height: int) -> str:
    """Keep a tagged matrix; otherwise use the common 720-line convention."""
    if tag == "bt709":
        return "bt709"
    if tag in _BT601_TAGS:
        return "bt601"
    return "bt709" if height >= 720 else "bt601"


def parse_fraction(text: object) -> Fraction | None:
    if not isinstance(text, str) or "/" not in text:
        return None
    numerator, _, denominator = text.partition("/")
    try:
        value = Fraction(int(numerator), int(denominator))
    except (ValueError, ZeroDivisionError):
        return None
    return value if value > 0 else None


def _string_keyed_object(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return None
    object_value = cast(dict[object, object], value)
    if not all(isinstance(key, str) for key in object_value):
        return None
    return cast(dict[str, object], object_value)


def parse_ffprobe(payload: object) -> VideoInfo:
    payload_object = _string_keyed_object(payload)
    streams_value = (
        payload_object.get("streams") if payload_object is not None else None
    )
    if not isinstance(streams_value, list):
        raise ValueError("ffprobe не вернул потоки.")
    streams_list = cast(list[object], streams_value)
    streams = [
        stream
        for value in streams_list
        if (stream := _string_keyed_object(value)) is not None
    ]
    video = next(
        (stream for stream in streams if stream.get("codec_type") == "video"),
        None,
    )
    if video is None:
        raise ValueError("В файле нет видеопотока.")
    width, height = video.get("width"), video.get("height")
    if (
        not isinstance(width, int)
        or isinstance(width, bool)
        or not isinstance(height, int)
        or isinstance(height, bool)
        or min(width, height) <= 0
    ):
        raise ValueError("Не удалось определить размер видео.")
    fps = parse_fraction(video.get("avg_frame_rate")) or parse_fraction(
        video.get("r_frame_rate")
    )
    if fps is None:
        raise ValueError("Не удалось определить частоту кадров видео.")

    estimated: int | None = None
    frames_text = video.get("nb_frames")
    if isinstance(frames_text, str) and frames_text.isdigit() and int(frames_text) > 0:
        estimated = int(frames_text)
    else:
        try:
            duration = float(str(video.get("duration")))
        except ValueError:
            duration = math.nan
        if math.isfinite(duration) and duration > 0:
            estimated = max(1, round(duration * float(fps)))

    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)
    tag = video.get("color_space")
    return VideoInfo(
        width=width,
        height=height,
        fps=fps,
        estimated_frames=estimated,
        has_audio=has_audio,
        color_matrix=choose_color_matrix(tag if isinstance(tag, str) else None, height),
    )
