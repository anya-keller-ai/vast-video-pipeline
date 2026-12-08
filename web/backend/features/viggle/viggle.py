"""Viggle Remake: request checks, ComfyUI graph from the pinned workflow, Tela args."""

from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from ...platform.comfy import ComfyPrompt
from ...platform.config import WORKFLOWS_ROOT
from ...platform.model_registry import model_target

VIGGLE_MODES = ("swap", "edit")
VIGGLE_RESOLUTIONS: dict[str, tuple[int, int]] = {
    "832x480": (832, 480),
    "1344x768": (1344, 768),
}
# ComfyUI's RemakeConditioning caps the short edge at 736; 1344x768 is Tela-only.
COMFY_MAX_SHORT_EDGE = 736
VIGGLE_MIN_FRAMES = 90
VIGGLE_MAX_FRAMES = 345
VIGGLE_MAX_REFS = 4
VIGGLE_SAMPLER_SIGMAS: dict[str, str] = {
    "swap": "1.0, 0.990476, 0.965243, 0.923077, 0.8, 0.631579, 0.0",
    "edit": "1.0, 0.983607, 0.96, 0.923077, 0.857143, 0.705882, 0.0",
}
WORKFLOW_FILES: dict[str, str] = {
    "swap": "remake_swap_api.json",
    "edit": "remake_edit_api.json",
}
VIGGLE_TELA_PRESET = "viggle-remake"
VIGGLE_ENGINE_TELA = "tela"
VIGGLE_ENGINE_COMFYUI = "comfyui"
VIGGLE_ENGINES = (VIGGLE_ENGINE_COMFYUI, VIGGLE_ENGINE_TELA)
VIGGLE_INT8_ASSET = {
    "swap": "viggle_remake_swap_int8",
    "edit": "viggle_remake_edit_int8",
}
VIGGLE_TEXT_ENCODER_ASSET = "h3_text_encoder_int8"
VIGGLE_VIDEO_VAE_INT8_ASSET = "h3_video_vae_int8"


@dataclass(frozen=True, slots=True)
class ViggleRequest:
    mode: str
    width: int
    height: int
    frames: int
    seed: int
    prompt: str
    pins: tuple[int, ...]
    refs: tuple[str, ...]
    source: str
    engine: str

    def validate(self) -> None:
        if self.mode not in VIGGLE_MODES:
            raise ValueError("Viggle: swap или edit.")
        if self.engine not in VIGGLE_ENGINES:
            raise ValueError("Viggle: движок comfyui или tela.")
        if (self.width, self.height) not in VIGGLE_RESOLUTIONS.values():
            raise ValueError("Viggle: разрешение 832×480 или 1344×768.")
        if (
            self.engine == VIGGLE_ENGINE_COMFYUI
            and min(self.width, self.height) > COMFY_MAX_SHORT_EDGE
        ):
            raise ValueError(
                "В ComfyUI доступно до 1280×736; 1344×768 — только в Tela."
            )
        if (
            not VIGGLE_MIN_FRAMES <= self.frames <= VIGGLE_MAX_FRAMES
            or (self.frames - 5) % 17
        ):
            raise ValueError("Viggle: кадры от 90 до 345 по сетке 17n+5.")
        if not 1 <= len(self.refs) <= VIGGLE_MAX_REFS:
            raise ValueError("Viggle: от 1 до 4 референсов.")
        if self.pins and len(self.pins) != len(self.refs):
            raise ValueError("Viggle: один pin на каждый референс или пусто.")
        if any(not 0 <= pin < self.frames for pin in self.pins):
            raise ValueError("Viggle: pin вне диапазона кадров.")
        if not self.prompt.strip():
            raise ValueError("Viggle: нужен промт в шестисекционном формате.")


@dataclass(frozen=True, slots=True)
class ViggleModelFiles:
    diffusion: str
    text_encoder: str
    video_vae: str
    audio_vae: str


def _use_merged_int8(
    graph: dict[str, dict[str, object]],
    by_class: dict[str, list[str]],
    models: ViggleModelFiles,
) -> None:
    def ids(class_type: str) -> list[str]:
        found = by_class.get(class_type, [])
        if not found:
            raise ValueError(f"Workflow Viggle без узла {class_type}.")
        return found

    unet_id = ids("UNETLoader")[0]
    unet_inputs = graph[unet_id]["inputs"]
    assert isinstance(unet_inputs, dict)
    unet_inputs["unet_name"] = models.diffusion
    for lora_id in ids("LoraLoaderBypassModelOnly"):
        for node in graph.values():
            node_inputs = node["inputs"]
            assert isinstance(node_inputs, dict)
            if node_inputs.get("model") == [lora_id, 0]:
                node_inputs["model"] = [unet_id, 0]
        del graph[lora_id]
        by_class["LoraLoaderBypassModelOnly"] = []
    clip_inputs = graph[ids("CLIPLoader")[0]]["inputs"]
    assert isinstance(clip_inputs, dict)
    clip_inputs["clip_name"] = models.text_encoder
    for vae_id in ids("VAELoader"):
        vae_inputs = graph[vae_id]["inputs"]
        assert isinstance(vae_inputs, dict)
        vae_inputs["vae_name"] = (
            models.audio_vae
            if "audio" in str(vae_inputs["vae_name"])
            else models.video_vae
        )


