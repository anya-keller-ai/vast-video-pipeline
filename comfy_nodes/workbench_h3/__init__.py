"""ComfyUI node for packing the source H3 video and audio latents."""

from __future__ import annotations

from .free_before_decode import free_models_before_decode
from .latent import pack_h3_latents


class WorkbenchH3PackLatents:
    @classmethod
    def INPUT_TYPES(cls) -> dict[str, dict[str, tuple[str]]]:
        return {
            "required": {
                "video_latent": ("LATENT",),
                "audio_latent": ("LATENT",),
            }
        }

    RETURN_TYPES = ("LATENT",)
    RETURN_NAMES = ("latent",)
    FUNCTION = "execute"
    CATEGORY = "video/h3"

    @classmethod
    def execute(
        cls, video_latent: dict[str, object], audio_latent: dict[str, object]
    ) -> tuple[dict[str, object]]:
        from comfy.nested_tensor import NestedTensor

        return (pack_h3_latents(video_latent, audio_latent, NestedTensor),)


class WorkbenchH3FreeBeforeDecode:
    @classmethod
    def INPUT_TYPES(cls) -> dict[str, dict[str, tuple[str]]]:
        return {"required": {"samples": ("LATENT",)}}

    RETURN_TYPES = ("LATENT",)
    RETURN_NAMES = ("latent",)
    FUNCTION = "execute"
    CATEGORY = "video/h3"

    @classmethod
    def execute(cls, samples: dict[str, object]) -> tuple[dict[str, object]]:
        from comfy import model_management

        return (free_models_before_decode(samples, model_management),)


NODE_CLASS_MAPPINGS = {
    "WorkbenchH3PackLatents": WorkbenchH3PackLatents,
    "WorkbenchH3FreeBeforeDecode": WorkbenchH3FreeBeforeDecode,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "WorkbenchH3PackLatents": "Workbench: Pack H3 Video and Audio Latents",
    "WorkbenchH3FreeBeforeDecode": "Workbench: Free Models Before Decode",
}
