"""Test-only contract: ComfyUI /object_info built from the pinned H3 workflows."""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

from .open_h3 import load_open_h3_workflow

MODEL_SUFFIXES = (".safetensors", ".pth")
# Real /object_info entries captured from the pinned ComfyUI build: these nodes
# use optional widgets and nested dynamic combos that a synthetic schema hides.
REAL_SCHEMA_PATH = (
    Path(__file__).parent / "fixtures" / "comfyui_8c0b9b2e_dynamic_nodes.json"
)
REAL_SCHEMAS = cast(
    dict[str, object], json.loads(REAL_SCHEMA_PATH.read_text(encoding="utf-8"))
)
WIDGET_NAMES = {
    "LoadVideo": ("video",),
    "UNETLoader": ("unet_name", "weight_dtype"),
    "CLIPLoader": ("clip_name", "type", "device"),
    "VAELoader": ("vae_name",),
    "CLIPTextEncode": ("text",),
    "RandomNoise": ("noise_seed", "control_after_generate"),
    "OpenH3ICPrompt": ("caption",),
    "OpenH3ICDraft": (
        "source_fps",
        "target_width",
        "target_height",
        "frame_count",
        "output_fps",
        "fit",
        "audio_mode",
    ),
    "MiniMaxH3ReferenceToVideo": (
        "prompt",
        "width",
        "height",
        "length",
        "ref_image_size",
    ),
    "OpenH3RegenPrepareDraft": (
        "source_fps",
        "size",
        "max_frames",
        "fps",
    ),
    "CreateVideo": ("fps", "bit_depth", "color_space", "codec"),
    "SaveVideo": (
        "filename_prefix",
        "format",
        "format.codec",
        "format.codec.encoding",
    ),
    "MinimaxH3LatentUpscaler3D": (
        "model_name",
        "mode",
        "mode.width",
        "mode.height",
        "align",
        "enable_temporal_chunking",
        "force_unload",
        "device",
        "precision",
    ),
    "VAEDecodeTiled": (
        "tile_size",
        "overlap",
        "temporal_size",
        "temporal_overlap",
    ),
}


def mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError("Expected a mapping")
    return cast(dict[str, object], value)


def nodes(workflow: dict[str, object]) -> list[dict[str, object]]:
    raw_nodes = workflow.get("nodes")
    if not isinstance(raw_nodes, list):
        raise AssertionError("Workflow has no nodes")
    return [mapping(value) for value in cast(list[object], raw_nodes)]


def node_of_type(workflow: dict[str, object], node_type: str) -> dict[str, object]:
    matches = [node for node in nodes(workflow) if node.get("type") == node_type]
    if len(matches) != 1:
        raise AssertionError(f"Expected exactly one {node_type} node")
    return matches[0]


def object_info(route: str) -> dict[str, object]:
    workflow = load_open_h3_workflow(route)
    result: dict[str, object] = {}
    for node in nodes(workflow):
        node_type = str(node["type"])
        if node_type in REAL_SCHEMAS:
            result[node_type] = json.loads(json.dumps(REAL_SCHEMAS[node_type]))
            continue
        widgets = node.get("widgets_values")
        widget_values = widgets if isinstance(widgets, list) else []
        names = WIDGET_NAMES.get(
            node_type, tuple(f"widget_{index}" for index in range(len(widget_values)))
        )
        if node_type == "CreateVideo" and len(widget_values) == 3:
            names = names[:3]
        if node_type == "OpenH3RegenPrepareDraft":
            names = ("source_fps", "size", "max_frames", "fps")
        if len(names) != len(widget_values) and node_type not in {
            "OpenH3RegenPrepareDraft",
            "SaveVideo",
            "MinimaxH3LatentUpscaler3D",
            "VAEDecodeTiled",
        }:
            raise AssertionError(f"Unexpected widget schema for {node_type}")
        fields: dict[str, object] = {}
        for index, name in enumerate(names):
            value = widget_values[index] if index < len(widget_values) else ""
            if isinstance(value, str) and value.lower().endswith(MODEL_SUFFIXES):
                fields[name] = ["COMBO", {"choices": [value]}]
            else:
                fields[name] = ["STRING", {}]
        if node_type == "SaveVideo":
            fields.update(
                {
                    "filename_prefix": ["STRING", {}],
                    "format": ["COMFY_DYNAMICCOMBO_V3", {}],
                    "format.codec": ["COMFY_DYNAMICCOMBO_V3", {}],
                    "format.codec.encoding": ["COMFY_DYNAMICCOMBO_V3", {}],
                }
            )
        if node_type == "MinimaxH3LatentUpscaler3D":
            fields.update(
                {
                    name: ["COMFY_DYNAMICCOMBO_V3", {}]
                    for name in WIDGET_NAMES[node_type]
                    if name != "model_name"
                }
            )
        if node_type == "VAEDecodeTiled":
            fields.update(
                {
                    "tile_size": ["INT", {}],
                    "overlap": ["INT", {}],
                    "temporal_size": ["INT", {}],
                    "temporal_overlap": ["INT", {}],
                }
            )
        existing = result.get(node_type)
        if existing is None:
            result[node_type] = {
                "input": {"required": fields, "optional": {}},
                "input_order": {
                    "required": list(fields),
                    "optional": [],
                },
            }
        else:
            existing_fields = mapping(mapping(existing["input"])["required"])
            for name, spec in fields.items():
                if name not in existing_fields:
                    existing_fields[name] = spec
                    continue
                if isinstance(spec, list) and isinstance(existing_fields[name], list):
                    incoming_options = (
                        cast(list[object], spec)[1]
                        if len(cast(list[object], spec)) > 1
                        else None
                    )
                    current_spec = cast(list[object], existing_fields[name])
                    current_options = current_spec[1] if len(current_spec) > 1 else None
                    if isinstance(incoming_options, dict) and isinstance(
                        current_options, dict
                    ):
                        current_choices = current_options.get("choices")
                        incoming_choices = incoming_options.get("choices")
                        if isinstance(current_choices, list) and isinstance(
                            incoming_choices, list
                        ):
                            current_choices.extend(incoming_choices)
            existing_order = mapping(existing["input_order"])
            required_order = cast(list[object], existing_order["required"])
            for name in fields:
                if name not in required_order:
                    required_order.append(name)
    return result
