from __future__ import annotations

import unittest

from ..h3 import GuideFrame
from .pika import build_pika_ref2va_prompt

FRAMES = 124  # 5.167 s at 24 fps
GUIDES = [GuideFrame("a.png", 0), GuideFrame("b.png", 60), GuideFrame("c.png", 123)]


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
