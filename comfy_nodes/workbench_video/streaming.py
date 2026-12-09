"""Probe source videos and stream raw frames into an H.264 file."""

from __future__ import annotations

import contextlib
import json
import shutil
import subprocess
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import cast

from .media import COLOR_TAGS, VideoInfo, parse_ffprobe

STDERR_TAIL_BYTES = 2_000


def probe_video(path: str) -> VideoInfo:
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        raise RuntimeError("ffprobe не найден на сервере.")
    completed = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height,avg_frame_rate,r_frame_rate,nb_frames,duration,color_space",
            "-of",
            "json",
            path,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError("ffprobe не смог прочитать файл: " + completed.stderr[-500:])
    try:
        payload = cast(object, json.loads(completed.stdout))
    except json.JSONDecodeError as error:
        raise RuntimeError("ffprobe вернул некорректный JSON.") from error
    return parse_ffprobe(payload)


def build_h264_command(
    ffmpeg: str,
    source: str,
    target: str,
    info: VideoInfo,
    width: int,
    height: int,
    crf: int,
) -> list[str]:
    if min(width, height) <= 0:
        raise ValueError("Размер выходного видео должен быть положительным.")
    if not 0 <= crf <= 40:
        raise ValueError("CRF должен быть от 0 до 40.")
    colorspace, primaries, transfer = COLOR_TAGS[info.color_matrix]
    command = [
        ffmpeg,
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        f"{info.fps.numerator}/{info.fps.denominator}",
        "-i",
        "-",
    ]
    if info.has_audio:
        command += [
            "-i",
            source,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
        ]
    else:
        command += ["-map", "0:v:0"]
    command += [
        "-fps_mode",
        "passthrough",
        "-vf",
        "scale=out_color_matrix="
        + info.color_matrix
        + ":out_range=tv,pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
        "-colorspace",
        colorspace,
        "-color_primaries",
        primaries,
        "-color_trc",
        transfer,
        "-color_range",
        "tv",
        "-movflags",
        "+faststart",
        target,
    ]
    return command


def encode_frames(
    frames: Iterable[bytes],
    command: Sequence[str],
    target: Path,
    expected_frames: int,
    frame_bytes: int,
) -> int:
    if expected_frames <= 0 or frame_bytes <= 0:
        raise ValueError(
            "Количество и размер выходных кадров должны быть положительными."
        )
    process = subprocess.Popen(
        list(command), stdin=subprocess.PIPE, stderr=subprocess.PIPE
    )
    stdin = process.stdin
    if stdin is None:
        process.kill()
        _ = process.wait()
        with contextlib.suppress(OSError):
            target.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg не открыл поток входных кадров.")
    stderr_stream = process.stderr

    written = 0
    try:
        for frame in frames:
            if len(frame) != frame_bytes:
                raise RuntimeError(
                    f"Кадр имеет {len(frame)} байт, ожидалось {frame_bytes}."
                )
            bytes_written = stdin.write(frame)
            if bytes_written != frame_bytes:
                raise BrokenPipeError("ffmpeg записал неполный rawvideo frame.")
            written += 1
        if written != expected_frames:
            raise RuntimeError(
                f"Записано {written} кадров, ожидалось {expected_frames}."
            )
        stdin.close()
        stderr = stderr_stream.read() if stderr_stream is not None else b""
        if stderr_stream is not None:
            stderr_stream.close()
        if process.wait() != 0:
            raise RuntimeError(
                "ffmpeg не смог закодировать результат: "
                + stderr[-STDERR_TAIL_BYTES:].decode("utf-8", errors="replace")
            )
    except BaseException:
        if not stdin.closed:
            with contextlib.suppress(OSError):
                stdin.close()
        if process.poll() is None:
            process.kill()
        _ = process.wait()
        if stderr_stream is not None and not stderr_stream.closed:
            with contextlib.suppress(OSError):
                stderr_stream.close()
        with contextlib.suppress(OSError):
            target.unlink(missing_ok=True)
        raise
    return written
