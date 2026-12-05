from __future__ import annotations

import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast
from unittest.mock import AsyncMock, Mock, patch

import aiohttp

from ...platform.comfy import ComfyPrompt, ComfyUIClient, ComfyVideoResult
from ...platform.config import Settings
from ...platform.media import VideoMetadata
from ...platform.uploads import UploadedFile, UploadStore
from ..readiness import ReadinessManager
from .jobs import (
    JobManager,
    JobNotReadyError,
    JobRequestError,
    WorkbenchJob,
    extract_context_loop_video_result,
    extract_execution_error,
    extract_video_result,
)

JOBS_MODULE = "web.backend.features.jobs.jobs"
CONFIG_MODULE = "web.backend.platform.config.config"


class JobResultTests(unittest.TestCase):
    def test_context_loop_result_is_confined_to_comfy_output_root(self) -> None:
        with TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            output_root = base / "output"
            output_root.mkdir()
            output_file = output_root / "context-loop" / "final.mp4"
            output_file.parent.mkdir()
            output_file.write_bytes(b"video")
            outside_file = base / "outside.mp4"
            outside_file.write_bytes(b"outside")

            history = {
                "prompt": {
                    "outputs": {
                        "20": {"video_path": str(output_file)},
                    }
                }
            }
            result = extract_context_loop_video_result(
                history, "prompt", "20", output_root
            )
            self.assertEqual(
                result, ComfyVideoResult("final.mp4", "context-loop", "output")
            )

            escaped = {
                "prompt": {
                    "outputs": {
                        "20": {"video_path": str(outside_file)},
                    }
                }
            }
            self.assertIsNone(
                extract_context_loop_video_result(escaped, "prompt", "20", output_root)
            )

    def test_context_loop_result_reads_the_assemble_ui_item(self) -> None:
        with TemporaryDirectory() as temp_dir:
            output_root = Path(temp_dir) / "output"
            subfolder = "h3_chains/run/exports/videos/original/generation"
            output_file = output_root / subfolder / "final.mp4"
            output_file.parent.mkdir(parents=True)
            _ = output_file.write_bytes(b"video")
            # Shape of MiniMaxH3ChainAssemble history: status text and a UI item.
            assemble_output = {
                "text": [f"assembled 3 generated clips -> {output_file}"],
                "images": [
                    {"filename": "final.mp4", "subfolder": subfolder, "type": "output"}
                ],
                "animated": [True],
            }
            history = {"prompt": {"outputs": {"20": assemble_output}}}

            result = extract_context_loop_video_result(
                history, "prompt", "20", output_root
            )

            self.assertEqual(result, ComfyVideoResult("final.mp4", subfolder, "output"))

    def test_context_loop_ui_item_cannot_escape_the_output_root(self) -> None:
        with TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            output_root = base / "output"
            output_root.mkdir()
            _ = (base / "outside.mp4").write_bytes(b"outside")
            history = {
                "prompt": {
                    "outputs": {
                        "20": {
                            "images": [
                                {
                                    "filename": "outside.mp4",
                                    "subfolder": "..",
                                    "type": "output",
                                }
                            ]
                        }
                    }
                }
            }

            self.assertIsNone(
                extract_context_loop_video_result(history, "prompt", "20", output_root)
            )

    def test_reads_history_error_for_expected_prompt(self) -> None:
        history = {
            "prompt": {
                "status": {
                    "status_str": "error",
                    "messages": [
                        [
                            "execution_error",
                            {"exception_message": "GPU memory exhausted"},
                        ],
                    ],
                }
            }
        }
        self.assertEqual(
            extract_execution_error(history, "prompt"), "GPU memory exhausted"
        )
        self.assertIsNone(extract_execution_error(history, "another-prompt"))

    def test_extracts_saved_video_from_expected_output_node(self) -> None:
        history = {
            "prompt-1": {
                "outputs": {
                    "41": {
                        "videos": [
                            {
                                "filename": "reference.mp4",
                                "subfolder": "",
                                "type": "input",
                            }
                        ]
                    },
                    "16": {
                        "videos": [
                            {
                                "filename": "generation_00001_.mp4",
                                "subfolder": "workbench/jobs/abc",
                                "type": "output",
                            }
                        ]
                    },
                }
            }
        }

        result = extract_video_result(history, "prompt-1", "16")

        self.assertEqual(
            result,
            ComfyVideoResult("generation_00001_.mp4", "workbench/jobs/abc", "output"),
        )

    def test_does_not_treat_reference_video_as_job_output(self) -> None:
        history = {
            "prompt-2": {
                "outputs": {
                    "41": {"videos": [{"filename": "reference.mp4", "type": "input"}]}
                }
            }
        }

        self.assertIsNone(extract_video_result(history, "prompt-2", "16"))

    def test_waits_until_expected_save_node_has_output(self) -> None:
        history: object = {"prompt-3": {"outputs": {"16": {"images": []}}}}

        self.assertIsNone(extract_video_result(history, "prompt-3", "16"))


class JobConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_external_comfy_queue_blocks_a_second_gpu_submission(self) -> None:
        with (
            patch(f"{CONFIG_MODULE}._load_environment", return_value={}),
            patch(
                f"{CONFIG_MODULE}._manifest_model_root",
                return_value=Path("/virtual/models"),
            ),
        ):
            settings = Settings.from_environment(environ={"REAL_CONNECTION": "true"})
        comfy = Mock(spec=ComfyUIClient)
        comfy.health = AsyncMock(return_value=True)
        comfy.queue = AsyncMock(
            return_value={"queue_running": [[0, "external-job"]], "queue_pending": []}
        )
        comfy.system_stats = AsyncMock(return_value={})
        submit_prompt: AsyncMock = AsyncMock()
        comfy.submit_prompt = submit_prompt
        manager = JobManager(
            settings,
            cast(ReadinessManager, Mock(ready=True)),
            cast(UploadStore, Mock(spec=UploadStore)),
            cast(ComfyUIClient, comfy),
        )

        with self.assertRaisesRegex(JobNotReadyError, "GPU занят"):
            _ = await manager.start_pika_generation("scene", [], None, 5.0, 1)
        submit_prompt.assert_not_awaited()

    async def test_unknown_gpu_memory_blocks_workflow_submission(self) -> None:
        with (
            patch(f"{CONFIG_MODULE}._load_environment", return_value={}),
            patch(
                f"{CONFIG_MODULE}._manifest_model_root",
                return_value=Path("/virtual/models"),
            ),
        ):
            settings = Settings.from_environment(environ={"REAL_CONNECTION": "true"})
        comfy = Mock(spec=ComfyUIClient)
        comfy.health = AsyncMock(return_value=True)
        comfy.queue = AsyncMock(return_value={"queue_running": [], "queue_pending": []})
        comfy.system_stats = AsyncMock(return_value={"devices": []})
        submit_prompt: AsyncMock = AsyncMock()
        comfy.submit_prompt = submit_prompt
        manager = JobManager(
            settings,
            cast(ReadinessManager, Mock(ready=True)),
            cast(UploadStore, Mock(spec=UploadStore)),
            cast(ComfyUIClient, comfy),
        )

        with self.assertRaisesRegex(JobNotReadyError, "не сообщил свободную VRAM"):
            _ = await manager.start_pika_generation("scene", [], None, 5.0, 1)
        submit_prompt.assert_not_awaited()

    async def run_closed_socket(
        self, history: dict[str, object]
    ) -> tuple[dict[str, object], Mock]:
        with (
            patch(f"{CONFIG_MODULE}._load_environment", return_value={}),
            patch(
                f"{CONFIG_MODULE}._manifest_model_root",
                return_value=Path("/virtual/models"),
            ),
        ):
            settings = Settings.from_environment(environ={"REAL_CONNECTION": "true"})
        uploads = Mock(spec=UploadStore)
        uploads.get = Mock(
            return_value=UploadedFile(
                "image", "image.png", Path("/virtual/image.png"), "image"
            )
        )
        discard = Mock()
        uploads.discard_many = discard
        socket = Mock(spec=aiohttp.ClientWebSocketResponse)
        socket.receive = AsyncMock(
            return_value=aiohttp.WSMessage(aiohttp.WSMsgType.CLOSED, None, None)
        )
        socket.close = AsyncMock(return_value=True)
        comfy = Mock(spec=ComfyUIClient)
        comfy.connect_websocket = AsyncMock(return_value=socket)
        comfy.submit_prompt = AsyncMock(return_value="prompt")
        comfy.history = AsyncMock(return_value=history)
        comfy.queue = AsyncMock(return_value={"queue_running": [], "queue_pending": []})
        comfy.system_stats = AsyncMock(
            return_value={"devices": [{"type": "cuda", "vram_free": 8 * 1024**3}]}
        )
        comfy.health = AsyncMock(return_value=True)
        workflow: ComfyPrompt = {"16": {"class_type": "SaveVideo", "inputs": {}}}
        manager = JobManager(
            settings,
            cast(ReadinessManager, Mock(ready=True)),
            cast(UploadStore, uploads),
            cast(ComfyUIClient, comfy),
        )
        with patch(
            f"{JOBS_MODULE}.build_pika_ref2va_prompt",
            return_value=workflow,
        ):
            job = await manager.start_pika_generation("scene", ["image"], None, 5.0, 1)
        job_id = cast(str, job["id"])
        for _ in range(16):
            await asyncio.sleep(0)
            if manager.get(job_id)["status"] == "error":
                break
        await manager.close()
        return manager.get(job_id), discard

    async def test_closed_socket_reports_error_without_deleting_running_inputs(
        self,
    ) -> None:
        job, discard = await self.run_closed_socket({})
        self.assertEqual(job["status"], "error")
        self.assertIn("потеряно", str(job["error"]))
        discard.assert_not_called()

    async def test_history_execution_error_cleans_only_finished_job_inputs(
        self,
    ) -> None:
        history: dict[str, object] = {
            "prompt": {
                "status": {
                    "status_str": "error",
                    "messages": [
                        ["execution_error", {"exception_message": "GPU out of memory"}],
                    ],
                }
            }
        }
        job, discard = await self.run_closed_socket(history)
        self.assertEqual(job["error"], "GPU out of memory")
        discard.assert_called_once_with({"image"})


