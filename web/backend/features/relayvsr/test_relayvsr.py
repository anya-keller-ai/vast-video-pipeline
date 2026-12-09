from __future__ import annotations

import unittest

from ...platform.model_registry import model_filename
from .relayvsr import (
    RELAYVSR_SAVE_NODE_ID,
    build_relayvsr_prompt,
    relayvsr_bundle_id,
)


class RelayVsrWorkflowTests(unittest.TestCase):
    def test_streaming_output_replaces_full_video_batch_nodes(self) -> None:
        graph = build_relayvsr_prompt("job-1", "source.mp4", 2, seed=7)

        classes = {node_id: node["class_type"] for node_id, node in graph.items()}
        self.assertEqual(
            classes,
            {
                "1": "LoadVideo",
                "2": "GetVideoComponents",
                "3": "UNETLoader",
                "4": "VAELoader",
                "5": "RelayVSRConditioning",
                "6": "KSampler",
                RELAYVSR_SAVE_NODE_ID: "WorkbenchRelayVSRStream",
            },
        )
        self.assertNotIn("VSRDecode", classes.values())
        self.assertNotIn("CreateVideo", classes.values())
        self.assertNotIn("SaveVideo", classes.values())
        sampler = graph["6"]["inputs"]
        self.assertEqual(sampler["positive"], ["5", 0])
        self.assertEqual(sampler["negative"], ["5", 0])
        self.assertEqual(sampler["latent_image"], ["5", 1])
        self.assertEqual(
            (sampler["steps"], sampler["cfg"], sampler["sampler_name"]),
            (1, 1.0, "euler"),
        )
        self.assertEqual(sampler["scheduler"], "simple")
        self.assertEqual(sampler["seed"], 7)
        stream = graph[RELAYVSR_SAVE_NODE_ID]["inputs"]
        self.assertEqual(stream["vae"], ["4", 0])
        self.assertEqual(stream["samples"], ["6", 0])
        self.assertEqual(stream["images"], ["2", 0])
        self.assertEqual(stream["source_video"], "source.mp4")
        self.assertEqual(stream["detail"], 1.0)
        self.assertEqual(stream["crf"], 18)
        self.assertEqual(stream["filename_prefix"], "workbench/jobs/job-1/relayvsr-x2")

    def test_scale_selects_the_matching_checkpoint_pair(self) -> None:
        for scale in (2, 4):
            with self.subTest(scale=scale):
                graph = build_relayvsr_prompt("job", "source.mp4", scale)
                self.assertEqual(
                    graph["3"]["inputs"]["unet_name"],
                    model_filename(f"relayvsr_x{scale}_int8"),
                )
                self.assertEqual(
                    graph["4"]["inputs"]["vae_name"],
                    model_filename(f"relayvsr_flash_vae_x{scale}"),
                )
                self.assertEqual(relayvsr_bundle_id(scale), f"relayvsr_x{scale}")

    def test_checkpoint_files_match_the_comfy_org_layout(self) -> None:
        self.assertEqual(
            model_filename("relayvsr_x2_int8"),
            "relayvsr_x2_lightx2v_int8_convrot.safetensors",
        )
        self.assertEqual(
            model_filename("relayvsr_flash_vae_x4"),
            "relayvsr_flash_vae_x4_fp32.safetensors",
        )

    def test_rejects_unsupported_scale_and_unsafe_job_id(self) -> None:
        with self.assertRaisesRegex(ValueError, "2 или 4"):
            _ = build_relayvsr_prompt("job", "source.mp4", 3)
        with self.assertRaisesRegex(ValueError, "2 или 4"):
            _ = relayvsr_bundle_id(1)
        with self.assertRaises(ValueError):
            _ = build_relayvsr_prompt("../escape", "source.mp4", 2)


if __name__ == "__main__":
    _ = unittest.main()
