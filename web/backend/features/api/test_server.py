from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path
from typing import cast, override
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from ...platform.config import Settings
from ...platform.model_registry import ModelSpec
from ..h3 import GuideRequest
from .server import JOBS_KEY, MODEL_BUNDLES_KEY, READINESS_KEY, create_app

CONFIG_MODULE = "web.backend.platform.config.config"
READINESS_MODULE = "web.backend.features.readiness.readiness"


class ServerTests(unittest.IsolatedAsyncioTestCase):
    _client: TestClient[web.Request, web.Application] | None = None
    _settings: Settings | None = None

    @property
    def client(self) -> TestClient[web.Request, web.Application]:
        assert self._client is not None
        return self._client

    @property
    def settings(self) -> Settings:
        assert self._settings is not None
        return self._settings

    @override
    async def asyncSetUp(self) -> None:
        with patch(f"{CONFIG_MODULE}._load_environment", return_value={}):
            self._settings = Settings.from_environment(
                environ={"REAL_CONNECTION": "true"}
            )
        model = ModelSpec("model", "owner/repo", "model.bin", "model.bin", 4, "0" * 64)
        with patch(
            f"{READINESS_MODULE}.load_model_specs",
            return_value=(model,),
        ):
            app = create_app(self.settings)
            self._client = TestClient(TestServer(app))
            await self.client.start_server()

    @override
    async def asyncTearDown(self) -> None:
        await self.client.close()

    async def test_cannot_delete_input_of_active_gpu_job(self) -> None:
        manager = self.client.app[JOBS_KEY]
        with patch.object(manager, "upload_in_use", return_value=True):
            response = await self.client.delete("/api/uploads/active")
        self.assertEqual(response.status, 409)

    async def test_runtime_config_only_exposes_mode(self) -> None:
        response = await self.client.get("/api/config")
        payload = cast(object, await response.json())
        self.assertEqual(response.status, 200)
        self.assertEqual(payload, {"realConnection": True})

    async def test_readiness_reports_server_snapshot(self) -> None:
        manager = self.client.app[READINESS_KEY]
        snapshot: dict[str, object] = {
            "phase": "downloading",
            "models": [],
            "comfyUi": "ready",
            "currentMessage": "Measured server progress",
        }
        with patch.object(manager, "snapshot", return_value=snapshot):
            response = await self.client.get("/api/readiness")
            self.assertEqual(cast(object, await response.json()), snapshot)

    async def test_context_loop_readiness_uses_selected_pinned_workflow(self) -> None:
        manager = self.client.app[JOBS_KEY]
        snapshot: dict[str, object] = {
            "ready": False,
            "message": "Missing pinned assets",
            "missingNodes": ["ImageToMask"],
            "missingModels": [],
        }
        readiness = AsyncMock(return_value=snapshot)
        with patch.object(manager, "context_loop_readiness", readiness):
            response = await self.client.get(
                "/api/context-loop/readiness?workflow=masked_video_inpaint"
            )
        self.assertEqual(response.status, 200)
        self.assertEqual(cast(object, await response.json()), snapshot)
        readiness.assert_awaited_once_with("masked_video_inpaint")

    async def test_open_h3_readiness_passes_route_to_manager(self) -> None:
        manager = self.client.app[JOBS_KEY]
        snapshot: dict[str, object] = {
            "ready": False,
            "message": "License review required",
            "missingNodes": [],
            "missingModels": [],
            "schemaIssues": [],
            "licenseIssues": ["Pending review"],
        }
        readiness = AsyncMock(return_value=snapshot)
        with patch.object(manager, "open_h3_readiness", readiness):
            response = await self.client.get(
                "/api/open-h3/readiness?route=open_h3_ic_2k"
            )
        self.assertEqual(response.status, 200)
        self.assertEqual(cast(object, await response.json()), snapshot)
        readiness.assert_awaited_once_with("open_h3_ic_2k")

    async def test_open_h3_workflow_download_returns_static_json(self) -> None:
        response = await self.client.get("/api/open-h3/workflows/open_h3_ic_2k")
        payload = cast(object, await response.json())
        self.assertEqual(response.status, 200)
        self.assertIsInstance(payload, dict)
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertIn("nodes", cast(dict[str, object], payload))

    async def test_open_h3_job_passes_route_video_prompt_and_license_ack(self) -> None:
        manager = self.client.app[JOBS_KEY]
        start = AsyncMock(return_value={"id": "abc", "status": "queued"})
        body: dict[str, object] = {
            "mode": "open_h3",
            "route": "open_h3_ic_2k",
            "sourceVideoId": "source",
            "prompt": "Manual prompt",
            "licenseAcknowledged": True,
        }
        with patch.object(manager, "start_open_h3", start):
            response = await self.client.post("/api/jobs", json=body)
        self.assertEqual(response.status, 202)
        start.assert_awaited_once_with(
            "open_h3_ic_2k",
            "source",
            "Manual prompt",
            True,
        )

    async def test_context_loop_job_passes_typed_inputs_to_manager(self) -> None:
        manager = self.client.app[JOBS_KEY]
        start = AsyncMock(return_value={"id": "abc", "status": "queued"})
        body: dict[str, object] = {
            "mode": "context_loop",
            "workflow": "ref2v_masked_video_inpaint",
            "sourceVideoId": "source",
            "maskVideoId": "mask",
            "referenceImageId": "reference",
            "prompt": "Remove the object",
        }
        with patch.object(manager, "start_context_loop", start):
            response = await self.client.post("/api/jobs", json=body)
        self.assertEqual(response.status, 202)
        start.assert_awaited_once_with(
            "ref2v_masked_video_inpaint",
            "source",
            "mask",
            "Remove the object",
            "reference",
        )

    async def test_context_loop_job_rejects_unknown_workflow(self) -> None:
        response = await self.client.post(
            "/api/jobs",
            json={
                "mode": "context_loop",
                "workflow": "unknown",
                "sourceVideoId": "source",
                "maskVideoId": "mask",
                "prompt": "Remove the object",
            },
        )
        self.assertEqual(response.status, 400)

    async def test_model_bundle_status_does_not_start_downloads(self) -> None:
        response = await self.client.get("/api/model-bundles")
        payload = cast(object, await response.json())
        self.assertEqual(response.status, 200)
        self.assertIsInstance(payload, dict)
        bundle_data = cast(dict[str, object], payload)
        self.assertEqual(bundle_data["activeDownloadBundleId"], None)
        bundles = cast(list[object], bundle_data["bundles"])
        self.assertEqual(len(bundles), 13)

    async def test_model_download_requires_explicit_endpoint_action(self) -> None:
        manager = self.client.app[MODEL_BUNDLES_KEY]
        start = AsyncMock(return_value={"id": "h3_base", "phase": "downloading"})
        with patch.object(manager, "start_download", start):
            response = await self.client.post("/api/model-bundles/h3_base/download")
        self.assertEqual(response.status, 202)
        start.assert_awaited_once_with("h3_base")

    async def test_start_uses_one_backend_readiness_operation(self) -> None:
        manager = self.client.app[READINESS_KEY]
        start = AsyncMock(return_value={"phase": "starting"})
        with patch.object(manager, "start", start):
            response = await self.client.post("/api/readiness/start")
        self.assertEqual(response.status, 200)
        start.assert_awaited_once()

    async def test_pika_is_rejected_until_models_are_ready(self) -> None:
        response = await self.client.post(
            "/api/jobs",
            json={
                "mode": "pika",
                "prompt": "A scene",
                "referenceImageIds": ["one"],
                "durationSeconds": 5.0,
                "seed": 1,
            },
        )
        self.assertEqual(response.status, 409)

    async def test_pika_passes_references_duration_and_seed_to_manager(self) -> None:
        manager = self.client.app[JOBS_KEY]
        start = AsyncMock(return_value={"id": "abc", "status": "queued"})
        with patch.object(manager, "start_pika_generation", start):
            response = await self.client.post(
                "/api/jobs",
                json={
                    "mode": "pika",
                    "prompt": "<Picture 1>",
                    "referenceImageIds": ["one", "two"],
                    "referenceVideoId": "motion",
                    "referenceAudioIds": ["voice"],
                    "resolution": "draft",
                    "durationSeconds": 5,
                    "seed": 42,
                    "refImageSize": "max",
                    "draftToFull": True,
                    "draftVideoId": "draft",
                    "modelVariant": "pruned",
                    "realismStrength": 0.8,
                    "engine": "tela",
                },
            )
        self.assertEqual(response.status, 202)
        start.assert_awaited_once_with(
            "<Picture 1>",
            ["one", "two"],
            "motion",
            5.0,
            42,
            "max",
            ["voice"],
            "draft",
            [],
            True,
            "draft",
            "pruned",
            0.8,
            "tela",
        )

    async def test_pika_requires_a_draft_video_only_when_refinement_is_enabled(
        self,
    ) -> None:
        body: dict[str, object] = {
            "mode": "pika",
            "prompt": "scene",
            "referenceImageIds": ["one"],
            "durationSeconds": 5,
            "seed": 1,
            "draftToFull": True,
        }
        missing = await self.client.post("/api/jobs", json=body)
        self.assertEqual(missing.status, 400)
        mismatched = await self.client.post(
            "/api/jobs", json={**body, "draftToFull": False, "draftVideoId": "draft"}
        )
        self.assertEqual(mismatched.status, 400)

    async def test_guides_reach_the_manager_and_are_validated(self) -> None:
        manager = self.client.app[JOBS_KEY]
        start = AsyncMock(return_value={"id": "abc", "status": "queued"})
        body: dict[str, object] = {
            "mode": "pika",
            "prompt": "scene",
            "referenceImageIds": ["one"],
            "durationSeconds": 5.0,
            "seed": 1,
            "guides": [{"imageId": "a", "frame": 0}, {"imageId": "b", "frame": 60}],
        }
        with patch.object(manager, "start_pika_generation", start):
            response = await self.client.post("/api/jobs", json=body)
            self.assertEqual(response.status, 202)
            await_args = start.await_args
            assert await_args is not None
            self.assertEqual(
                await_args.args[8],
                [GuideRequest("a", 0), GuideRequest("b", 60)],
            )
            for bad in (
                "x",
                [{"imageId": 1, "frame": 0}],
                [{"imageId": "a", "frame": "0"}],
                [{"imageId": "a", "frame": True}],
                [{"imageId": "a"}],
                ["a"],
            ):
                with self.subTest(guides=bad):
                    rejected = await self.client.post(
                        "/api/jobs", json={**body, "guides": bad}
                    )
                    self.assertEqual(rejected.status, 400)
        self.assertEqual(start.await_count, 1)

    async def test_relayvsr_passes_video_and_scale_to_manager(self) -> None:
        manager = self.client.app[JOBS_KEY]
        start = AsyncMock(return_value={"id": "abc", "status": "queued"})
        with patch.object(manager, "start_relayvsr", start):
            response = await self.client.post(
                "/api/jobs", json={"mode": "relayvsr", "videoId": "source", "scale": 4}
            )
            self.assertEqual(response.status, 202)
            start.assert_awaited_once_with("source", 4)
            for body in (
                {"mode": "relayvsr", "videoId": "source", "scale": True},
                {"mode": "relayvsr", "videoId": "source", "scale": "2"},
                {"mode": "relayvsr", "scale": 2},
            ):
                with self.subTest(body=body):
                    rejected = await self.client.post("/api/jobs", json=body)
                    self.assertEqual(rejected.status, 400)
        self.assertEqual(start.await_count, 1)

    async def test_removed_modes_are_rejected(self) -> None:
        for mode in ("inpaint", "generation"):
            with self.subTest(mode=mode):
                response = await self.client.post("/api/jobs", json={"mode": mode})
                self.assertEqual(response.status, 400)
                payload = cast(object, await response.json())
                self.assertEqual(payload, {"error": "Unknown job mode."})

    async def test_cancel_endpoint_calls_manager(self) -> None:
        manager = self.client.app[JOBS_KEY]
        cancel = AsyncMock(return_value={"id": "abc", "status": "cancelled"})
        with patch.object(manager, "cancel", cancel):
            response = await self.client.post("/api/jobs/abc/cancel")
        self.assertEqual(response.status, 200)
        cancel.assert_awaited_once_with("abc")

    async def test_rejects_invalid_pika_payload(self) -> None:
        manager = self.client.app[JOBS_KEY]
        start = AsyncMock(return_value={"id": "abc", "status": "queued"})
        valid_payload: dict[str, object] = {
            "mode": "pika",
            "prompt": "scene",
            "referenceImageIds": ["one"],
            "durationSeconds": 5.0,
            "seed": 1,
        }
        for update in (
            {"durationSeconds": float("nan")},
            {"durationSeconds": True},
            {"seed": True},
            {"resolution": "4k"},
            {"resolution": 1080},
            {"modelVariant": "tiny"},
            {"modelVariant": 1},
            {"realismStrength": 0.5},
            {"realismStrength": True},
            {"realismStrength": "1.0"},
            {"engine": "blender"},
            {"engine": 1},
        ):
            with self.subTest(update=update):
                with patch.object(manager, "start_pika_generation", start):
                    response = await self.client.post(
                        "/api/jobs", json={**valid_payload, **update}
                    )
                self.assertEqual(response.status, 400)
        start.assert_not_awaited()

    async def test_rejects_unknown_mode_and_invalid_reference_ids(self) -> None:
        for body in (
            {"mode": "unknown"},
            {"mode": "pika", "prompt": "scene", "referenceImageIds": [42]},
            {"mode": "upscale", "videoId": "one", "scale": 2},
            {"mode": "flashvsr", "videoId": "one", "variant": "turbo", "scale": 2},
            {"mode": "upscale_model", "videoId": "one", "model": "realesrgan_x2plus"},
        ):
            response = await self.client.post("/api/jobs", json=body)
            self.assertEqual(response.status, 400)

    async def test_cross_origin_mutation_is_rejected(self) -> None:
        response = await self.client.post(
            "/api/readiness/start", headers={"Origin": "https://untrusted.example"}
        )
        self.assertEqual(response.status, 403)

    async def test_mock_mode_does_not_start_remote_operations(self) -> None:
        with patch(f"{READINESS_MODULE}.load_model_specs", return_value=()):
            app = create_app(replace(self.settings, real_connection=False))
            client = TestClient(TestServer(app))
            await client.start_server()
        try:
            start = AsyncMock()
            with patch.object(client.app[READINESS_KEY], "start", start):
                response = await client.post("/api/readiness/start")
            self.assertEqual(response.status, 400)
            start.assert_not_awaited()
        finally:
            await client.close()

    async def test_rejects_unsupported_upload_without_writing_file(self) -> None:
        with patch.object(Path, "open", Mock()) as write:
            response = await self.client.put(
                "/api/uploads/00000000-0000-0000-0000-000000000001",
                data=b"payload",
                headers={"X-Filename": "payload.exe"},
            )
            write.assert_not_called()
        self.assertEqual(response.status, 400)

    def test_public_bind_is_not_allowed(self) -> None:
        with self.assertRaisesRegex(ValueError, "loopback"):
            _ = create_app(replace(self.settings, host="0.0.0.0"))


if __name__ == "__main__":
    _ = unittest.main()
