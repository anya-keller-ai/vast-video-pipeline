from __future__ import annotations

import unittest

from .free_before_decode import free_models_before_decode


class FakeModelManagement:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def unload_all_models(self) -> None:
        self.calls.append("unload_all_models")

    def soft_empty_cache(self) -> None:
        self.calls.append("soft_empty_cache")


class FreeBeforeDecodeTests(unittest.TestCase):
    def test_unloads_models_and_keeps_latent_unchanged(self) -> None:
        management = FakeModelManagement()
        latent: dict[str, object] = {"samples": [1, 2, 3]}

        result = free_models_before_decode(latent, management)

        self.assertEqual(result, {"samples": [1, 2, 3]})
        self.assertEqual(management.calls, ["unload_all_models", "soft_empty_cache"])


if __name__ == "__main__":
    _ = unittest.main()
