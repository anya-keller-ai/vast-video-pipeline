from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path
from typing import cast

from ...platform.config import PROJECT_ROOT

WORKFLOW_ROOT = PROJECT_ROOT / "workflows" / "context-loop"
CONTEXT_LOOP_COMMIT = "43afeffcc570beb5f7382593e79e4b211c7e02f6"
MULTIREF_COMMIT = "361624fb406b63eb6694442eac6c895fc1533a70"

CONTEXT_LOOP_NODE_IDS = frozenset(
    {
        "MiniMaxH3ChainAssemble",
        "MiniMaxH3ChainCheckpointManager",
        "MiniMaxH3ChainContext",
        "MiniMaxH3ChainCurrent",
        "MiniMaxH3ChainLoopEnd",
        "MiniMaxH3ChainLoopStart",
        "MiniMaxH3ChainManifestLoad",
        "MiniMaxH3ChainPlanModern",
        "MiniMaxH3ChainPlanStudio",
        "MiniMaxH3ChainReview",
        "MiniMaxH3ChainRichScenePromptEditor",
        "MiniMaxH3ChainSegmentSave",
        "MiniMaxH3ContexLoopMaskSlice",
        "MiniMaxH3ContexLoopSourceAVTarget",
        "MiniMaxH3ContexMaskGridPreview",
        "MiniMaxH3ContexMaskedTarget",
        "MiniMaxH3GenerationProfile",
        "MiniMaxH3ProjectAssetManager",
    }
)
MULTIREF_NODE_IDS = frozenset(
    {
        "MiniMaxH3MotionContext",
        "MiniMaxH3MotionContextLoadLatent",
        "MiniMaxH3MotionContextSaveLatent",
        "MiniMaxH3MotionContextTrim",
    }
)
WORKFLOW_SHA256 = {
    "Masked Video Inpaint - MiniMax H3 0.6.json": (
        "fb2224d12002d7f11e027c52fd1de4c5523feceb268839befd5b595ba48b9eff"
    ),
    "Ref2V Masked Video Inpaint - MiniMax H3 0.6.json": (
        "61b9c3212c897497933d0381ade595fe1625bf40b91dfae1d59ae2b11cf15ff7"
    ),
}


def load_json_object(path: Path) -> dict[str, object]:
    value = cast(object, json.loads(path.read_text(encoding="utf-8")))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}.")
    return cast(dict[str, object], value)


def workflow_node_types(path: Path) -> set[str]:
    workflow = load_json_object(path)
    nodes = workflow.get("nodes")
    if not isinstance(nodes, list):
        raise ValueError(f"Workflow has no node list: {path}.")
    result: set[str] = set()
    for value in cast(list[object], nodes):
        if not isinstance(value, dict):
            raise ValueError(f"Workflow node is not an object: {path}.")
        node_type = cast(dict[str, object], value).get("type")
        if isinstance(node_type, str):
            result.add(node_type)
    return result


class ContextLoopAssetTests(unittest.TestCase):
    def test_pinned_workflows_are_unchanged_and_use_context_loop_nodes(self) -> None:
        for filename, expected_digest in WORKFLOW_SHA256.items():
            with self.subTest(workflow=filename):
                path = WORKFLOW_ROOT / filename
                payload = path.read_bytes()
                self.assertEqual(hashlib.sha256(payload).hexdigest(), expected_digest)
                node_types = workflow_node_types(path)
                self.assertGreaterEqual(node_types, CONTEXT_LOOP_NODE_IDS)
                self.assertTrue(
                    {
                        "MiniMaxH3ChainLoopStart",
                        "MiniMaxH3ChainReview",
                        "MiniMaxH3ChainCheckpointManager",
                        "MiniMaxH3ChainAssemble",
                        "MiniMaxH3ContexLoopMaskSlice",
                        "MiniMaxH3ContexLoopSourceAVTarget",
                        "MiniMaxH3ContexMaskGridPreview",
                        "MiniMaxH3ContexMaskedTarget",
                    }
                    <= node_types
                )

    def test_custom_node_lock_and_dockerfile_pin_both_gpl_packs(self) -> None:
        lock = load_json_object(PROJECT_ROOT / "config" / "custom-nodes.lock.json")
        packs = lock.get("packs")
        self.assertIsInstance(packs, list)
        pack_by_id = {
            cast(dict[str, object], pack).get("id"): cast(dict[str, object], pack)
            for pack in cast(list[object], packs)
            if isinstance(pack, dict)
        }
        context_pack = pack_by_id["context_loop"]
        multiref_pack = pack_by_id["h3_motion_context_multiref"]
        self.assertEqual(context_pack["commit"], CONTEXT_LOOP_COMMIT)
        self.assertEqual(context_pack["license"], "GPL-3.0")
        self.assertEqual(
            set(cast(list[str], context_pack["provides"])), CONTEXT_LOOP_NODE_IDS
        )
        self.assertEqual(multiref_pack["commit"], MULTIREF_COMMIT)
        self.assertEqual(multiref_pack["license"], "GPL-3.0")
        self.assertEqual(
            set(cast(list[str], multiref_pack["provides"])), MULTIREF_NODE_IDS
        )

        dockerfile = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn(f"ARG H3_CONTEXT_LOOP_COMMIT={CONTEXT_LOOP_COMMIT}", dockerfile)
        self.assertIn(f"ARG H3_MULTIREF_COMMIT={MULTIREF_COMMIT}", dockerfile)
        self.assertIn(
            "https://github.com/ethanfel/ComfyUI-MiniMaxH3-Context-Loop.git",
            dockerfile,
        )
        self.assertIn(
            "https://github.com/seitanism/ComfyUI-H3-Motion-Context-MultiRef.git",
            dockerfile,
        )
        # The image must build the ComfyUI revision pinned in components.lock.
        components = cast(
            dict[str, dict[str, dict[str, str]]],
            json.loads(
                (PROJECT_ROOT / "config" / "components.lock.json").read_text(
                    encoding="utf-8"
                )
            ),
        )
        comfyui_commit = components["components"]["comfyui"]["commit"]
        self.assertIn(f"ARG COMFYUI_COMMIT={comfyui_commit}", dockerfile)

    def test_workflow_license_and_upstream_notice_are_present(self) -> None:
        license_text = (WORKFLOW_ROOT / "LICENSE").read_text(encoding="utf-8")
        notice = (WORKFLOW_ROOT / "UPSTREAM.md").read_text(encoding="utf-8")
        self.assertIn("GNU GENERAL PUBLIC LICENSE", license_text)
        self.assertIn("GPL-3.0", notice)
        self.assertIn(CONTEXT_LOOP_COMMIT, notice)
        self.assertIn(MULTIREF_COMMIT, notice)


if __name__ == "__main__":
    _ = unittest.main()
