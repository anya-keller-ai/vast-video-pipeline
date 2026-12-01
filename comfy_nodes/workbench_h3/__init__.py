"""ComfyUI node for packing the source H3 video and audio latents."""

from __future__ import annotations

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


NODE_CLASS_MAPPINGS = {"WorkbenchH3PackLatents": WorkbenchH3PackLatents}
NODE_DISPLAY_NAME_MAPPINGS = {
    "WorkbenchH3PackLatents": "Workbench: Pack H3 Video and Audio Latents"
}
