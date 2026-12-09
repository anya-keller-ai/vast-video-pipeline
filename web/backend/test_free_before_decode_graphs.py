from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import cast

WORKFLOWS = Path(__file__).resolve().parents[2] / "workflows"
FREE_TYPE = "WorkbenchH3FreeBeforeDecode"
DECODER_TYPES = {"VAEDecode", "VAEDecodeTiled", "OpenH3RegenFastVAEDecode"}
UI_GRAPHS = [
    "facerefine/H3_Face_Refine_Auto_Select.json",
    "nvidia-h3/regenerate-2k.json",
    "open-h3/upscale-2k-to-4k.json",
    "open-h3/regenerate-2k-ic.json",
    "open-h3/regenerate-4k-direct-ic.json",
]
API_GRAPHS = [
    "viggle-remake/remake_swap_api.json",
    "viggle-remake/remake_edit_api.json",
]


class FreeBeforeDecodeGraphTests(unittest.TestCase):
    def test_ui_decoders_receive_latent_from_free_node(self) -> None:
        for name in UI_GRAPHS:
            with self.subTest(graph=name):
                graph = cast(
                    dict[str, object],
                    json.loads((WORKFLOWS / name).read_text(encoding="utf-8")),
                )
                nodes = cast(list[dict[str, object]], graph["nodes"])
                links = cast(list[list[object]], graph["links"])
                by_id = {cast(int, node["id"]): node for node in nodes}
                decoders = [node for node in nodes if node.get("type") in DECODER_TYPES]
                self.assertTrue(decoders)
                for decoder in decoders:
                    samples = _input(decoder, "samples")
                    link = next(item for item in links if item[0] == samples["link"])
                    source = by_id[cast(int, link[1])]
                    self.assertEqual(source.get("type"), FREE_TYPE)

    def test_api_decoders_receive_latent_from_free_node(self) -> None:
        for name in API_GRAPHS:
            with self.subTest(graph=name):
                graph = cast(
                    dict[str, dict[str, object]],
                    json.loads((WORKFLOWS / name).read_text(encoding="utf-8")),
                )
                decoders = [
                    node
                    for node in graph.values()
                    if node.get("class_type") in DECODER_TYPES
                ]
                self.assertTrue(decoders)
                for decoder in decoders:
                    inputs = cast(dict[str, list[object]], decoder["inputs"])
                    source_key = str(inputs["samples"][0])
                    self.assertEqual(graph[source_key]["class_type"], FREE_TYPE)


def _input(node: dict[str, object], name: str) -> dict[str, object]:
    inputs = cast(list[dict[str, object]], node["inputs"])
    return next(item for item in inputs if item["name"] == name)


if __name__ == "__main__":
    _ = unittest.main()
