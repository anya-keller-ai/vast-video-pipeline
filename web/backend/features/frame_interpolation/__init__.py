"""Public API of the features/frame_interpolation module."""

from .frame_interpolation import (
    INTERPOLATION_BUNDLE_ID as INTERPOLATION_BUNDLE_ID,
)
from .frame_interpolation import (
    INTERPOLATION_SAVE_NODE_ID as INTERPOLATION_SAVE_NODE_ID,
)
from .frame_interpolation import (
    build_interpolation_prompt as build_interpolation_prompt,
)

__all__ = [
    "build_interpolation_prompt",
    "INTERPOLATION_BUNDLE_ID",
    "INTERPOLATION_SAVE_NODE_ID",
]
