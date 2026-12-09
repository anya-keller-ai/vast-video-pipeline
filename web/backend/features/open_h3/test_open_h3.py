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
from .testing import MODEL_SUFFIXES
from .testing import mapping as _mapping
from .testing import node_of_type as _node
from .testing import nodes as _nodes
from .testing import object_info as _object_info

ROUTE_KEYS = tuple(ROUTES)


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

    def test_static_tiled_vae_workflows_include_temporal_inputs(self) -> None:
        for route in (
            "open_h3_ic_2k",
            "open_h3_ic_4k",
            "latent_upscale_2k_to_4k",
        ):
            with self.subTest(route=route):
                workflow = load_open_h3_workflow(route)
                vae = _node(workflow, "VAEDecodeTiled")
                inputs = vae.get("inputs")
                self.assertIsInstance(inputs, list)
                input_values = cast(list[object], inputs)
                input_names = [_mapping(value)["name"] for value in input_values]
                self.assertIn("temporal_size", input_names)
                self.assertIn("temporal_overlap", input_names)
                self.assertEqual(vae.get("widgets_values"), [512, 64, 64, 8])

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

    def test_readiness_requires_tiled_vae_temporal_fields(self) -> None:
        for field in ("temporal_size", "temporal_overlap"):
            with self.subTest(field=field):
                info = copy.deepcopy(_object_info("open_h3_ic_2k"))
                vae_info = _mapping(info["VAEDecodeTiled"])
                input_schema = _mapping(vae_info["input"])
                required = _mapping(input_schema["required"])
                _ = required.pop(field)
                input_order = _mapping(vae_info["input_order"])
                input_order["required"] = [
                    value
                    for value in cast(list[object], input_order["required"])
                    if value != field
                ]

                inspection = inspect_open_h3_readiness("open_h3_ic_2k", info)

                self.assertEqual(
                    inspection.schema_issues,
                    (f"VAEDecodeTiled: отсутствуют поля схемы {field}.",),
                )

    def test_license_issues_are_warnings_that_do_not_block_readiness(
        self,
    ) -> None:
        for route in ROUTE_KEYS:
            with self.subTest(route=route):
                inspection = inspect_open_h3_readiness(route, _object_info(route))
                self.assertEqual(inspection.missing_nodes, ())
                self.assertEqual(inspection.missing_models, ())
                self.assertEqual(inspection.schema_issues, ())
                self.assertTrue(inspection.license_issues)
                self.assertTrue(inspection.ready)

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
                    tiled_vae = next(
                        node
                        for node in graph.values()
                        if node["class_type"] == "VAEDecodeTiled"
                    )
                    self.assertEqual(tiled_vae["inputs"]["tile_size"], 512)
                    self.assertEqual(tiled_vae["inputs"]["overlap"], 64)
                    self.assertEqual(tiled_vae["inputs"]["temporal_size"], 64)
                    self.assertEqual(tiled_vae["inputs"]["temporal_overlap"], 8)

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


class ComfyUiSchemaCompatibilityTests(unittest.TestCase):
    def test_nested_dynamic_combo_fields_are_expanded_with_dotted_names(self) -> None:
        from .open_h3 import _schema_field_names
        from .testing import REAL_SCHEMAS

        save_video = _schema_field_names(_mapping(REAL_SCHEMAS["SaveVideo"]))
        upscaler = _schema_field_names(
            _mapping(REAL_SCHEMAS["MinimaxH3LatentUpscaler3D"])
        )

        self.assertLessEqual(
            {"format", "format.codec", "format.codec.encoding"}, save_video
        )
        self.assertLessEqual({"mode", "mode.width", "mode.height"}, upscaler)

    def test_control_after_generate_value_is_skipped(self) -> None:
        from .open_h3 import _widget_inputs

        node_info: dict[str, object] = {
            "input": {
                "required": {
                    "noise_seed": [
                        "INT",
                        {"default": 0, "control_after_generate": True},
                    ]
                }
            },
            "input_order": {"required": ["noise_seed"]},
        }
        node: dict[str, object] = {"widgets_values": [42, "randomize"]}

        self.assertEqual(_widget_inputs(node, node_info), {"noise_seed": 42})

    def test_create_video_uses_explicit_inputs_despite_new_optional_widgets(
        self,
    ) -> None:
        route = "latent_upscale_2k_to_4k"
        info = _object_info(route)
        prompt = build_open_h3_prompt(route, info, "in.mp4", "", "job", 1, 24.0, 120)
        create = next(
            node for node in prompt.values() if node["class_type"] == "CreateVideo"
        )

        self.assertEqual(create["inputs"]["bit_depth"], 8)
        self.assertEqual(create["inputs"]["color_space"], "sRGB")
        self.assertNotIn("chroma_subsampling", create["inputs"])