if __name__ == "__main__":
    _ = unittest.main()


class JobCancelTests(unittest.IsolatedAsyncioTestCase):
    def make_manager(self, queue: dict[str, object]) -> tuple[JobManager, Mock]:
        with (
            patch(f"{CONFIG_MODULE}._load_environment", return_value={}),
            patch(
                f"{CONFIG_MODULE}._manifest_model_root",
                return_value=Path("/virtual/models"),
            ),
        ):
            settings = Settings.from_environment(environ={"REAL_CONNECTION": "true"})
        comfy = Mock(spec=ComfyUIClient)
        comfy.queue = AsyncMock(return_value=queue)
        comfy.delete_queued = AsyncMock()
        comfy.interrupt = AsyncMock()
        manager = JobManager(
            settings,
            cast(ReadinessManager, Mock(ready=True)),
            cast(UploadStore, Mock(spec=UploadStore)),
            cast(ComfyUIClient, comfy),
        )
        return manager, comfy

    def add_job(self, manager: JobManager, prompt_id: str) -> str:
        job_id = "a" * 32
        manager._jobs[job_id] = WorkbenchJob(  # pyright: ignore[reportPrivateUsage]
            id=job_id,
            mode="upscale",
            prompt={},
            output_filename="x.mp4",
            current_message="",
            input_ids=set(),
            derived_paths=[],
            model_bundle_id="seedvr2_upscale",
            prompt_id=prompt_id,
        )
        return job_id

    async def test_running_own_job_is_interrupted_and_marked_cancelled(self) -> None:
        manager, comfy = self.make_manager(
            {"queue_running": [[1, "mine", {}]], "queue_pending": []}
        )
        job_id = self.add_job(manager, "mine")
        comfy.interrupt.side_effect = lambda: comfy.queue.configure_mock(
            return_value={"queue_running": [], "queue_pending": []}
        )
        with patch(f"{JOBS_MODULE}.asyncio.sleep", AsyncMock()):
            result = await manager.cancel(job_id)
        comfy.interrupt.assert_awaited_once()
        comfy.delete_queued.assert_not_awaited()
        self.assertEqual(result["status"], "cancelled")
        self.assertIsInstance(result["elapsedSeconds"], float)

    async def test_pending_job_is_deleted_without_interrupt(self) -> None:
        manager, comfy = self.make_manager(
            {"queue_running": [[1, "other", {}]], "queue_pending": [[2, "mine", {}]]}
        )
        job_id = self.add_job(manager, "mine")
        comfy.delete_queued.side_effect = lambda _id: comfy.queue.configure_mock(
            return_value={"queue_running": [[1, "other", {}]], "queue_pending": []}
        )
        with patch(f"{JOBS_MODULE}.asyncio.sleep", AsyncMock()):
            result = await manager.cancel(job_id)
        comfy.delete_queued.assert_awaited_once_with("mine")
        comfy.interrupt.assert_not_awaited()
        self.assertEqual(result["status"], "cancelled")

    async def test_never_interrupts_when_several_jobs_run(self) -> None:
        manager, comfy = self.make_manager(
            {
                "queue_running": [[1, "mine", {}], [2, "foreign", {}]],
                "queue_pending": [],
            }
        )
        job_id = self.add_job(manager, "mine")
        with self.assertRaises(JobRequestError):
            _ = await manager.cancel(job_id)
        comfy.interrupt.assert_not_awaited()
        self.assertEqual(manager.get(job_id)["status"], "queued")

    async def test_unconfirmed_cancel_reports_error_not_cancelled(self) -> None:
        manager, comfy = self.make_manager(
            {"queue_running": [[1, "mine", {}]], "queue_pending": []}
        )
        job_id = self.add_job(manager, "mine")
        with (
            patch(f"{JOBS_MODULE}.asyncio.sleep", AsyncMock()),
            self.assertRaises(JobRequestError),
        ):
            _ = await manager.cancel(job_id)
        comfy.interrupt.assert_awaited_once()
        self.assertEqual(manager.get(job_id)["status"], "queued")

    async def test_job_finished_in_comfyui_but_without_result_can_be_cancelled(
        self,
    ) -> None:
        manager, comfy = self.make_manager({"queue_running": [], "queue_pending": []})
        job_id = self.add_job(manager, "mine")
        manager._jobs[job_id].status = "running"  # pyright: ignore[reportPrivateUsage]
        with patch(f"{JOBS_MODULE}.asyncio.sleep", AsyncMock()):
            result = await manager.cancel(job_id)
        comfy.interrupt.assert_not_awaited()
        comfy.delete_queued.assert_not_awaited()
        self.assertEqual(result["status"], "cancelled")

    async def test_cancel_is_idempotent_for_finished_job(self) -> None:
        manager, comfy = self.make_manager({"queue_running": [], "queue_pending": []})
        job_id = self.add_job(manager, "mine")
        manager._jobs[job_id].status = "complete"  # pyright: ignore[reportPrivateUsage]
        result = await manager.cancel(job_id)
        self.assertEqual(result["status"], "complete")
        comfy.interrupt.assert_not_awaited()


