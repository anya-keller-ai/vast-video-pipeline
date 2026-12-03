from __future__ import annotations

import unittest
from typing import cast

from .context_loop import (
    ContextLoopWorkflowError,
    canonical_frame_count,
    context_loop_output_node_id,
    context_loop_scene_lengths,
    inspect_context_loop_readiness,
    required_model_files,
    ui_workflow_to_prompt,
    workflow_node_classes,
)


class ContextLoopPlanningTests(unittest.TestCase):
    def test_splits_source_length_on_h3_grid_with_masked_overlap(self) -> None:
        self.assertEqual(context_loop_scene_lengths(311), (175, 175))
        self.assertEqual(context_loop_scene_lengths(192), (192,))
        lengths = context_loop_scene_lengths(515)
        self.assertEqual(lengths, (175, 243, 175))
        self.assertEqual(sum(lengths) - 39 * (len(lengths) - 1), 515)

    def test_rejects_non_h3_frame_grid_and_short_source(self) -> None:
        for frame_count in (174, 176, 310):
            with (
                self.subTest(frame_count=frame_count),
                self.assertRaises(ContextLoopWorkflowError),
            ):
                context_loop_scene_lengths(frame_count)

    def test_converts_source_frame_count_to_h3_clock(self) -> None:
        self.assertEqual(canonical_frame_count(311, 24.0), 311)
        self.assertEqual(canonical_frame_count(300, 30.0), 240)


class ContextLoopWorkflowTests(unittest.TestCase):
    def test_pinned_workflows_have_one_active_output_assembler(self) -> None:
        self.assertEqual(context_loop_output_node_id("masked_video_inpaint"), "20")
        self.assertEqual(
            context_loop_output_node_id("ref2v_masked_video_inpaint"), "20"
        )

    def test_workflows_have_distinct_pinned_diffusion_models(self) -> None:
        masked = required_model_files("masked_video_inpaint")
        ref2v = required_model_files("ref2v_masked_video_inpaint")
        self.assertEqual(
            masked["UNETLoader"],
            ("unet_name", "minimax_h3_fl2va_pruned_int8_convrot.safetensors"),
        )
        self.assertEqual(
            ref2v["UNETLoader"],
            ("unet_name", "minimax_h3_ref2va_pruned_int8_convrot.safetensors"),
        )
        self.assertIn("ImageToMask", workflow_node_classes("masked_video_inpaint"))

    def test_readiness_checks_exact_model_files_and_required_nodes(self) -> None:
        workflow = "masked_video_inpaint"
        object_info: dict[str, object] = {
            node_type: {} for node_type in workflow_node_classes(workflow)
        }
        choices: dict[str, dict[str, list[str]]] = {}
        for node_type, (input_name, filename) in required_model_files(workflow).items():
            class_name = (
                "VAELoader" if node_type.startswith("VAELoader:") else node_type
            )
            choices.setdefault(class_name, {}).setdefault(input_name, []).append(
                filename
            )
        for class_name, fields in choices.items():
            object_info[class_name] = {
                "input": {
                    "required": {
                        name: [filenames, {}] for name, filenames in fields.items()
                    }
                }
            }

        self.assertEqual(
            inspect_context_loop_readiness(workflow, object_info), ((), ())
        )
        object_info.pop("ImageToMask")
        missing_nodes, missing_models = inspect_context_loop_readiness(
            workflow, object_info
        )
        self.assertEqual(missing_nodes, ("ImageToMask",))
        self.assertEqual(missing_models, ())

        loader = cast(dict[str, object], object_info["UNETLoader"])
        inputs = cast(dict[str, object], loader["input"])
        required = cast(dict[str, object], inputs["required"])
        required["unet_name"] = [["unrelated.safetensors"], {}]
        _, missing_models = inspect_context_loop_readiness(workflow, object_info)
        self.assertIn(
            "minimax_h3_fl2va_pruned_int8_convrot.safetensors", missing_models
        )

    def test_ui_graph_conversion_maps_widgets_links_and_drops_muted_nodes(self) -> None:
        workflow: dict[str, object] = {
            "nodes": [
                {
                    "id": 1,
                    "type": "LoadImage",
                    "mode": 0,
                    "widgets_values": ["source.png"],
                    "inputs": [],
                },
                {
                    "id": 2,
                    "type": "ImageToMask",
                    "mode": 0,
                    "widgets_values": ["red"],
                    "inputs": [
                        {"name": "image", "type": "IMAGE", "link": 10},
                        {
                            "name": "channel",
                            "type": "COMBO",
                            "link": None,
                            "widget": {"name": "channel"},
                        },
                    ],
                },
                {
                    "id": 3,
                    "type": "PreviewImage",
                    "mode": 0,
                    "widgets_values": [],
                    "inputs": [
                        {"name": "images", "type": "IMAGE", "link": 11},
                        {"name": "recovery", "type": "IMAGE", "link": 12},
                    ],
                },
                {"id": 4, "type": "Note", "mode": 0, "widgets_values": []},
                {"id": 5, "type": "MutedNode", "mode": 2, "widgets_values": []},
            ],
            "links": [
                [10, 1, 0, 2, 0, "IMAGE"],
                [11, 2, 0, 3, 0, "MASK"],
                [12, 5, 0, 3, 1, "IMAGE"],
            ],
        }
        object_info: dict[str, object] = {
            "LoadImage": {
                "input": {"required": {"image": ["STRING", {"default": ""}]}},
                "input_order": {"required": ["image"]},
            },
            "ImageToMask": {
                "input": {
                    "required": {
                        "image": ["IMAGE", {}],
                        "channel": [["red", "green"], {"default": "red"}],
                    }
                },
                "input_order": {"required": ["image", "channel"]},
            },
            "PreviewImage": {
                "input": {"required": {"images": ["IMAGE", {}]}},
                "input_order": {"required": ["images"]},
            },
        }

        prompt = ui_workflow_to_prompt(workflow, object_info)
        self.assertEqual(prompt["1"]["inputs"]["image"], "source.png")
        self.assertEqual(prompt["2"]["inputs"]["image"], ["1", 0])
        self.assertEqual(prompt["2"]["inputs"]["channel"], "red")
        self.assertEqual(prompt["3"]["inputs"]["images"], ["2", 0])
        self.assertNotIn("recovery", prompt["3"]["inputs"])
        self.assertNotIn("4", prompt)
        self.assertNotIn("5", prompt)


