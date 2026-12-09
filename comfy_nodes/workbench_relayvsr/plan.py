"""Pure frame-window planning for streaming RelayFlash output."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RelayDecodeWindow:
    index: int
    first_frame: int
    last_frame: int
    first_output_frame: int


def relay_decode_windows(keyframes: Sequence[int]) -> Iterator[RelayDecodeWindow]:
    if not keyframes or keyframes[0] != 0:
        raise ValueError("RelayVSR keyframes must start at frame zero.")
    if any(
        first >= last for first, last in zip(keyframes, keyframes[1:], strict=False)
    ):
        raise ValueError("RelayVSR keyframes must be strictly increasing.")

    windows = zip(keyframes, keyframes[1:] or keyframes, strict=False)
    for index, (first, last) in enumerate(windows):
        yield RelayDecodeWindow(
            index=index,
            first_frame=first,
            last_frame=last,
            first_output_frame=first if index == 0 else first + 1,
        )