class NodePreflightTests(unittest.IsolatedAsyncioTestCase):
    async def make_manager(
        self, required: tuple[str, ...], available: frozenset[str]
    ) -> JobManager:
        with (
            patch(f"{CONFIG_MODULE}._load_environment", return_value={}),
            patch(
                f"{CONFIG_MODULE}._manifest_model_root",
                return_value=Path("/virtual/models"),
            ),
        ):
            settings = Settings.from_environment(environ={"REAL_CONNECTION": "true"})
        comfy = Mock(spec=ComfyUIClient)
        comfy.node_classes = AsyncMock(return_value=available)
        bundles = Mock()
        bundles.required_nodes = Mock(return_value=required)
        return JobManager(
            settings,
            cast(ReadinessManager, Mock(ready=True)),
            cast(UploadStore, Mock(spec=UploadStore)),
            cast(ComfyUIClient, comfy),
            bundles,
        )

    async def test_missing_custom_nodes_block_the_job_with_their_names(self) -> None:
        manager = await self.make_manager(
            ("NodeA", "NodeB"),
            frozenset({"NodeB"}),
        )
        with self.assertRaisesRegex(JobNotReadyError, "NodeA"):
            await manager._require_nodes("h3_base")  # pyright: ignore[reportPrivateUsage]

    async def test_installed_nodes_pass_and_empty_requirements_skip_the_check(
        self,
    ) -> None:
        manager = await self.make_manager(("A",), frozenset({"A", "B"}))
        await manager._require_nodes("pika_h3_flex_ref2va")  # pyright: ignore[reportPrivateUsage]
        empty = await self.make_manager((), frozenset())
        await empty._require_nodes("h3_base")  # pyright: ignore[reportPrivateUsage]


