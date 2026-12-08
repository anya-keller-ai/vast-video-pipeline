"""FaceRefine: the pinned H3 face-refine graph, retuned for Pika LoRA sampling."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import cast

from ...platform.config import WORKFLOWS_ROOT

WORKFLOW_FILE = "H3_Face_Refine_Auto_Select.json"
FACE_SELECT = "largest_face"
# Pika H3 Flex (FL2VA) is trained for lcm sampling; the example used er_sde + turbo.
PIKA_SAMPLER = "lcm"
PIKA_STEPS = 6
PIKA_DENOISE = 0.4
PIKA_LORA_STRENGTH = 1.0
NODE_VIDEO = "1"
NODE_CROP = "2"
NODE_CHARACTER = "6"
NODE_PROMPT = "9"
NODE_NOISE = "17"
NODE_SAMPLER = "15"
NODE_SCHEDULER = "16"
NODE_LORA = "12"
NODE_UNET = "108"
NODE_CLIP = "109"
NODE_VIDEO_VAE = "4"
NODE_AUDIO_VAE = "5"
NODE_OUTPUT = "23"
FACEREFINE_OUTPUT_NODE = NODE_OUTPUT


@dataclass(frozen=True, slots=True)
class FaceRefineRequest:
    video_path: str
    character_filename: str
    prompt: str
    seed: int
    output_prefix: str
    diffusion_model: str
    text_encoder: str
    video_vae: str
    audio_vae: str
    lora: str

    def validate(self) -> None:
        if not self.prompt.strip():
            raise ValueError("FaceRefine: нужен промт (текст клипа).")
        if not 0 <= self.seed < 2**64:
            raise ValueError("FaceRefine: seed от 0 до 2⁶⁴−1.")
        if not self.video_path or not self.character_filename:
            raise ValueError("FaceRefine: нужны видео и кадр персонажа.")


def load_facerefine_ui_workflow() -> dict[str, object]:
    path = WORKFLOWS_ROOT / "facerefine" / WORKFLOW_FILE
    value = cast(object, json.loads(path.read_text(encoding="utf-8")))
    if not isinstance(value, dict):
        raise ValueError("Workflow FaceRefine должен быть JSON-объектом.")
    return cast(dict[str, object], value)


def _node(workflow: dict[str, object], node_id: str) -> dict[str, object]:
    for raw in cast(list[object], workflow["nodes"]):
        node = cast(dict[str, object], raw)
        if str(node["id"]) == node_id:
            return node
    raise ValueError(f"В workflow FaceRefine нет узла {node_id}.")


def _set_widget(
    workflow: dict[str, object], node_id: str, index: int, value: object
) -> None:
    widgets = cast(list[object], _node(workflow, node_id)["widgets_values"])
    widgets[index] = value


def build_facerefine_ui_workflow(request: FaceRefineRequest) -> dict[str, object]:
    """Retune the example graph for Pika: lcm, 6 steps, Pika LoRA; keep the rest."""
    request.validate()
    workflow = copy.deepcopy(load_facerefine_ui_workflow())
    video_inputs = cast(
        dict[str, object], _node(workflow, NODE_VIDEO)["widgets_values"]
    )
    video_inputs["video"] = request.video_path
    _set_widget(workflow, NODE_CHARACTER, 0, request.character_filename)
    _set_widget(workflow, NODE_PROMPT, 0, request.prompt)
    _set_widget(workflow, NODE_NOISE, 0, request.seed)
    _set_widget(workflow, NODE_SAMPLER, 0, PIKA_SAMPLER)
    _set_widget(workflow, NODE_SCHEDULER, 1, PIKA_STEPS)
    _set_widget(workflow, NODE_SCHEDULER, 2, PIKA_DENOISE)
    _set_widget(workflow, NODE_LORA, 0, request.lora)
    _set_widget(workflow, NODE_LORA, 1, PIKA_LORA_STRENGTH)
    _set_widget(workflow, NODE_UNET, 0, request.diffusion_model)
    _set_widget(workflow, NODE_CLIP, 0, request.text_encoder)
    _set_widget(workflow, NODE_VIDEO_VAE, 0, request.video_vae)
    _set_widget(workflow, NODE_AUDIO_VAE, 0, request.audio_vae)
    output = _node(workflow, NODE_OUTPUT)
    output_inputs = cast(dict[str, object], output["widgets_values"])
    output_inputs["filename_prefix"] = request.output_prefix
    return workflow
