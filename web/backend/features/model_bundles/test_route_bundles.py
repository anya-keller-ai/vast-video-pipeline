from __future__ import annotations

import unittest
from pathlib import Path
from typing import cast

from ...platform.config import PROJECT_ROOT
from ...platform.model_registry import ModelRegistry, load_model_registry
from ..context_loop import (
    WORKFLOW_FILES,
    ContextLoopWorkflow,
    load_context_loop_workflow,
)
from ..open_h3 import ROUTES, OpenH3Route, load_open_h3_workflow

MODEL_MANIFEST_PATH = PROJECT_ROOT / "config" / "models.lock.json"
MODEL_SUFFIXES = (".safetensors", ".pth")
CONTEXT_LOOP_BUNDLES: dict[ContextLoopWorkflow, str] = {
    "masked_video_inpaint": "context_loop_masked_video_inpaint",
    "ref2v_masked_video_inpaint": "context_loop_ref2v_masked_video_inpaint",
}
OPEN_H3_BUNDLES: dict[OpenH3Route, str] = {
    "nvidia_regenerate_2k": "nvidia_regenerate_2k",
    "open_h3_ic_2k": "open_h3_ic",
    "open_h3_ic_4k": "open_h3_ic",
    "latent_upscale_2k_to_4k": "open_h3_latent_upscale_2k_to_4k",
}


def _workflow_model_filenames(workflow: dict[str, object]) -> set[str]:
    raw_nodes = workflow.get("nodes")
    if not isinstance(raw_nodes, list):
        raise AssertionError("Workflow has no nodes list.")
    filenames: set[str] = set()
    for raw_node in cast(list[object], raw_nodes):
        if not isinstance(raw_node, dict):
            raise AssertionError("Workflow node is not an object.")
        node = cast(dict[str, object], raw_node)
        widget_values = node.get("widgets_values")
        if not isinstance(widget_values, list):
            continue
        for value in cast(list[object], widget_values):
            if isinstance(value, str) and value.lower().endswith(MODEL_SUFFIXES):
                filenames.add(value.replace("\\", "/").rsplit("/", maxsplit=1)[-1])
    return filenames


def _bundle_model_filenames(registry: ModelRegistry, bundle_id: str) -> set[str]:
    bundles = {bundle.id: bundle for bundle in registry.bundles}
    assets = {asset.id: asset for asset in registry.assets}
    bundle = bundles[bundle_id]
    return {Path(assets[asset_id].target).name for asset_id in bundle.asset_ids}


class RouteModelBundleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = load_model_registry(MODEL_MANIFEST_PATH)

    def test_context_loop_bundles_match_pinned_workflow_models(self) -> None:
        self.assertEqual(set(CONTEXT_LOOP_BUNDLES), set(WORKFLOW_FILES))
        for workflow, bundle_id in CONTEXT_LOOP_BUNDLES.items():
            with self.subTest(workflow=workflow):
                workflow_data = load_context_loop_workflow(workflow)
                expected = _workflow_model_filenames(workflow_data)
                actual = _bundle_model_filenames(self.registry, bundle_id)
                self.assertEqual(actual, expected)

    def test_h3_regenerate_bundles_match_each_pinned_route(self) -> None:
        self.assertEqual(set(OPEN_H3_BUNDLES), set(ROUTES))
        for route, bundle_id in OPEN_H3_BUNDLES.items():
            with self.subTest(route=route):
                expected = _workflow_model_filenames(load_open_h3_workflow(route))
                actual = _bundle_model_filenames(self.registry, bundle_id)
                self.assertEqual(actual, expected)

    def test_open_h3_ic_resolutions_share_the_same_bundle(self) -> None:
        self.assertEqual(
            OPEN_H3_BUNDLES["open_h3_ic_2k"],
            OPEN_H3_BUNDLES["open_h3_ic_4k"],
        )


if __name__ == "__main__":
    _ = unittest.main()
