from __future__ import annotations

import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from unittest.mock import AsyncMock, Mock, patch

from ...platform.comfy import ComfyUIClient
from ...platform.config import Settings
from ...platform.uploads import UploadedFile, UploadStore
from ..readiness import ReadinessManager
from .jobs import JobManager, JobNotReadyError, JobRequestError

CONFIG_MODULE = "web.backend.platform.config.config"
JOBS_MODULE = "web.backend.features.jobs.jobs"
IMAGE_ID = "a" * 32

# Fake `tela render`: records its arguments and writes the -o file (or sleeps).
FAKE_TELA = """#!/bin/sh
printf '%s\\n' "$@" > "$(dirname "$0")/args.txt"
echo "step 1/6"
if [ -n "$TELA_FAKE_SLEEP" ]; then sleep "$TELA_FAKE_SLEEP"; fi
while [ "$#" -gt 0 ]; do
  if [ "$1" = "-o" ]; then printf 'mp4' > "$2"; fi
  shift
done
exit "${TELA_FAKE_EXIT:-0}"
"""


@dataclass(frozen=True, slots=True)
class Workspace:
    root: Path
    binary: Path
    image: Path


def make_workspace(test: unittest.TestCase) -> Workspace:
    temporary = tempfile.TemporaryDirectory()
    test.addCleanup(temporary.cleanup)
    root = Path(temporary.name)
    for name in ("input", "output", "models", "bin", "tela"):
        (root / name).mkdir()
    binary = root / "bin" / "tela"
    _ = binary.write_text(FAKE_TELA, encoding="utf-8")
    binary.chmod(0o755)
    image = root / "input" / "ref.png"
    _ = image.write_bytes(b"png")
    return Workspace(root, binary, image)


class TelaJobTests(unittest.IsolatedAsyncioTestCase):
    def make_manager(
        self, workspace: Workspace, binary: Path | None = None
    ) -> tuple[JobManager, Mock]:
        root = workspace.root
        with (
            patch(f"{CONFIG_MODULE}._load_environment", return_value={}),
            patch(
                f"{CONFIG_MODULE}._manifest_model_root", return_value=root / "models"
            ),
        ):
            settings = Settings.from_environment(
                environ={
                    "REAL_CONNECTION": "true",
                    "COMFYUI_INPUT_ROOT": str(root / "input"),
                    "COMFYUI_OUTPUT_ROOT": str(root / "output"),
                    "TELA_BIN": str(binary or workspace.binary),
                    "TELA_MODELS": str(root / "tela"),
                }
            )
        comfy = Mock(spec=ComfyUIClient)
        comfy.health = AsyncMock(return_value=True)
        comfy.queue = AsyncMock(return_value={"queue_running": [], "queue_pending": []})
        comfy.system_stats = AsyncMock(
            return_value={"devices": [{"type": "cuda", "vram_free": 1}]}
        )
        comfy.free_memory = AsyncMock()
        comfy.submit_prompt = AsyncMock()
        uploads = Mock(spec=UploadStore)
        uploads.get = Mock(
            return_value=UploadedFile(
                IMAGE_ID, workspace.image.name, workspace.image, "image"
            )
        )
        manager = JobManager(
            settings,
            cast(ReadinessManager, Mock(ready=True)),
            cast(UploadStore, uploads),
            cast(ComfyUIClient, comfy),
        )
        return manager, comfy

    async def start(self, manager: JobManager, **overrides: object) -> str:
        values: dict[str, object] = {
            "prompt": "<Picture 1> smiles.",
            "reference_image_ids": [IMAGE_ID],
            "reference_video_id": None,
            "duration_seconds": 5.0,
            "seed": 7,
            "engine": "tela",
        }
        values.update(overrides)
        with patch(f"{JOBS_MODULE}.TELA_FREE_SETTLE_SECONDS", 0):
            snapshot = await manager.start_pika_generation(**values)  # pyright: ignore[reportArgumentType]
        return str(snapshot["id"])

    async def finish(self, manager: JobManager, job_id: str) -> dict[str, object]:
        task = manager._jobs[job_id].monitor_task  # pyright: ignore[reportPrivateUsage]
        assert task is not None
        await task
        return manager.get(job_id)

    async def test_renders_with_tela_and_serves_the_result(self) -> None:
        workspace = make_workspace(self)
        manager, comfy = self.make_manager(workspace)

        job_id = await self.start(manager, realism_strength=0.8)
        snapshot = await self.finish(manager, job_id)

        self.assertEqual(snapshot["status"], "complete")
        self.assertEqual(snapshot["resultUrl"], f"/api/jobs/{job_id}/output")
        result, _ = manager.get_output(job_id)
        self.assertEqual(result.subfolder, f"workbench/jobs/{job_id}")
        self.assertTrue(
            (workspace.root / "output" / result.subfolder / result.filename).is_file()
        )
        comfy.free_memory.assert_awaited_once()
        comfy.submit_prompt.assert_not_awaited()
        args = (
            (workspace.root / "bin" / "args.txt")
            .read_text(encoding="utf-8")
            .split("\n")
        )
        self.assertIn("render", args)
        self.assertIn(f"{workspace.image}:1.0322mp", args)
        prompt_arg = args[args.index("--prompt") + 1]
        self.assertTrue(prompt_arg.startswith("@"))
        # The prompt file is a derived input and is removed after the render.
        self.assertFalse(Path(prompt_arg[1:]).exists())

    async def test_failed_render_reports_the_log_tail(self) -> None:
        manager, _ = self.make_manager(make_workspace(self))

        with patch.dict("os.environ", {"TELA_FAKE_EXIT": "3"}):
            job_id = await self.start(manager)
            snapshot = await self.finish(manager, job_id)

        self.assertEqual(snapshot["status"], "error")
        self.assertIn("кодом 3", str(snapshot["error"]))
        self.assertIn("step 1/6", str(snapshot["error"]))

    async def test_cancel_stops_the_render_and_gpu_is_busy_meanwhile(self) -> None:
        manager, _ = self.make_manager(make_workspace(self))

        with patch.dict("os.environ", {"TELA_FAKE_SLEEP": "30"}):
            job_id = await self.start(manager)
        with self.assertRaisesRegex(JobNotReadyError, "Tela"):
            await manager._require_gpu_idle()  # pyright: ignore[reportPrivateUsage]
        snapshot = await manager.cancel(job_id)

        self.assertEqual(snapshot["status"], "cancelled")

    async def test_rejects_comfyui_only_features_and_missing_binary(self) -> None:
        workspace = make_workspace(self)
        manager, comfy = self.make_manager(workspace)
        with self.assertRaisesRegex(JobRequestError, "только в ComfyUI"):
            _ = await self.start(manager, draft_to_full=True)
        with self.assertRaisesRegex(JobRequestError, "comfyui или tela"):
            _ = await self.start(manager, engine="other")

        missing, _ = self.make_manager(workspace, workspace.root / "bin" / "absent")
        with self.assertRaisesRegex(JobNotReadyError, "Tela не установлена"):
            _ = await self.start(missing)
        comfy.free_memory.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
