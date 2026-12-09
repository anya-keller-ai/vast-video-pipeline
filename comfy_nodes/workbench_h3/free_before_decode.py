"""Frees loaded models before the VAE decode so the decoder has memory to load."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol


class ModelManagement(Protocol):
    def unload_all_models(self) -> None: ...

    def soft_empty_cache(self) -> None: ...


def free_models_before_decode(
    latent: Mapping[str, object],
    model_management: ModelManagement,
) -> dict[str, object]:
    """Unloads every model and passes the latent through unchanged."""
    model_management.unload_all_models()
    model_management.soft_empty_cache()
    return dict(latent)