def load_viggle_workflow(mode: str) -> dict[str, object]:
    if mode not in WORKFLOW_FILES:
        raise ValueError("Viggle: swap или edit.")
    path = WORKFLOWS_ROOT / "viggle-remake" / WORKFLOW_FILES[mode]
    value: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Workflow Viggle должен быть JSON-объектом.")
    return value


def build_viggle_comfy_prompt(
    request: ViggleRequest,
    source_filename: str,
    ref_filenames: Sequence[str],
    output_prefix: str,
    models: ViggleModelFiles,
) -> ComfyPrompt:
    """Fill the pinned Viggle API workflow; nodes are looked up by class, not by id.

    The template loads the bf16 base with a bypass LoRA. Here the Viggle int8 file
    already contains the LoRA, so the diffusion loader feeds the keyframe node directly.
    """
    request.validate()
    if len(ref_filenames) != len(request.refs):
        raise ValueError("Viggle: число файлов не совпадает с референсами.")
    graph = cast(
        dict[str, dict[str, object]], copy.deepcopy(load_viggle_workflow(request.mode))
    )
    by_class: dict[str, list[str]] = {}
    for node_id, node in graph.items():
        by_class.setdefault(str(node["class_type"]), []).append(node_id)

    def single(class_type: str) -> dict[str, object]:
        ids = by_class.get(class_type, [])
        if len(ids) != 1:
            raise ValueError(
                f"Workflow Viggle должен содержать ровно один узел {class_type}."
            )
        inputs = graph[ids[0]]["inputs"]
        assert isinstance(inputs, dict)
        return cast(dict[str, object], inputs)

    _use_merged_int8(graph, by_class, models)
    single("LoadVideo")["file"] = source_filename
    single("RemakeConditioning").update(
        {
            "prompt": request.prompt,
            "frames": request.frames,
            "short_edge": min(request.width, request.height),
            "pins": ",".join(str(pin) for pin in request.pins),
        }
    )
    single("RemakeNoise")["seed"] = request.seed
    single("ManualSigmas")["sigmas"] = VIGGLE_SAMPLER_SIGMAS[request.mode]
    single("SaveVideo")["filename_prefix"] = output_prefix
    single("CreateVideo")["fps"] = 24.0
    conditioning = single("RemakeConditioning")
    for index, filename in enumerate(ref_filenames, start=1):
        load_id = f"ref_image_{index}"
        graph[load_id] = {"class_type": "LoadImage", "inputs": {"image": filename}}
        conditioning[f"ref_{index}"] = [load_id, 0]
    for index in range(len(ref_filenames) + 1, VIGGLE_MAX_REFS + 1):
        conditioning.pop(f"ref_{index}", None)
    return cast(ComfyPrompt, graph)


def build_tela_viggle_args(
    binary: Path,
    model_root: Path,
    request: ViggleRequest,
    source: Path,
    refs: Sequence[Path],
    prompt_file: Path,
    output: Path,
) -> list[str]:
    """`tela render` with the Viggle Remake preset; the source video is a guide."""
    request.validate()
    if len(refs) != len(request.refs):
        raise ValueError("Viggle: число файлов не совпадает с референсами.")

    def model_path(asset: str) -> str:
        return str(model_root / model_target(asset))

    args = [
        str(binary),
        "render",
        "--preset",
        VIGGLE_TELA_PRESET,
        "--checkpoint",
        model_path(VIGGLE_INT8_ASSET[request.mode]),
        "--text-encoder",
        model_path(VIGGLE_TEXT_ENCODER_ASSET),
        "--remake",
        "on",
        "--quant",
        "dit=int8",
        "--ref",
        str(source),
    ]
    for ref in refs:
        args += ["--ref", str(ref)]
    if request.pins:
        args += ["--pins", ",".join(str(pin) for pin in request.pins)]
    args += [
        "--audio",
        "forced",
        "--size",
        f"{request.width}x{request.height}",
        "--frames",
        str(request.frames),
        "--seed",
        str(request.seed),
        "--preview",
        "off",
        "--prompt",
        f"@{prompt_file}",
        "-o",
        str(output),
    ]
    return args