if __name__ == "__main__":
    unittest.main()


class FrontendControlWidgetTests(unittest.TestCase):
    def test_trailing_control_after_generate_value_is_dropped(self) -> None:
        from .context_loop import _widget_inputs

        node: dict[str, object] = {
            "type": "RandomNoise",
            "widgets_values": [42, "randomize"],
        }
        info: dict[str, object] = {
            "input": {"required": {"noise_seed": ["INT", {"default": 0}]}},
            "input_order": {"required": ["noise_seed"]},
        }
        self.assertEqual(_widget_inputs(node, info), {"noise_seed": 42})


class IntegerComboWidgetTests(unittest.TestCase):
    def test_integer_combo_is_a_widget(self) -> None:
        from .context_loop import _is_widget_spec

        self.assertTrue(_is_widget_spec([[1, 5, 22], {"default": 22}]))
        self.assertTrue(_is_widget_spec([["video", "frames"], {"default": "video"}]))
        self.assertFalse(_is_widget_spec(["H3_CHAIN_PLAN", {}]))


class VideoUploadInputTests(unittest.TestCase):
    def test_load_video_uses_schema_upload_input_name(self) -> None:
        from .context_loop import ContextLoopWorkflowError, _video_upload_input_name

        info: dict[str, object] = {
            "LoadVideo": {
                "input": {
                    "required": {
                        "file": ["COMBO", {"video_upload": True, "options": ["a.mp4"]}]
                    }
                }
            }
        }
        self.assertEqual(_video_upload_input_name(info, "LoadVideo"), "file")
        with self.assertRaises(ContextLoopWorkflowError):
            _video_upload_input_name(
                {"LoadVideo": {"input": {"required": {}}}}, "LoadVideo"
            )


class ReviewNodeTests(unittest.TestCase):
    def test_interactive_review_is_disabled_for_automatic_runs(self) -> None:
        from .context_loop import WorkflowNode, _disable_interactive_review

        graph: dict[str, WorkflowNode] = {
            "27": {"class_type": "MiniMaxH3ChainReview", "inputs": {"enabled": True}},
            "20": {"class_type": "MiniMaxH3ChainAssemble", "inputs": {}},
        }
        _disable_interactive_review(graph)
        self.assertEqual(graph["27"]["inputs"]["enabled"], False)
        self.assertEqual(graph["20"]["inputs"], {})


class FrameSizeTests(unittest.TestCase):
    def test_plan_nodes_take_source_frame_size(self) -> None:
        from .context_loop import WorkflowNode, _apply_frame_size

        graph: dict[str, WorkflowNode] = {
            "23": {
                "class_type": "MiniMaxH3ChainPlanModern",
                "inputs": {"width": 960, "height": 544},
            },
            "24": {
                "class_type": "MiniMaxH3ChainPlanStudio",
                "inputs": {"width": 960, "height": 544},
            },
            "7": {"class_type": "MiniMaxH3ChainCurrent", "inputs": {}},
        }
        _apply_frame_size(graph, 1344, 768)
        self.assertEqual(graph["23"]["inputs"]["width"], 1344)
        self.assertEqual(graph["24"]["inputs"]["height"], 768)
        self.assertEqual(graph["7"]["inputs"], {})

    def test_rejects_size_not_on_h3_grid(self) -> None:
        from .context_loop import (
            ContextLoopWorkflowError,
            WorkflowNode,
            _apply_frame_size,
        )

        graph: dict[str, WorkflowNode] = {
            "23": {
                "class_type": "MiniMaxH3ChainPlanModern",
                "inputs": {"width": 960, "height": 544},
            },
        }
        with self.assertRaises(ContextLoopWorkflowError):
            _apply_frame_size(graph, 1350, 768)
        with self.assertRaises(ContextLoopWorkflowError):
            _apply_frame_size(graph, 1344, 0)
        self.assertEqual(graph["23"]["inputs"]["width"], 960)
