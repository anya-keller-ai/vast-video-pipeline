"""Public API of the platform/media module."""

from .media import (
    VideoMetadata as VideoMetadata,
)
from .media import (
    count_video_frames as count_video_frames,
)
from .media import (
    normalize_reference_video as normalize_reference_video,
)
from .media import (
    parse_video_metadata as parse_video_metadata,
)
from .media import (
    probe_video as probe_video,
)

__all__ = [
    "count_video_frames",
    "normalize_reference_video",
    "parse_video_metadata",
    "probe_video",
    "VideoMetadata",
]
