from __future__ import annotations

import copy
import unittest
from typing import cast

from .open_h3 import (
    ROUTES,
    OpenH3WorkflowError,
    build_open_h3_prompt,
    inspect_open_h3_readiness,
    is_loopback_comfy_url,
    is_supported_open_h3_frame_count,
    load_open_h3_workflow,
    route_bundle_id,
    validate_open_h3_workflow,
    workflow_node_classes,
)

ROUTE_KEYS = tuple(ROUTES)
MODEL_SUFFIXES = (".safetensors", ".pth")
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
    "VAEDecodeTiled": ("tile_size", "overlap"),
}


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError("Expected a mapping")
    return cast(dict[str, object], value)


def _nodes(workflow: dict[str, object]) -> list[dict[str, object]]:
    raw_nodes = workflow.get("nodes")
    if not isinstance(raw_nodes, list):
        raise AssertionError("Workflow has no nodes")
    return [_mapping(value) for value in cast(list[object], raw_nodes)]


def _node(workflow: dict[str, object], node_type: str) -> dict[str, object]:
    matches = [node for node in _nodes(workflow) if node.get("type") == node_type]
    if len(matches) != 1:
        raise AssertionError(f"Expected exactly one {node_type} node")
    return matches[0]


def _object_info(route: str) -> dict[str, object]:
    workflow = load_open_h3_workflow(route)
    result: dict[str, object] = {}
    for node in _nodes(workflow):
        node_type = str(node["type"])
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
            existing_fields = _mapping(_mapping(existing["input"])["required"])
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
            existing_order = _mapping(existing["input_order"])
            required_order = cast(list[object], existing_order["required"])
            for name in fields:
                if name not in required_order:
                    required_order.append(name)
    return result


def _audio_source_type(workflow: dict[str, object]) -> str:
    create = _node(workflow, "CreateVideo")
    inputs = create.get("inputs")
    if not isinstance(inputs, list):
        raise AssertionError("CreateVideo has no inputs")
    audio = next(
        _mapping(item)
        for item in cast(list[object], inputs)
        if _mapping(item).get("name") == "audio"
    )
    link_id = audio.get("link")
    links = workflow.get("links")
    if not isinstance(link_id, int) or not isinstance(links, list):
        raise AssertionError("CreateVideo audio input is not linked")
    link = next(
        cast(list[object], item)
        for item in cast(list[object], links)
        if isinstance(item, list) and item[0] == link_id
    )
    source_id = link[1]
    source = next(node for node in _nodes(workflow) if node.get("id") == source_id)
    return str(source.get("type"))


