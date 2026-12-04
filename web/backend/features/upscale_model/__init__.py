"""Public API of the features/upscale_model module."""

from .upscale_model import (
    UPSCALE_MODEL_SAVE_NODE_ID as UPSCALE_MODEL_SAVE_NODE_ID,
)
from .upscale_model import (
    build_upscale_model_prompt as build_upscale_model_prompt,
)
from .upscale_model import (
    upscale_model_spec as upscale_model_spec,
)

__all__ = [
    "build_upscale_model_prompt",
    "UPSCALE_MODEL_SAVE_NODE_ID",
    "upscale_model_spec",
]
