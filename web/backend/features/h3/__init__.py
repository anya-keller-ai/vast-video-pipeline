"""Public API of the features/h3 module."""

from .guides import (
    GuideFrame as GuideFrame,
)
from .guides import (
    GuideRequest as GuideRequest,
)
from .guides import (
    validate_guides as validate_guides,
)
from .workflow import (
    H3_DEFAULT_RESOLUTION as H3_DEFAULT_RESOLUTION,
)
from .workflow import (
    H3_GENERATION_CONFIG as H3_GENERATION_CONFIG,
)
from .workflow import (
    H3_MAX_REFERENCE_SECONDS as H3_MAX_REFERENCE_SECONDS,
)
from .workflow import (
    H3_MIN_REFERENCE_SECONDS as H3_MIN_REFERENCE_SECONDS,
)
from .workflow import (
    H3_RESOLUTIONS as H3_RESOLUTIONS,
)
from .workflow import (
    H3_VIDEO_FRAMES_PER_SECOND as H3_VIDEO_FRAMES_PER_SECOND,
)
from .workflow import (
    build_h3_ref2v_prompt as build_h3_ref2v_prompt,
)
from .workflow import (
    h3_frame_count_for_duration as h3_frame_count_for_duration,
)
from .workflow import (
    h3_resolution_size as h3_resolution_size,
)

__all__ = [
    "build_h3_ref2v_prompt",
    "GuideFrame",
    "GuideRequest",
    "H3_DEFAULT_RESOLUTION",
    "h3_frame_count_for_duration",
    "H3_GENERATION_CONFIG",
    "H3_MAX_REFERENCE_SECONDS",
    "H3_MIN_REFERENCE_SECONDS",
    "h3_resolution_size",
    "H3_RESOLUTIONS",
    "H3_VIDEO_FRAMES_PER_SECOND",
    "validate_guides",
]
