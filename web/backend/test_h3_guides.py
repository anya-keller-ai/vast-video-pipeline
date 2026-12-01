from __future__ import annotations

import unittest
from typing import cast

from .h3_guides import GuideFrame, JsonValue, validate_guides
from .pika import build_pika_ref2va_prompt
from .workflows import ComfyPrompt, build_h3_ref2v_prompt

FRAMES = 124  # 5.167 s at 24 fps
GUIDES = [GuideFrame("a.png", 0), GuideFrame("b.png", 60), GuideFrame("c.png", 123)]


def linked_node_id(value: JsonValue) -> str:
    if not isinstance(value, list) or not value or not isinstance(value[0], str):
        raise AssertionError(f"Expected a node link, got {value!r}.")
    return value[0]


class GuideValidationTests(unittest.TestCase):
    def test_accepts_more_than_four_guides_and_up_to_one_per_frame(self) -> None:
        validate_guides([GuideFrame(f"{i}.png", i) for i in range(5)], FRAMES)
        validate_guides([GuideFrame(f"{i}.png", i) for i in range(FRAMES)], FRAMES)
        validate_guides([], FRAMES)

    def test_rejects_more_guides_than_frames_and_invalid_positions(self) -> None:
        too_many = [GuideFrame(f"{i}.png", i) for i in range(FRAMES + 1)]
        for guides in (
            too_many,
            [GuideFrame("a.png", -1)],
            [GuideFrame("a.png", FRAMES)],
            [GuideFrame("a.png", 5), GuideFrame("b.png", 5)],
        ):
            with self.subTest(guides=guides), self.assertRaises(ValueError):
                validate_guides(guides, FRAMES)


class H3GuideGraphTests(unittest.TestCase):
    def build(self, turbo: bool, guides: list[GuideFrame]) -> ComfyPrompt:
        return build_h3_ref2v_prompt(
            "A scene", "job", ["r.png"], None, FRAMES / 24, turbo, 7, guides=guides
        )

    def test_graph_without_guides_is_unchanged(self) -> None:
        baseline = build_h3_ref2v_prompt(
            "A scene", "job", ["r.png"], None, 5.0, False, 7
        )
        self.assertEqual(baseline["8"]["inputs"]["conditioning"], ["7", 0])
        self.assertFalse(
            any(node["class_type"] == "MiniMaxH3AddGuide" for node in baseline.values())
        )

    def test_guides_are_chained_after_the_reference_conditioning(self) -> None:
        graph = self.build(False, GUIDES)
        previous_output = cast(JsonValue, ["7", 0])
        guide_nodes = [
            (node_id, node)
            for node_id, node in graph.items()
            if node["class_type"] == "MiniMaxH3AddGuide"
        ]
        self.assertEqual(len(guide_nodes), len(GUIDES))
        for guide, (node_id, node) in zip(GUIDES, guide_nodes, strict=True):
            inputs = node["inputs"]
            image_id = linked_node_id(inputs["image"])
            self.assertEqual(inputs["positive"], previous_output)
            self.assertEqual(inputs["latent"], ["7", 1])
            self.assertEqual(inputs["vae"], ["3", 0])
            self.assertEqual(inputs["frame_idx"], guide.frame)
            self.assertEqual(graph[image_id]["class_type"], "LoadImage")
            self.assertEqual(graph[image_id]["inputs"]["image"], guide.filename)
            previous_output = cast(JsonValue, [node_id, 0])
        self.assertEqual(graph["8"]["inputs"]["conditioning"], previous_output)
        self.assertEqual(graph["12"]["inputs"]["latent_image"], ["7", 1])

    def test_many_guides_use_unique_ids_without_overwriting_graph_nodes(self) -> None:
        guides = [GuideFrame(f"{i}.png", i) for i in range(12)]
        baseline = build_h3_ref2v_prompt(
            "A scene", "job", ["r.png"], None, FRAMES / 24, False, 7
        )
        graph = self.build(False, guides)
        new_ids = set(graph) - set(baseline)
        guide_nodes = [
            (node_id, node)
            for node_id, node in graph.items()
            if node["class_type"] == "MiniMaxH3AddGuide"
        ]
        guide_ids = {node_id for node_id, _ in guide_nodes}
        image_ids = {linked_node_id(node["inputs"]["image"]) for _, node in guide_nodes}
        self.assertEqual(len(guide_nodes), len(guides))
        self.assertEqual(len(new_ids), len(guides) * 2)
        self.assertEqual(len(image_ids), len(guides))
        self.assertTrue(image_ids.isdisjoint(guide_ids))
        self.assertEqual(image_ids | guide_ids, new_ids)
        for node_id, node in baseline.items():
            if node_id != "8":
                self.assertEqual(graph[node_id], node)
        self.assertEqual(
            graph["8"]["inputs"]["conditioning"],
            [guide_nodes[-1][0], 0],
        )

    def test_turbo_keeps_its_lora_and_guides_together(self) -> None:
        graph = self.build(True, GUIDES[:1])
        guide_node_ids = [
            node_id
            for node_id, node in graph.items()
            if node["class_type"] == "MiniMaxH3AddGuide"
        ]
        self.assertEqual(graph["8"]["inputs"]["model"], ["6", 0])
        self.assertEqual(graph["8"]["inputs"]["conditioning"], [guide_node_ids[-1], 0])

    def test_guide_frame_is_checked_against_the_requested_duration(self) -> None:
        with self.assertRaises(ValueError):
            _ = build_h3_ref2v_prompt(
                "A scene",
                "job",
                [],
                None,
                5.0,
                False,
                7,
                guides=[GuideFrame("a.png", FRAMES)],
            )


class PikaGuideGraphTests(unittest.TestCase):
    def test_pika_guides_keep_its_lora_and_sigmas(self) -> None:
        graph = build_pika_ref2va_prompt(
            "A scene", "job", ["r.png"], None, FRAMES / 24, 7, guides=GUIDES[:2]
        )
        guide_nodes = [
            node for node in graph.values() if node["class_type"] == "MiniMaxH3AddGuide"
        ]
        self.assertEqual(len(guide_nodes), 2)
        guide_node_ids = [
            node_id
            for node_id, node in graph.items()
            if node["class_type"] == "MiniMaxH3AddGuide"
        ]
        self.assertEqual(graph["8"]["inputs"]["conditioning"], [guide_node_ids[-1], 0])
        self.assertEqual(graph["8"]["inputs"]["model"], ["6", 0])
        self.assertEqual(graph["9"]["class_type"], "ManualSigmas")
        self.assertEqual(guide_nodes[0]["inputs"]["frame_idx"], 0)


if __name__ == "__main__":
    _ = unittest.main()