class OpenH3WorkflowTests(unittest.TestCase):
    def test_all_static_workflows_have_consistent_graphs_and_audio(self) -> None:
        for route in ROUTE_KEYS:
            with self.subTest(route=route):
                workflow = load_open_h3_workflow(route)
                validate_open_h3_workflow(workflow)
                self.assertIn("SaveVideo", workflow_node_classes(route))
                source_type = _audio_source_type(workflow)
                if route == "nvidia_regenerate_2k":
                    self.assertEqual(source_type, "OpenH3RegenFinish")
                elif route == "latent_upscale_2k_to_4k":
                    self.assertEqual(source_type, "GetVideoComponents")
                else:
                    self.assertEqual(source_type, "OpenH3ICDraft")

    def test_nvidia_graph_has_only_manual_local_prompt_path(self) -> None:
        workflow = load_open_h3_workflow("nvidia_regenerate_2k")
        node_types = {str(node.get("type")) for node in _nodes(workflow)}
        self.assertIn("CLIPTextEncode", node_types)
        self.assertNotIn("OpenH3VideoToPrompt", node_types)
        self.assertNotIn("OpenH3SaveRefinedLatent", node_types)
        self.assertNotIn("BlockSparseAttention", node_types)
        prepare = _node(workflow, "OpenH3RegenPrepareDraft")
        self.assertEqual(prepare["widgets_values"][1], 360)

    def test_ic_graphs_use_current_tiled_and_dynamic_upscaler_nodes(self) -> None:
        for route in ("open_h3_ic_2k", "open_h3_ic_4k"):
            with self.subTest(route=route):
                workflow = load_open_h3_workflow(route)
                types = {str(node.get("type")) for node in _nodes(workflow)}
                self.assertIn("VAEDecodeTiled", types)
                self.assertIn("MinimaxH3LatentUpscaler3D", types)
                self.assertNotIn("LynnRealH3VAELoader", types)
                self.assertNotIn("MiniMaxH3LatentUpscaleWithModel", types)

    def test_workflow_model_choices_match_manifest_root_targets(self) -> None:
        for route in ROUTE_KEYS:
            with self.subTest(route=route):
                workflow = load_open_h3_workflow(route)
                for node in _nodes(workflow):
                    widget_values = node.get("widgets_values")
                    if not isinstance(widget_values, list):
                        continue
                    for value in widget_values:
                        if isinstance(value, str) and value.lower().endswith(
                            MODEL_SUFFIXES
                        ):
                            self.assertNotIn("/", value)
                            self.assertNotIn("\\\\", value)

    def test_readiness_checks_nodes_models_schema_and_license_without_network(
        self,
    ) -> None:
        for route in ROUTE_KEYS:
            with self.subTest(route=route):
                inspection = inspect_open_h3_readiness(route, _object_info(route))
                self.assertEqual(inspection.missing_nodes, ())
                self.assertEqual(inspection.missing_models, ())
                self.assertEqual(inspection.schema_issues, ())
                self.assertTrue(inspection.license_issues)
                self.assertFalse(inspection.ready)

    def test_builder_uses_exact_dynamiccombo_fields_and_retains_audio(self) -> None:
        for route in ROUTE_KEYS:
            with self.subTest(route=route):
                prompt_text = (
                    "A quiet harbor at dawn"
                    if route != "latent_upscale_2k_to_4k"
                    else ""
                )
                graph = build_open_h3_prompt(
                    route,
                    _object_info(route),
                    "workbench-source.mp4",
                    prompt_text,
                    "job123",
                    42,
                    24.0,
                    124 if route in {"open_h3_ic_2k", "open_h3_ic_4k"} else 120,
                )
                save_id = next(
                    node_id
                    for node_id, node in graph.items()
                    if node["class_type"] == "SaveVideo"
                )
                save_inputs = graph[save_id]["inputs"]
                self.assertEqual(save_inputs["format"], "mp4")
                self.assertEqual(save_inputs["format.codec"], "h264")
                self.assertEqual(save_inputs["format.codec.encoding"], "auto")
                self.assertEqual(
                    save_inputs["filename_prefix"],
                    f"video/open_h3_{route}/job123",
                )
                if route != "nvidia_regenerate_2k":
                    upscaler = next(
                        node
                        for node in graph.values()
                        if node["class_type"] == "MinimaxH3LatentUpscaler3D"
                    )
                    self.assertEqual(upscaler["inputs"]["mode"], "target dimensions")
                    self.assertIn("mode.width", upscaler["inputs"])
                    self.assertIn("mode.height", upscaler["inputs"])

    def test_ic_frame_count_matches_pinned_node_temporal_grid(self) -> None:
        for route in ("open_h3_ic_2k", "open_h3_ic_4k"):
            with self.subTest(route=route):
                for frame_count in (124, 141, 362):
                    self.assertTrue(
                        is_supported_open_h3_frame_count(route, frame_count)
                    )
                for frame_count in (120, 125, 361):
                    self.assertFalse(
                        is_supported_open_h3_frame_count(route, frame_count)
                    )
        for route in ("nvidia_regenerate_2k", "latent_upscale_2k_to_4k"):
            with self.subTest(route=route):
                self.assertTrue(is_supported_open_h3_frame_count(route, 120))
                self.assertTrue(is_supported_open_h3_frame_count(route, 360))
                self.assertFalse(is_supported_open_h3_frame_count(route, 361))

    def test_prompt_and_duration_constraints(self) -> None:
        route = "open_h3_ic_2k"
        info = _object_info(route)
        with self.assertRaises(ValueError):
            build_open_h3_prompt(route, info, "draft.mp4", " ", "job", 1, 24.0, 120)
        with self.assertRaises(ValueError):
            build_open_h3_prompt(route, info, "draft.mp4", "text", "job", 1, 24.0, 361)
        with self.assertRaises(ValueError):
            build_open_h3_prompt(
                "latent_upscale_2k_to_4k",
                _object_info("latent_upscale_2k_to_4k"),
                "source.mp4",
                "not used",
                "job",
                1,
                24.0,
                120,
            )

    def test_loopback_url_gate(self) -> None:
        self.assertTrue(is_loopback_comfy_url("http://127.0.0.1:8188"))
        self.assertTrue(is_loopback_comfy_url("http://[::1]:8188"))
        self.assertTrue(is_loopback_comfy_url("http://localhost:8188"))
        self.assertFalse(is_loopback_comfy_url("http://192.0.2.1:8188"))
        self.assertFalse(is_loopback_comfy_url("https://comfy.example.com"))
        self.assertFalse(is_loopback_comfy_url("file:///tmp/comfy"))

    def test_invalid_graph_is_rejected(self) -> None:
        workflow = load_open_h3_workflow("open_h3_ic_2k")
        broken = copy.deepcopy(workflow)
        links = cast(list[object], broken["links"])
        links.append(copy.deepcopy(links[0]))
        with self.assertRaises(OpenH3WorkflowError):
            validate_open_h3_workflow(broken)


class RouteBundleTests(unittest.TestCase):
    def test_each_route_checks_its_own_model_bundle(self) -> None:
        self.assertEqual(
            route_bundle_id("nvidia_regenerate_2k"), "nvidia_regenerate_2k"
        )
        self.assertEqual(route_bundle_id("open_h3_ic_2k"), "open_h3_ic")
        self.assertEqual(route_bundle_id("open_h3_ic_4k"), "open_h3_ic")
        self.assertEqual(
            route_bundle_id("latent_upscale_2k_to_4k"),
            "open_h3_latent_upscale_2k_to_4k",
        )
        self.assertNotIn("h3_base", {route_bundle_id(route) for route in ROUTE_KEYS})


class WidgetSpecTests(unittest.TestCase):
    def test_combo_choice_lists_are_not_treated_as_hashable_types(self) -> None:
        from .open_h3 import _is_widget_spec

        self.assertTrue(_is_widget_spec(["INT", {"default": 1}]))
        self.assertTrue(_is_widget_spec(["COMFY_DYNAMICCOMBO_V3", {}]))
        self.assertTrue(_is_widget_spec([["a.safetensors", "b.safetensors"]]))
        self.assertFalse(_is_widget_spec([]))
        self.assertFalse(_is_widget_spec("INT"))


class ComboWidgetSpecTests(unittest.TestCase):
    def test_combo_lists_count_as_widgets(self) -> None:
        from .open_h3 import _is_widget_spec

        self.assertTrue(_is_widget_spec([["model_a.safetensors"], {}]))
        self.assertFalse(_is_widget_spec([]))
