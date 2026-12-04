from __future__ import annotations

import unittest
from pathlib import Path
from typing import cast
from unittest.mock import AsyncMock, Mock, patch

from ...platform.comfy import ComfyUIClient
from ...platform.config import Settings
from ...platform.uploads import UploadStore
from ..open_h3.testing import object_info as _object_info
from ..readiness import ReadinessManager
from .jobs import JobManager, JobNotReadyError, JobRequestError

CONFIG_MODULE = "web.backend.platform.config.config"


class OpenH3JobTests(unittest.IsolatedAsyncioTestCase):
    def make_manager(
        self, comfy_url: str = "http://127.0.0.1:8188"
    ) -> tuple[JobManager, Mock]:
        with (
            patch(f"{CONFIG_MODULE}._load_environment", return_value={}),
            patch(
                f"{CONFIG_MODULE}._manifest_model_root",
                return_value=Path("/virtual/models"),
            ),
        ):
            settings = Settings.from_environment(
                environ={
                    "REAL_CONNECTION": "true",
                    "COMFYUI_BASE_URL": comfy_url,
                }
            )
        comfy = Mock(spec=ComfyUIClient)
        comfy.health = AsyncMock(return_value=True)
        comfy.object_info = AsyncMock(return_value=_object_info("open_h3_ic_2k"))
        comfy.queue = AsyncMock(return_value={"queue_running": [], "queue_pending": []})
        comfy.system_stats = AsyncMock(return_value={})
        comfy.connect_websocket = AsyncMock()
        comfy.submit_prompt = AsyncMock()
        manager = JobManager(
            settings,
            cast(ReadinessManager, Mock(ready=True)),
            cast(UploadStore, Mock(spec=UploadStore)),
            cast(ComfyUIClient, comfy),
        )
        return manager, comfy

    async def test_external_comfy_url_is_blocked_before_service_calls(self) -> None:
        manager, comfy = self.make_manager("http://comfy.example.com:8188")

        readiness = await manager.open_h3_readiness("open_h3_ic_2k")

        self.assertFalse(readiness["ready"])
        self.assertIn("loopback", str(readiness["message"]))
        comfy.health.assert_not_awaited()
        comfy.object_info.assert_not_awaited()
        comfy.queue.assert_not_awaited()

    async def test_license_ack_is_required_before_local_service_calls(self) -> None:
        manager, comfy = self.make_manager()

        with self.assertRaisesRegex(JobRequestError, "лицензии"):
            await manager.start_open_h3(
                "open_h3_ic_2k",
                "a" * 32,
                "manual prompt",
                False,
            )

        comfy.health.assert_not_awaited()
        comfy.object_info.assert_not_awaited()
        comfy.queue.assert_not_awaited()
        comfy.submit_prompt.assert_not_awaited()

    async def test_unconfirmed_weight_license_blocks_submission(self) -> None:
        manager, comfy = self.make_manager()

        with self.assertRaisesRegex(JobNotReadyError, "Лицензии или территория"):
            await manager.start_open_h3(
                "open_h3_ic_2k",
                "a" * 32,
                "manual prompt",
                True,
            )

        comfy.queue.assert_not_awaited()
        comfy.connect_websocket.assert_not_awaited()
        comfy.submit_prompt.assert_not_awaited()
