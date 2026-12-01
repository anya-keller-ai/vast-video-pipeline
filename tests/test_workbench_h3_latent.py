from __future__ import annotations

import unittest

from comfy_nodes.workbench_h3.latent import pack_h3_latents


class FakeTensor:
    def __init__(self, shape: tuple[int, ...]) -> None:
        self.shape = shape


class PackH3LatentsTests(unittest.TestCase):
    def test_packs_valid_video_and_audio_latents(self) -> None:
        video = FakeTensor((1, 24, 37, 44, 76))
        audio = FakeTensor((1, 32, 2, 207))

        packed = pack_h3_latents(
            {"samples": video},
            {"samples": audio},
            lambda tensors: tensors,
        )

        self.assertEqual(packed, {"samples": (video, audio)})

    def test_rejects_non_h3_video_channels(self) -> None:
        with self.assertRaisesRegex(ValueError, "video latent must have shape"):
            pack_h3_latents(
                {"samples": FakeTensor((1, 16, 37, 44, 76))},
                {"samples": FakeTensor((1, 32, 2, 207))},
                lambda tensors: tensors,
            )

    def test_rejects_non_h3_audio_shape(self) -> None:
        with self.assertRaisesRegex(ValueError, "audio latent must have shape"):
            pack_h3_latents(
                {"samples": FakeTensor((1, 24, 37, 44, 76))},
                {"samples": FakeTensor((1, 16, 207))},
                lambda tensors: tensors,
            )

    def test_rejects_different_batch_sizes(self) -> None:
        with self.assertRaisesRegex(ValueError, "batch sizes must match"):
            pack_h3_latents(
                {"samples": FakeTensor((1, 24, 37, 44, 76))},
                {"samples": FakeTensor((2, 32, 2, 207))},
                lambda tensors: tensors,
            )


if __name__ == "__main__":
    unittest.main()