class ContextLoopJobTests(unittest.IsolatedAsyncioTestCase):
    async def make_manager(self) -> tuple[JobManager, ComfyUIClient]:
        with (
            patch(f"{CONFIG_MODULE}._load_environment", return_value={}),
            patch(
                f"{CONFIG_MODULE}._manifest_model_root",
                return_value=Path("/virtual/models"),
            ),
        ):
            settings = Settings.from_environment(environ={"REAL_CONNECTION": "true"})
        comfy = Mock(spec=ComfyUIClient)
        manager = JobManager(
            settings,
            cast(ReadinessManager, Mock(ready=True)),
            cast(UploadStore, Mock(spec=UploadStore)),
            cast(ComfyUIClient, comfy),
        )
        return manager, cast(ComfyUIClient, comfy)

    async def test_readiness_blocks_when_gpu_queue_is_not_empty(self) -> None:
        manager, comfy = await self.make_manager()
        comfy.queue = AsyncMock(
            return_value={"queue_running": [[1, "other", {}]], "queue_pending": []}
        )
        with patch.object(
            manager,
            "_context_loop_preflight",
            AsyncMock(return_value=({}, (), (), None)),
        ):
            readiness = await manager.context_loop_readiness("masked_video_inpaint")
        self.assertFalse(readiness["ready"])
        self.assertIn("GPU занят", cast(str, readiness["message"]))

    async def test_start_rejects_mismatched_mask_frame_count_before_submit(
        self,
    ) -> None:
        manager, _ = await self.make_manager()
        source = UploadedFile("source", "source.mp4", Path("/source.mp4"), "video")
        mask = UploadedFile("mask", "mask.mp4", Path("/mask.mp4"), "video")
        source_metadata = VideoMetadata(13.0, 1920, 1080, 24.0, True)
        mask_metadata = VideoMetadata(13.0, 1920, 1080, 24.0, True)
        submit = AsyncMock(return_value={"id": "job", "status": "queued"})
        with (
            patch.object(
                manager,
                "_context_loop_preflight",
                AsyncMock(return_value=({}, (), (), None)),
            ),
            patch.object(manager, "_require_gpu_idle", AsyncMock()),
            patch.object(
                manager,
                "_get_uploaded_file",
                Mock(side_effect={"source": source, "mask": mask}.get),
            ),
            patch(
                f"{JOBS_MODULE}.probe_video",
                AsyncMock(side_effect=[source_metadata, mask_metadata]),
            ),
            patch(
                f"{JOBS_MODULE}.count_video_frames",
                AsyncMock(side_effect=[311, 310]),
            ),
            patch.object(manager, "_submit", submit),
            self.assertRaisesRegex(JobRequestError, "Число кадров"),
        ):
            await manager.start_context_loop(
                "masked_video_inpaint", "source", "mask", "Prompt", None
            )
        submit.assert_not_awaited()

    async def test_start_submits_one_pinned_job_after_video_validation(self) -> None:
        manager, _ = await self.make_manager()
        source = UploadedFile("source", "source.mp4", Path("/source.mp4"), "video")
        mask = UploadedFile("mask", "mask.mp4", Path("/mask.mp4"), "video")
        metadata = VideoMetadata(13.0, 1920, 1080, 24.0, True)
        prompt: ComfyPrompt = {
            "20": {"class_type": "MiniMaxH3ChainAssemble", "inputs": {}}
        }
        submit = AsyncMock(return_value={"id": "job", "status": "queued"})
        with (
            patch.object(
                manager,
                "_context_loop_preflight",
                AsyncMock(return_value=({}, (), (), None)),
            ),
            patch.object(manager, "_require_gpu_idle", AsyncMock()),
            patch.object(
                manager,
                "_get_uploaded_file",
                Mock(side_effect={"source": source, "mask": mask}.get),
            ),
            patch(
                f"{JOBS_MODULE}.probe_video",
                AsyncMock(side_effect=[metadata, metadata]),
            ),
            patch(
                f"{JOBS_MODULE}.count_video_frames",
                AsyncMock(return_value=311),
            ),
            patch(
                f"{JOBS_MODULE}.build_context_loop_prompt",
                return_value=prompt,
            ) as build,
            patch.object(manager, "_submit", submit),
        ):
            result = await manager.start_context_loop(
                "masked_video_inpaint", "source", "mask", "Prompt", None
            )
        self.assertEqual(result["status"], "queued")
        submit.assert_awaited_once()
        submit_call = submit.await_args
        assert submit_call is not None
        arguments = cast(tuple[object, ...], submit_call.args)
        self.assertEqual(arguments[1], "context_loop")
        self.assertEqual(arguments[2], prompt)
        self.assertEqual(arguments[3], {"source", "mask"})
        self.assertEqual(arguments[5], "h3_base")
        build_call = build.call_args
        assert build_call is not None
        self.assertEqual(build_call.args[5:7], (24.0, 311))
