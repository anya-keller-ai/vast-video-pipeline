from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import secrets
import signal
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast

import aiohttp
from aiohttp import WSMsgType

from ...platform.comfy import (
    ComfyPrompt,
    ComfyUIClient,
    ComfyUIError,
    ComfyVideoResult,
    as_string_mapping,
    stringify_error,
)
from ...platform.config import Settings
from ...platform.media import count_video_frames, normalize_reference_video, probe_video
from ...platform.uploads import UploadedFile, UploadStore
from ..context_loop import (
    ContextLoopWorkflow,
    ContextLoopWorkflowError,
    build_context_loop_prompt,
    canonical_frame_count,
    inspect_context_loop_readiness,
)
from ..frame_interpolation import (
    INTERPOLATION_BUNDLE_ID,
    INTERPOLATION_SAVE_NODE_ID,
    build_interpolation_prompt,
)
from ..h3 import (
    H3_DEFAULT_RESOLUTION,
    H3_GENERATION_CONFIG,
    H3_MAX_REFERENCE_SECONDS,
    H3_MIN_REFERENCE_SECONDS,
    GuideFrame,
    GuideRequest,
)
from ..model_bundles import ModelBundleManager
from ..open_h3 import (
    OpenH3Inspection,
    OpenH3WorkflowError,
    build_open_h3_prompt,
    inspect_open_h3_readiness,
    is_loopback_comfy_url,
    is_supported_open_h3_frame_count,
    open_h3_frame_count_error,
    route_bundle_id,
    route_spec,
)
from ..pika import (
    PIKA_DEFAULT_MODEL_VARIANT,
    PIKA_DRAFT_TO_FULL_NODE_CLASSES,
    PIKA_SAVE_NODE_ID,
    build_pika_ref2va_prompt,
    pika_bundle_id,
    validate_pika_draft_metadata,
)
from ..readiness import ReadinessManager
from ..relayvsr import (
    RELAYVSR_SAVE_NODE_ID,
    build_relayvsr_prompt,
    relayvsr_bundle_id,
)
from ..tela import (
    COMFYUI_ENGINE,
    TELA_ENGINE,
    TelaPikaRender,
    build_tela_pika_args,
    pika_tela_bundle_id,
    tela_prompt_text,
    tela_status_line,
)

JobMode = Literal[
    "context_loop",
    "pika",
    "interpolate",
    "open_h3",
    "relayvsr",
]
JobStatus = Literal["queued", "running", "complete", "error", "cancelled"]
TERMINAL_STATUSES = frozenset({"complete", "error", "cancelled"})
CANCEL_CONFIRM_ATTEMPTS = 30
# ComfyUI applies /free on its worker loop; give it time before Tela allocates.
TELA_FREE_SETTLE_SECONDS = 3.0
TELA_STOP_SECONDS = 15.0
TELA_LOG_TAIL_LINES = 20
VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".webm", ".mov", ".m4v"})


class JobRequestError(Exception):
    pass


class JobNotReadyError(JobRequestError):
    pass


@dataclass(slots=True)
class WorkbenchJob:
    id: str
    mode: JobMode
    prompt: ComfyPrompt
    output_filename: str
    current_message: str
    input_ids: set[str]
    derived_paths: list[Path]
    model_bundle_id: str
    status: JobStatus = "queued"
    prompt_id: str | None = None
    current_node: str | None = None
    progress_percent: int | None = None
    progress_label: str | None = None
    result: ComfyVideoResult | None = None
    error: str | None = None
    monitor_task: asyncio.Task[None] | None = None
    process: asyncio.subprocess.Process | None = None
    log_tail: list[str] = field(default_factory=list)
    execution_finished: bool = False
    cancel_requested: bool = False
    started_at: float = field(default_factory=time.monotonic)
    finished_at: float | None = None

    def elapsed_seconds(self) -> float:
        end = self.finished_at if self.finished_at is not None else time.monotonic()
        return max(end - self.started_at, 0.0)


class JobManager:
    def __init__(
        self,
        settings: Settings,
        readiness: ReadinessManager,
        uploads: UploadStore,
        comfy: ComfyUIClient,
        model_bundles: ModelBundleManager | None = None,
    ) -> None:
        self._settings: Settings = settings
        self._readiness: ReadinessManager = readiness
        self._uploads: UploadStore = uploads
        self._comfy: ComfyUIClient = comfy
        self._model_bundles: ModelBundleManager | None = model_bundles
        self._jobs: dict[str, WorkbenchJob] = {}
        self._submit_lock: asyncio.Lock = asyncio.Lock()

    async def start_pika_generation(
        self,
        prompt: str,
        reference_image_ids: list[str],
        reference_video_id: str | None,
        duration_seconds: float,
        seed: int,
        ref_image_size: str = "match",
        reference_audio_ids: list[str] | None = None,
        resolution: str = H3_DEFAULT_RESOLUTION,
        guides: Sequence[GuideRequest] = (),
        draft_to_full: bool = False,
        draft_video_id: str | None = None,
        model_variant: str = PIKA_DEFAULT_MODEL_VARIANT,
        realism_strength: float | None = None,
        engine: str = COMFYUI_ENGINE,
    ) -> dict[str, object]:
        async with self._submit_lock:
            return await self._start_pika_generation(
                prompt,
                reference_image_ids,
                reference_video_id,
                duration_seconds,
                seed,
                ref_image_size,
                reference_audio_ids,
                resolution,
                guides,
                draft_to_full,
                draft_video_id,
                model_variant,
                realism_strength,
                engine,
            )

    async def _start_pika_generation(
        self,
        prompt: str,
        reference_image_ids: list[str],
        reference_video_id: str | None,
        duration_seconds: float,
        seed: int,
        ref_image_size: str = "match",
        reference_audio_ids: list[str] | None = None,
        resolution: str = H3_DEFAULT_RESOLUTION,
        guides: Sequence[GuideRequest] = (),
        draft_to_full: bool = False,
        draft_video_id: str | None = None,
        model_variant: str = PIKA_DEFAULT_MODEL_VARIANT,
        realism_strength: float | None = None,
        engine: str = COMFYUI_ENGINE,
    ) -> dict[str, object]:
        use_tela = engine == TELA_ENGINE
        if engine not in (COMFYUI_ENGINE, TELA_ENGINE):
            raise JobRequestError("Движок Pika: comfyui или tela.")
        if use_tela and (guides or draft_to_full):
            raise JobRequestError(
                "Опорные кадры и «Черновик → полный размер» работают только в ComfyUI."
            )
        try:
            bundle_id = (
                pika_tela_bundle_id(model_variant)
                if use_tela
                else pika_bundle_id(model_variant)
            )
        except ValueError as error:
            raise JobRequestError(str(error)) from error
        await self._require_ready(bundle_id)
        if use_tela and not os.access(self._settings.tela_bin, os.X_OK):
            raise JobNotReadyError(
                f"Tela не установлена: {self._settings.tela_bin} не найден."
            )
        if draft_to_full:
            await self._require_nodes(bundle_id, PIKA_DRAFT_TO_FULL_NODE_CLASSES)
        elif draft_video_id is not None:
            raise JobRequestError("draftVideoId доступен только в режиме refinement.")
        await self._require_gpu_idle()
        if not prompt.strip():
            raise JobRequestError("Для Pika нужен непустой промт.")
        if draft_to_full and draft_video_id is None:
            raise JobRequestError("Для refinement загрузите готовый draft MP4.")
        job_id = uuid.uuid4().hex
        uploaded: list[UploadedFile] = []
        derived_paths: list[Path] = []
        try:
            images = [
                self._get_uploaded_file(identifier, "image")
                for identifier in reference_image_ids
            ]
            uploaded.extend(images)
            audios = [
                self._get_uploaded_file(identifier, "audio")
                for identifier in reference_audio_ids or []
            ]
            uploaded.extend(audios)
            guide_files = [
                self._get_uploaded_file(guide.image_id, "image") for guide in guides
            ]
            uploaded.extend(guide_files)
            guide_frames = [
                GuideFrame(file.filename, guide.frame)
                for file, guide in zip(guide_files, guides, strict=True)
            ]
            draft_filename = None
            workflow_duration = duration_seconds
            if draft_video_id is not None:
                draft_file = self._get_uploaded_file(draft_video_id, "video")
                uploaded.append(draft_file)
                draft_metadata = await probe_video(draft_file.path)
                frame_count = await count_video_frames(draft_file.path)
                try:
                    validate_pika_draft_metadata(
                        draft_file.filename,
                        draft_metadata.frame_rate,
                        draft_metadata.has_audio,
                        frame_count,
                    )
                except ValueError as error:
                    raise JobRequestError(str(error)) from error
                workflow_duration = frame_count / H3_GENERATION_CONFIG.fps
                draft_filename = draft_file.filename
            reference_video = None
            if reference_video_id is not None:
                source_video = self._get_uploaded_file(reference_video_id, "video")
                uploaded.append(source_video)
                metadata = await probe_video(source_video.path)
                if (
                    not H3_MIN_REFERENCE_SECONDS
                    <= metadata.duration_seconds
                    <= H3_MAX_REFERENCE_SECONDS
                ):
                    raise JobRequestError(
                        "Pika Ref2VA: reference-видео от 2 до 15 секунд."
                    )
                normalized_path = await normalize_reference_video(
                    source_video.path,
                    self._settings.input_root / f"workbench-ref-{job_id}.mp4",
                )
                derived_paths.append(normalized_path)
                reference_video = normalized_path.name
            if use_tela:
                return await self._submit_tela(
                    job_id,
                    TelaPikaRender(
                        prompt=prompt,
                        reference_images=[image.path for image in images],
                        reference_video=None
                        if reference_video is None
                        else self._settings.input_root / reference_video,
                        reference_audios=[audio.path for audio in audios],
                        duration_seconds=workflow_duration,
                        resolution=resolution,
                        seed=seed,
                        ref_image_size=ref_image_size,
                        model_variant=model_variant,
                        realism_strength=realism_strength,
                    ),
                    {file.id for file in uploaded},
                    derived_paths,
                    bundle_id,
                )
            try:
                workflow = build_pika_ref2va_prompt(
                    prompt,
                    job_id,
                    [image.filename for image in images],
                    reference_video,
                    workflow_duration,
                    seed,
                    ref_image_size,
                    reference_audios=[audio.filename for audio in audios],
                    resolution=resolution,
                    guides=guide_frames,
                    draft_to_full=draft_to_full,
                    draft_video=draft_filename,
                    model_variant=model_variant,
                    realism_strength=realism_strength,
                )
            except ValueError as error:
                raise JobRequestError(str(error)) from error
            return await self._submit(
                job_id,
                "pika",
                workflow,
                {file.id for file in uploaded},
                derived_paths,
                bundle_id,
            )
        except Exception:
            self._cleanup_inputs({file.id for file in uploaded}, derived_paths)
            raise

    async def context_loop_readiness(
        self, workflow: ContextLoopWorkflow
    ) -> dict[str, object]:
        _, missing_nodes, missing_models, error = await self._context_loop_preflight(
            workflow
        )
        if error is None:
            try:
                queue = await self._comfy.queue()
            except ComfyUIError:
                error = "Не удалось проверить очередь ComfyUI; запуск заблокирован."
            else:
                for key in ("queue_running", "queue_pending"):
                    value = queue.get(key)
                    if not isinstance(value, list):
                        error = (
                            "ComfyUI вернул неполную очередь; запуск "
                            "безопасно заблокирован."
                        )
                        break
                    if value:
                        error = "GPU занят текущей или внешней ComfyUI-задачей."
                        break
        ready = error is None
        return {
            "ready": ready,
            "message": error
            or "Pinned Context Loop узлы и точные H3-модели доступны; очередь "
            "проверится повторно перед запуском.",
            "missingNodes": list(missing_nodes),
            "missingModels": list(missing_models),
        }

    async def open_h3_readiness(self, route: str) -> dict[str, object]:
        _, inspection, error = await self._open_h3_preflight(route)
        if error is None:
            try:
                queue = await self._comfy.queue()
            except ComfyUIError:
                error = "Не удалось проверить очередь ComfyUI; запуск заблокирован."
            else:
                for key in ("queue_running", "queue_pending"):
                    value = queue.get(key)
                    if not isinstance(value, list):
                        error = (
                            "ComfyUI вернул неполную очередь; запуск "
                            "безопасно заблокирован."
                        )
                        break
                    if value:
                        error = "GPU занят текущей или внешней ComfyUI-задачей."
                        break
        return {
            "ready": error is None,
            "message": error
            or "Узлы, модели и очередь проверены; перед отправкой "
            "workflow GPU будет проверен повторно. Лицензии подтверждаешь ты.",
            "missingNodes": list(inspection.missing_nodes) if inspection else [],
            "missingModels": list(inspection.missing_models) if inspection else [],
            "schemaIssues": list(inspection.schema_issues) if inspection else [],
            "licenseIssues": list(inspection.license_issues) if inspection else [],
        }

    async def start_context_loop(
        self,
        workflow: ContextLoopWorkflow,
        source_video_id: str,
        mask_video_id: str,
        prompt: str,
        reference_image_id: str | None,
    ) -> dict[str, object]:
        async with self._submit_lock:
            return await self._start_context_loop(
                workflow,
                source_video_id,
                mask_video_id,
                prompt,
                reference_image_id,
            )

    async def _start_context_loop(
        self,
        workflow: ContextLoopWorkflow,
        source_video_id: str,
        mask_video_id: str,
        prompt: str,
        reference_image_id: str | None,
    ) -> dict[str, object]:
        object_info, _, _, preflight_error = await self._context_loop_preflight(
            workflow
        )
        if preflight_error is not None or object_info is None:
            raise JobNotReadyError(
                preflight_error or "Не удалось проверить Context Loop workflow."
            )
        await self._require_gpu_idle()
        if source_video_id == mask_video_id:
            raise JobRequestError(
                "Исходное видео и mask-video должны быть разными файлами."
            )
        if workflow == "ref2v_masked_video_inpaint" and reference_image_id is None:
            raise JobRequestError("Для Ref2V загрузите изображение-референс.")
        if workflow == "masked_video_inpaint" and reference_image_id is not None:
            raise JobRequestError(
                "Изображение-референс доступно только в режиме Ref2V."
            )

        uploaded: list[UploadedFile] = []
        try:
            source = self._get_uploaded_file(source_video_id, "video")
            uploaded.append(source)
            mask = self._get_uploaded_file(mask_video_id, "video")
            uploaded.append(mask)
            reference = (
                self._get_uploaded_file(reference_image_id, "image")
                if reference_image_id is not None
                else None
            )
            if reference is not None:
                uploaded.append(reference)

            source_metadata = await probe_video(source.path)
            mask_metadata = await probe_video(mask.path)
            if (
                source_metadata.width != mask_metadata.width
                or source_metadata.height != mask_metadata.height
            ):
                raise JobRequestError(
                    "Исходное видео и mask-video должны иметь одинаковые размеры кадра."
                )
            if not math.isclose(
                source_metadata.frame_rate,
                mask_metadata.frame_rate,
                rel_tol=0.0,
                abs_tol=0.001,
            ):
                raise JobRequestError(
                    "FPS исходного видео и mask-video должны совпадать."
                )
            source_frames = await count_video_frames(source.path)
            mask_frames = await count_video_frames(mask.path)
            if source_frames != mask_frames:
                raise JobRequestError(
                    "Число кадров исходного видео и mask-video должно совпадать."
                )
            if not source_metadata.has_audio:
                raise JobRequestError(
                    "Текущий pinned workflow требует аудиодорожку в исходном видео."
                )

            job_id = uuid.uuid4().hex
            run_name = f"context_loop_{job_id}"
            try:
                comfy_prompt = build_context_loop_prompt(
                    workflow,
                    object_info,
                    source.filename,
                    mask.filename,
                    prompt,
                    source_metadata.frame_rate,
                    canonical_frame_count(source_frames, source_metadata.frame_rate),
                    run_name,
                    reference.filename if reference is not None else None,
                    frame_width=source_metadata.width,
                    frame_height=source_metadata.height,
                )
            except ContextLoopWorkflowError as error:
                raise JobRequestError(str(error)) from error
            return await self._submit(
                job_id,
                "context_loop",
                comfy_prompt,
                {file.id for file in uploaded},
                [],
                "h3_base",
            )
        except Exception:
            self._cleanup_inputs({file.id for file in uploaded}, [])
            raise

    async def start_open_h3(
        self,
        route: str,
        source_video_id: str,
        prompt: str,
        license_acknowledged: bool,
    ) -> dict[str, object]:
        async with self._submit_lock:
            return await self._start_open_h3(
                route,
                source_video_id,
                prompt,
                license_acknowledged,
            )

    async def _start_open_h3(
        self,
        route: str,
        source_video_id: str,
        prompt: str,
        license_acknowledged: bool,
    ) -> dict[str, object]:
        spec = route_spec(route)
        if not license_acknowledged:
            raise JobRequestError("Подтверди применимость лицензии и территории.")
        object_info, _, preflight_error = await self._open_h3_preflight(route)
        if preflight_error is not None or object_info is None:
            raise JobNotReadyError(
                preflight_error or "Не удалось проверить H3 workflow readiness."
            )
        # Each route has its own model bundle; h3_base is not used by these graphs.
        bundle_id = route_bundle_id(route)
        await self._require_ready(bundle_id)
        await self._require_gpu_idle()

        uploaded: list[UploadedFile] = []
        try:
            source = self._get_uploaded_file(source_video_id, "video")
            uploaded.append(source)
            metadata = await probe_video(source.path)
            if (metadata.width, metadata.height) != spec.input_size:
                width, height = spec.input_size
                raise JobRequestError(
                    f"Маршрут требует видео {width}×{height}; "
                    f"получено {metadata.width}×{metadata.height}."
                )
            if not math.isclose(metadata.frame_rate, 24.0, rel_tol=0.0, abs_tol=0.01):
                raise JobRequestError("Для H3-маршрутов требуется видео 24 FPS.")
            if not metadata.has_audio:
                raise JobRequestError("Исходное видео должно содержать аудиодорожку.")
            frame_count = await count_video_frames(source.path)
            if not is_supported_open_h3_frame_count(route, frame_count):
                raise JobRequestError(open_h3_frame_count_error(route))
            job_id = uuid.uuid4().hex
            try:
                workflow = build_open_h3_prompt(
                    route,
                    object_info,
                    source.filename,
                    prompt,
                    job_id,
                    secrets.randbits(64),
                    metadata.frame_rate,
                    frame_count,
                )
            except OpenH3WorkflowError as error:
                raise JobRequestError(str(error)) from error
            return await self._submit(
                job_id,
                "open_h3",
                workflow,
                {source.id},
                [],
                bundle_id,
            )
        except Exception:
            self._cleanup_inputs({file.id for file in uploaded}, [])
            raise

    async def start_interpolation(
        self, video_id: str, model_key: str, multiplier: int
    ) -> dict[str, object]:
        async with self._submit_lock:
            return await self._start_interpolation(video_id, model_key, multiplier)

    async def _start_interpolation(
        self, video_id: str, model_key: str, multiplier: int
    ) -> dict[str, object]:
        await self._require_ready(INTERPOLATION_BUNDLE_ID)
        await self._require_gpu_idle()
        video = self._get_uploaded_file(video_id, "video")
        job_id = uuid.uuid4().hex
        try:
            metadata = await probe_video(video.path)
            try:
                workflow = build_interpolation_prompt(
                    job_id,
                    video.filename,
                    model_key,
                    multiplier,
                    metadata.width,
                    metadata.height,
                )
            except ValueError as error:
                raise JobRequestError(str(error)) from error
            return await self._submit(
                job_id, "interpolate", workflow, {video.id}, [], INTERPOLATION_BUNDLE_ID
            )
        except Exception:
            self._cleanup_inputs({video.id}, [])
            raise

    async def start_relayvsr(self, video_id: str, scale: int) -> dict[str, object]:
        async with self._submit_lock:
            return await self._start_relayvsr(video_id, scale)

    async def _start_relayvsr(self, video_id: str, scale: int) -> dict[str, object]:
        try:
            bundle_id = relayvsr_bundle_id(scale)
        except ValueError as error:
            raise JobRequestError(str(error)) from error
        await self._require_ready(bundle_id)
        await self._require_gpu_idle()
        video = self._get_uploaded_file(video_id, "video")
        job_id = uuid.uuid4().hex
        try:
            try:
                workflow = build_relayvsr_prompt(
                    job_id, video.filename, scale, secrets.randbits(32)
                )
            except ValueError as error:
                raise JobRequestError(str(error)) from error
            return await self._submit(
                job_id, "relayvsr", workflow, {video.id}, [], bundle_id
            )
        except Exception:
            self._cleanup_inputs({video.id}, [])
            raise

    def upload_in_use(self, upload_id: str) -> bool:
        return any(
            upload_id in job.input_ids
            and job.status != "complete"
            and not job.execution_finished
            for job in self._jobs.values()
        )

    def bundle_in_use(self, bundle_id: str) -> bool:
        return any(
            job.model_bundle_id == bundle_id
            and job.status != "complete"
            and not job.execution_finished
            for job in self._jobs.values()
        )

    def get(self, job_id: str) -> dict[str, object]:
        normalized_id = _normalize_job_id(job_id)
        job = self._jobs.get(normalized_id)
        if job is None:
            raise KeyError("Задача не найдена.")
        return self._snapshot(job)

    async def cancel(self, job_id: str) -> dict[str, object]:
        job = self._jobs.get(_normalize_job_id(job_id))
        if job is None:
            raise KeyError("Задача не найдена.")
        if job.status in TERMINAL_STATUSES:
            return self._snapshot(job)
        if job.process is not None:
            job.cancel_requested = True
            await _stop_process(job.process)
            if job.monitor_task is not None:
                _ = await asyncio.gather(job.monitor_task, return_exceptions=True)
            return self._snapshot(job)
        prompt_id = job.prompt_id
        if prompt_id is None:
            raise JobRequestError("У задачи ещё нет prompt ID в ComfyUI.")
        try:
            running, pending = await self._queue_ids()
            job.cancel_requested = True
            if prompt_id in pending:
                await self._comfy.delete_queued(prompt_id)
            elif prompt_id in running:
                if len(running) != 1:
                    raise JobRequestError(
                        "Выполняется несколько задач ComfyUI; отмена не отправлена."
                    )
                await self._comfy.interrupt()
            # Otherwise ComfyUI already finished the prompt and nothing is left
            # to stop; the job is only waiting for a result, so it ends here.
            for _ in range(CANCEL_CONFIRM_ATTEMPTS):
                await asyncio.sleep(1)
                running, pending = await self._queue_ids()
                if prompt_id not in running and prompt_id not in pending:
                    break
            else:
                raise JobRequestError(
                    "Не удалось подтвердить отмену: задача всё ещё в очереди ComfyUI."
                )
        except (ComfyUIError, JobRequestError) as error:
            job.cancel_requested = False
            if isinstance(error, JobRequestError):
                raise
            raise JobRequestError(str(error)) from error
        job.status = "cancelled"
        job.current_message = "Отменено пользователем."
        job.progress_percent = None
        job.progress_label = None
        job.finished_at = time.monotonic()
        return self._snapshot(job)

    async def _queue_ids(self) -> tuple[list[str], list[str]]:
        queue = await self._comfy.queue()
        return _queue_prompt_ids(queue.get("queue_running")), _queue_prompt_ids(
            queue.get("queue_pending")
        )

    def get_output(self, job_id: str) -> tuple[ComfyVideoResult, str]:
        normalized_id = _normalize_job_id(job_id)
        job = self._jobs.get(normalized_id)
        if job is None:
            raise KeyError("Задача не найдена.")
        if job.status != "complete" or job.result is None:
            raise JobRequestError("Результат появится после завершения ComfyUI job.")
        return job.result, job.output_filename

    async def close(self) -> None:
        tasks = [
            job.monitor_task
            for job in self._jobs.values()
            if job.monitor_task is not None
        ]
        for job in self._jobs.values():
            if job.process is not None and job.process.returncode is None:
                await _stop_process(job.process)
            if job.monitor_task is not None and not job.monitor_task.done():
                _ = job.monitor_task.cancel()
        if tasks:
            _ = await asyncio.gather(*tasks, return_exceptions=True)

    async def _submit(
        self,
        job_id: str,
        mode: JobMode,
        workflow: ComfyPrompt,
        input_ids: set[str],
        derived_paths: list[Path],
        model_bundle_id: str,
    ) -> dict[str, object]:
        await self._require_gpu_idle()
        client_id = uuid.uuid4().hex
        websocket = await self._comfy.connect_websocket(client_id)
        try:
            prompt_id = await self._comfy.submit_prompt(workflow, client_id)
        except Exception:
            _ = await websocket.close()
            self._cleanup_inputs(input_ids, derived_paths)
            raise

        output_filename = f"{mode}-{job_id}.mp4"
        job = WorkbenchJob(
            id=job_id,
            mode=mode,
            prompt=workflow,
            output_filename=output_filename,
            current_message="Задача добавлена в очередь ComfyUI.",
            input_ids=input_ids,
            derived_paths=derived_paths,
            model_bundle_id=model_bundle_id,
            prompt_id=prompt_id,
        )
        self._jobs[job_id] = job
        if self._model_bundles is not None:
            self._model_bundles.mark_in_use(model_bundle_id)
        job.monitor_task = asyncio.create_task(self._monitor(job, websocket))
        return self._snapshot(job)

    async def _submit_tela(
        self,
        job_id: str,
        render: TelaPikaRender,
        input_ids: set[str],
        derived_paths: list[Path],
        model_bundle_id: str,
    ) -> dict[str, object]:
        await self._require_gpu_idle()
        subfolder = f"workbench/jobs/{job_id}"
        output_dir = self._settings.output_root / subfolder
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / "pika-tela.mp4"
        prompt_file = self._settings.input_root / f"workbench-tela-{job_id}.txt"
        try:
            _ = prompt_file.write_text(tela_prompt_text(render), encoding="utf-8")
            derived_paths.append(prompt_file)
            args = build_tela_pika_args(
                self._settings.tela_bin,
                self._settings.model_root,
                render,
                prompt_file,
                output_path,
            )
        except (OSError, ValueError) as error:
            raise JobRequestError(str(error)) from error
        try:
            await self._comfy.free_memory()
        except ComfyUIError as error:
            raise JobNotReadyError(str(error)) from error
        await asyncio.sleep(TELA_FREE_SETTLE_SECONDS)
        self._settings.tela_models_root.mkdir(parents=True, exist_ok=True)
        process = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
            env={
                **os.environ,
                "TELA_MODELS": str(self._settings.tela_models_root),
                "COMFYUI_MODELS": str(self._settings.model_root),
            },
        )
        job = WorkbenchJob(
            id=job_id,
            mode="pika",
            prompt={},
            output_filename=f"pika-{job_id}.mp4",
            current_message="Рендер в Tela запущен.",
            input_ids=input_ids,
            derived_paths=derived_paths,
            model_bundle_id=model_bundle_id,
            status="running",
            progress_label="Рендер в Tela",
            process=process,
        )
        self._jobs[job_id] = job
        if self._model_bundles is not None:
            self._model_bundles.mark_in_use(model_bundle_id)
        job.monitor_task = asyncio.create_task(
            self._monitor_tela(job, process, output_path, subfolder)
        )
        return self._snapshot(job)

    async def _monitor_tela(
        self,
        job: WorkbenchJob,
        process: asyncio.subprocess.Process,
        output_path: Path,
        subfolder: str,
    ) -> None:
        try:
            if process.stdout is not None:
                async for raw in process.stdout:
                    line = tela_status_line(raw.decode("utf-8", errors="replace"))
                    if line is None:
                        continue
                    job.log_tail = [*job.log_tail, line][-TELA_LOG_TAIL_LINES:]
                    job.current_message = line
            return_code = await process.wait()
            if job.cancel_requested:
                job.status = "cancelled"
                job.current_message = "Отменено пользователем."
            elif return_code == 0 and output_path.is_file():
                job.result = ComfyVideoResult(output_path.name, subfolder, "output")
                job.status = "complete"
                job.current_message = "Видео сохранено Tela и готово к просмотру."
                job.progress_percent = 100
            else:
                details = " | ".join(job.log_tail[-3:]) or "нет вывода"
                job.status = "error"
                job.error = f"Tela завершилась с кодом {return_code}: {details}"
                job.current_message = job.error
        except asyncio.CancelledError:
            raise
        except Exception as error:
            job.status = "error"
            job.error = _safe_error(error)
            job.current_message = job.error
        finally:
            job.execution_finished = True
            job.progress_label = None
            if job.finished_at is None:
                job.finished_at = time.monotonic()
            self._cleanup_inputs(job.input_ids, job.derived_paths)
            if self._model_bundles is not None:
                self._model_bundles.mark_available(job.model_bundle_id)

    async def _monitor(
        self,
        job: WorkbenchJob,
        websocket: aiohttp.ClientWebSocketResponse,
    ) -> None:
        try:
            while job.status not in TERMINAL_STATUSES:
                try:
                    message = await websocket.receive(
                        timeout=self._settings.readiness_poll_seconds
                    )
                except TimeoutError:
                    message = None
                if message is not None:
                    await self._handle_websocket_message(job, message)
                if job.status in TERMINAL_STATUSES:
                    break
                await self._refresh_history(job)
                if job.status in TERMINAL_STATUSES:
                    break
                if message is not None and message.type in {
                    WSMsgType.CLOSE,
                    WSMsgType.CLOSED,
                    WSMsgType.CLOSING,
                }:
                    raise ComfyUIError(
                        "Соединение ComfyUI потеряно; GPU job может продолжаться."
                    )
                await self._refresh_queue_position(job)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            job.status = "error"
            job.error = _safe_error(error)
            job.current_message = job.error
        finally:
            _ = await websocket.close()
            if job.finished_at is None and job.status in TERMINAL_STATUSES:
                job.finished_at = time.monotonic()
            if job.status in {"complete", "cancelled"} or job.execution_finished:
                self._cleanup_inputs(job.input_ids, job.derived_paths)
                if self._model_bundles is not None:
                    self._model_bundles.mark_available(job.model_bundle_id)

    async def _handle_websocket_message(
        self,
        job: WorkbenchJob,
        message: aiohttp.WSMessage,
    ) -> None:
        if job.cancel_requested:
            return
        if message.type == WSMsgType.ERROR:
            websocket_error = cast(object, message.data)
            raise ComfyUIError(
                f"ComfyUI WebSocket завершился с ошибкой: {websocket_error}"
            )
        if message.type != WSMsgType.TEXT:
            return

        try:
            event_value: object = cast(object, json.loads(cast(str, message.data)))
        except json.JSONDecodeError:
            return
        event = as_string_mapping(event_value)
        if event is None:
            return
        data = as_string_mapping(event.get("data"))
        if data is None or not self._event_matches(job, data):
            return

        event_type = event.get("type")
        if event_type == "execution_start":
            job.status = "running"
            job.current_message = "ComfyUI начал выполнять workflow."
            return
        if event_type == "executing":
            self._handle_executing(job, data)
            return
        if event_type == "progress":
            self._handle_progress(job, data)
            return
        if event_type == "execution_error":
            job.execution_finished = True
            details = (
                data.get("exception_message")
                or data.get("exception_type")
                or "Ошибка узла ComfyUI."
            )
            job.status = "error"
            job.error = stringify_error(details)
            job.current_message = job.error
            return
        if event_type == "execution_success":
            job.status = "running"
            job.current_message = (
                "ComfyUI завершил обработку; проверяю сохранённый видеофайл."
            )
            job.progress_percent = None
            job.progress_label = None

    async def _refresh_history(self, job: WorkbenchJob) -> None:
        if job.prompt_id is None or job.cancel_requested:
            return
        try:
            history = await self._comfy.history(job.prompt_id)
        except ComfyUIError:
            return
        execution_error = extract_execution_error(history, job.prompt_id)
        if execution_error is not None:
            job.execution_finished = True
            job.status = "error"
            job.error = execution_error
            job.current_message = execution_error
            return
        if job.mode == "open_h3":
            output_node_ids = [
                node_id
                for node_id, node in job.prompt.items()
                if node["class_type"] == "SaveVideo"
            ]
            if len(output_node_ids) != 1:
                job.execution_finished = True
                job.status = "error"
                job.error = "H3 workflow не имеет единственного узла SaveVideo."
                job.current_message = job.error
                return
            result = extract_video_result(
                history,
                job.prompt_id,
                output_node_ids[0],
            )
        elif job.mode == "context_loop":
            output_node_ids = [
                node_id
                for node_id, node in job.prompt.items()
                if node["class_type"] == "MiniMaxH3ChainAssemble"
            ]
            if len(output_node_ids) != 1:
                job.execution_finished = True
                job.status = "error"
                job.error = "Context Loop workflow не имеет единственного узла сборки."
                job.current_message = job.error
                return
            result = extract_context_loop_video_result(
                history,
                job.prompt_id,
                output_node_ids[0],
                self._settings.output_root,
            )
        else:
            output_node_id = {
                "pika": PIKA_SAVE_NODE_ID,
                "relayvsr": RELAYVSR_SAVE_NODE_ID,
                "interpolate": INTERPOLATION_SAVE_NODE_ID,
            }[job.mode]
            result = extract_video_result(history, job.prompt_id, output_node_id)
        if result is None:
            return
        job.result = result
        job.execution_finished = True
        job.status = "complete"
        job.current_message = "Видео сохранено ComfyUI и готово к просмотру."
        job.progress_percent = 100
        job.progress_label = "ComfyUI завершил сохранение результата."

    async def _refresh_queue_position(self, job: WorkbenchJob) -> None:
        if job.prompt_id is None:
            return
        try:
            queue = await self._comfy.queue()
        except ComfyUIError:
            return
        pending = queue.get("queue_pending")
        if not isinstance(pending, list):
            return
        for position, item in enumerate(cast(list[object], pending), start=1):
            if _queue_item_prompt_id(item) == job.prompt_id:
                job.status = "queued"
                job.current_message = f"В очереди ComfyUI: позиция {position}."
                return
        if job.status == "queued":
            job.status = "running"
            job.current_message = "ComfyUI выполняет задачу."

    def _handle_executing(self, job: WorkbenchJob, data: dict[str, object]) -> None:
        job.status = "running"
        node = data.get("node")
        job.current_node = node if isinstance(node, str) else None
        job.progress_percent = None
        job.progress_label = None
        if job.current_node is None:
            job.current_message = "Ожидаю сохранения результата ComfyUI."
            return
        job.current_message = _node_label(job.mode, job.current_node)

    def _handle_progress(self, job: WorkbenchJob, data: dict[str, object]) -> None:
        value = _finite_number(data.get("value"))
        maximum = _finite_number(data.get("max"))
        if value is None or maximum is None or maximum <= 0:
            return
        node = data.get("node")
        if isinstance(node, str):
            job.current_node = node
            job.current_message = _node_label(job.mode, node)
        job.status = "running"
        job.progress_percent = min(100, max(0, round(value / maximum * 100)))
        job.progress_label = "Прогресс текущего ComfyUI узла"

    def _event_matches(self, job: WorkbenchJob, data: dict[str, object]) -> bool:
        event_prompt_id = data.get("prompt_id")
        return not isinstance(event_prompt_id, str) or event_prompt_id == job.prompt_id

    def _get_uploaded_file(self, upload_id: str, expected_kind: str) -> UploadedFile:
        if self.upload_in_use(upload_id):
            raise JobRequestError("Файл уже используется другим ComfyUI job.")
        try:
            uploaded = self._uploads.get(upload_id)
        except ValueError as error:
            raise JobRequestError(str(error)) from error
        except KeyError as error:
            raise JobRequestError(str(error)) from error
        if uploaded.kind != expected_kind:
            raise JobRequestError(f"Ожидался файл типа {expected_kind}.")
        return uploaded

    async def _open_h3_preflight(
        self, route: str
    ) -> tuple[dict[str, object] | None, OpenH3Inspection | None, str | None]:
        _ = route_spec(route)
        if not self._settings.real_connection:
            return None, None, "REAL_CONNECTION отключён."
        if not is_loopback_comfy_url(self._settings.comfyui_url):
            return None, None, "H3 Regenerate принимает только loopback ComfyUI URL."
        if self._model_bundles is not None:
            bundle_id = route_bundle_id(route)
            blocked_reason = self._model_bundles.execution_blocked_reason(bundle_id)
            if blocked_reason is not None:
                return None, None, blocked_reason
            if not await self._model_bundles.bundle_ready(bundle_id):
                return None, None, f"Модели комплекта {bundle_id} не проверены."
        if not await self._comfy.health():
            return None, None, "ComfyUI недоступен."
        try:
            object_info = await self._comfy.object_info()
        except ComfyUIError:
            return None, None, "Не удалось получить схему узлов ComfyUI."
        try:
            inspection = inspect_open_h3_readiness(route, object_info)
        except OpenH3WorkflowError as error:
            return None, None, str(error)
        if inspection.missing_nodes:
            return (
                object_info,
                inspection,
                "Не установлены H3 узлы: " + ", ".join(inspection.missing_nodes) + ".",
            )
        if inspection.missing_models:
            return (
                object_info,
                inspection,
                "Не найдены точные H3 модели: "
                + ", ".join(inspection.missing_models)
                + ". Автоматическая подмена запрещена.",
            )
        if inspection.schema_issues:
            return (
                object_info,
                inspection,
                "Схема ComfyUI не совпадает с workflow: "
                + "; ".join(inspection.schema_issues),
            )
        return object_info, inspection, None

    async def _context_loop_preflight(
        self, workflow: ContextLoopWorkflow
    ) -> tuple[
        dict[str, object] | None,
        tuple[str, ...],
        tuple[str, ...],
        str | None,
    ]:
        if not self._settings.real_connection:
            return None, (), (), "REAL_CONNECTION отключён."
        if not await self._comfy.health():
            return None, (), (), "ComfyUI недоступен."
        try:
            object_info = await self._comfy.object_info()
        except ComfyUIError:
            return None, (), (), "Не удалось получить схему узлов ComfyUI."
        try:
            missing_nodes, missing_models = inspect_context_loop_readiness(
                workflow, object_info
            )
        except ContextLoopWorkflowError as error:
            return None, (), (), str(error)
        if missing_nodes:
            return (
                object_info,
                missing_nodes,
                missing_models,
                "Не установлены pinned Context Loop узлы: "
                + ", ".join(missing_nodes)
                + ".",
            )
        if missing_models:
            return (
                object_info,
                missing_nodes,
                missing_models,
                "Не найдены точные модели Context Loop: "
                + ", ".join(missing_models)
                + ". Автоматическая подмена запрещена.",
            )
        return object_info, (), (), None

    async def _require_ready(self, bundle_id: str) -> None:
        if not self._settings.real_connection:
            raise JobRequestError("REAL_CONNECTION отключён.")
        if self._model_bundles is not None:
            blocked_reason = self._model_bundles.execution_blocked_reason(bundle_id)
            if blocked_reason is not None:
                raise JobNotReadyError(blocked_reason)
            if not await self._model_bundles.bundle_ready(bundle_id):
                raise JobNotReadyError(f"Модели комплекта {bundle_id} не проверены.")
        elif not self._readiness.ready:
            raise JobNotReadyError(
                "Сначала дождись проверки моделей и готовности ComfyUI."
            )
        if not await self._comfy.health():
            raise JobNotReadyError("ComfyUI недоступен; workflow не отправлен.")
        await self._require_nodes(bundle_id)

    async def _require_nodes(self, bundle_id: str, extra: tuple[str, ...] = ()) -> None:
        if self._model_bundles is None:
            return
        required = (*self._model_bundles.required_nodes(bundle_id), *extra)
        if not required:
            return
        try:
            available = await self._comfy.node_classes()
        except ComfyUIError as error:
            raise JobNotReadyError(
                "Не удалось проверить установленные узлы ComfyUI; запуск заблокирован."
            ) from error
        missing = [name for name in required if name not in available]
        if missing:
            raise JobNotReadyError(
                "В ComfyUI не установлены узлы: " + ", ".join(missing) + "."
            )

    async def _require_gpu_idle(self) -> None:
        if any(
            job.process is not None and job.status not in TERMINAL_STATUSES
            for job in self._jobs.values()
        ):
            raise JobNotReadyError("GPU занят рендером Tela.")
        try:
            queue = await self._comfy.queue()
        except ComfyUIError as error:
            raise JobNotReadyError(
                "Не удалось проверить GPU-очередь; workflow не отправлен."
            ) from error
        for key in ("queue_running", "queue_pending"):
            value = queue.get(key)
            if not isinstance(value, list):
                raise JobNotReadyError(
                    "ComfyUI вернул неполную очередь; запуск безопасно заблокирован."
                )
            if value:
                raise JobNotReadyError("GPU занят текущей или внешней ComfyUI-задачей.")
        try:
            stats = await self._comfy.system_stats()
        except ComfyUIError as error:
            raise JobNotReadyError(
                "Не удалось проверить свободную VRAM; workflow не отправлен."
            ) from error
        free_vram = _reported_gpu_vram_free(stats)
        if free_vram is None:
            raise JobNotReadyError(
                "ComfyUI не сообщил свободную VRAM GPU; запуск безопасно заблокирован."
            )
        if free_vram <= 0:
            raise JobNotReadyError("Свободной VRAM нет; workflow не отправлен.")

    def _snapshot(self, job: WorkbenchJob) -> dict[str, object]:
        return {
            "id": job.id,
            "mode": job.mode,
            "modelBundleId": job.model_bundle_id,
            "status": job.status,
            "currentMessage": job.current_message,
            "progressPercent": job.progress_percent,
            "progressLabel": job.progress_label,
            "resultUrl": f"/api/jobs/{job.id}/output"
            if job.status == "complete"
            else None,
            "filename": job.output_filename,
            "error": job.error,
            "elapsedSeconds": round(job.elapsed_seconds(), 1),
        }

    def _cleanup_inputs(self, upload_ids: set[str], derived_paths: list[Path]) -> None:
        self._uploads.discard_many(upload_ids)
        for path in derived_paths:
            path.unlink(missing_ok=True)


def extract_execution_error(history: object, prompt_id: str) -> str | None:
    root = as_string_mapping(history)
    item = as_string_mapping(root.get(prompt_id)) if root else None
    status = as_string_mapping(item.get("status")) if item else None
    if status is None or status.get("status_str") != "error":
        return None
    messages = status.get("messages")
    if isinstance(messages, list):
        for message in cast(list[object], messages):
            if isinstance(message, list):
                parts = cast(list[object], message)
                if len(parts) == 2 and parts[0] == "execution_error":
                    details = as_string_mapping(parts[1])
                    if details is not None:
                        return stringify_error(details.get("exception_message"))
    return "ComfyUI сообщил об ошибке выполнения workflow."


def extract_video_result(
    history: object,
    prompt_id: str,
    output_node_id: str,
) -> ComfyVideoResult | None:
    history_map = as_string_mapping(history)
    if history_map is None:
        return None
    prompt_history = as_string_mapping(history_map.get(prompt_id))
    if prompt_history is None:
        return None
    outputs = as_string_mapping(prompt_history.get("outputs"))
    if outputs is None:
        return None

    output_node = outputs.get(output_node_id)
    for candidate in _walk_mappings(output_node):
        filename = candidate.get("filename")
        if not isinstance(filename, str):
            continue
        if not any(
            filename.lower().endswith(extension) for extension in VIDEO_EXTENSIONS
        ):
            continue
        subfolder = candidate.get("subfolder", "")
        folder_type = candidate.get("type", "output")
        if not isinstance(subfolder, str) or not isinstance(folder_type, str):
            continue
        if folder_type != "output":
            continue
        return ComfyVideoResult(filename, subfolder, folder_type)
    return None


def extract_context_loop_video_result(
    history: object,
    prompt_id: str,
    output_node_id: str,
    output_root: Path,
) -> ComfyVideoResult | None:
    history_map = as_string_mapping(history)
    if history_map is None:
        return None
    prompt_history = as_string_mapping(history_map.get(prompt_id))
    if prompt_history is None:
        return None
    outputs = as_string_mapping(prompt_history.get("outputs"))
    if outputs is None:
        return None
    try:
        resolved_root = output_root.resolve(strict=True)
    except OSError:
        return None
    output_node = outputs.get(output_node_id)
    # MiniMaxH3ChainAssemble reports the MP4 as a UI item: the file name and
    # its subfolder are separate fields, so neither string is a path alone.
    for item in _walk_mappings(output_node):
        filename = item.get("filename")
        subfolder = item.get("subfolder", "")
        if (
            isinstance(filename, str)
            and isinstance(subfolder, str)
            and item.get("type", "output") == "output"
        ):
            result = _confined_output_video(
                resolved_root / subfolder / filename, resolved_root
            )
            if result is not None:
                return result
    for value in _walk_strings(output_node):
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = resolved_root / candidate
        result = _confined_output_video(candidate, resolved_root)
        if result is not None:
            return result
    return None


def _confined_output_video(
    candidate: Path, resolved_root: Path
) -> ComfyVideoResult | None:
    """Returns the video only if it is an existing file inside the output root."""
    try:
        resolved = candidate.resolve(strict=True)
        relative = resolved.relative_to(resolved_root)
    except (OSError, ValueError):
        return None
    if not resolved.is_file() or relative.suffix.lower() not in VIDEO_EXTENSIONS:
        return None
    subfolder = "" if relative.parent == Path(".") else relative.parent.as_posix()
    return ComfyVideoResult(relative.name, subfolder, "output")


def _walk_strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        mapping = as_string_mapping(cast(object, value))
        if mapping is None:
            return []
        return [
            string for nested in mapping.values() for string in _walk_strings(nested)
        ]
    if isinstance(value, list):
        return [
            string
            for nested in cast(list[object], value)
            for string in _walk_strings(nested)
        ]
    return []


def _walk_mappings(value: object) -> list[dict[str, object]]:
    if isinstance(value, dict):
        mapping = as_string_mapping(cast(object, value))
        if mapping is None:
            return []
        nested = [
            candidate for item in mapping.values() for candidate in _walk_mappings(item)
        ]
        return [mapping, *nested]
    if isinstance(value, list):
        return [
            candidate
            for item in cast(list[object], value)
            for candidate in _walk_mappings(item)
        ]
    return []


def _reported_gpu_vram_free(stats: dict[str, object]) -> int | None:
    devices = stats.get("devices")
    if not isinstance(devices, list):
        return None
    free_values: list[int] = []
    for device_value in cast(list[object], devices):
        device = as_string_mapping(device_value)
        if device is None or device.get("type") not in {"cuda", "gpu"}:
            continue
        free_bytes = device.get("vram_free")
        if isinstance(free_bytes, int) and not isinstance(free_bytes, bool):
            free_values.append(free_bytes)
    return max(free_values, default=None)


def _queue_item_prompt_id(value: object) -> str | None:
    if not isinstance(value, list):
        return None
    values = cast(list[object], value)
    if len(values) < 2:
        return None
    prompt_id = values[1]
    return prompt_id if isinstance(prompt_id, str) else None


def _finite_number(value: object) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    number = float(value)
    return number if number == number and abs(number) != float("inf") else None


def _node_label(mode: JobMode, node_id: str) -> str:
    if mode == "pika":
        labels = {
            "1": "Загружаю diffusion model H3.",
            "2": "Загружаю H3 text encoder.",
            "3": "Загружаю H3 video VAE.",
            "4": "Загружаю H3 audio VAE.",
            "6": "Применяю LoRA Pika H3 Flex.",
            "7": "Кодирую H3 Ref2V prompt и references.",
            "12": "Генерирую видео и аудио MiniMax H3 Ref2V.",
            "13": "Декодирую кадры H3.",
            "14": "Декодирую звук H3.",
            "15": "Собираю выходное видео.",
            "16": "Сохраняю MP4.",
        }
    elif mode == "relayvsr":
        labels = {
            "1": "Читаю исходное видео.",
            "2": "Подготавливаю кадры и аудио.",
            "3": "Загружаю модель RelayVSR.",
            "4": "Загружаю Flash-декодер RelayVSR.",
            "5": "Готовлю опорные кадры RelayVSR.",
            "6": "Рисую опорные кадры RelayVSR.",
            "7": "Восстанавливаю все кадры Flash-декодером.",
            "8": "Собираю видео и сохраняю звук.",
            RELAYVSR_SAVE_NODE_ID: "Сохраняю MP4.",
        }
    else:
        labels = {}
    return labels.get(node_id, f"Выполняю ComfyUI node {node_id}.")


async def _stop_process(process: asyncio.subprocess.Process) -> None:
    """Stop the whole process group of a render and wait for it to exit."""
    if process.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
    try:
        _ = await asyncio.wait_for(process.wait(), TELA_STOP_SECONDS)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        _ = await process.wait()


def _normalize_job_id(job_id: str) -> str:
    try:
        return uuid.UUID(job_id).hex
    except ValueError as error:
        raise KeyError("Неверный идентификатор задачи.") from error


def _safe_error(error: Exception) -> str:
    message = str(error).strip()
    return (
        message[:1_000] if message else "ComfyUI job завершился с неизвестной ошибкой."
    )


def _queue_prompt_ids(entries: object) -> list[str]:
    if not isinstance(entries, list):
        return []
    ids: list[str] = []
    for entry in cast(list[object], entries):
        if isinstance(entry, list):
            parts = cast(list[object], entry)
            if len(parts) > 1 and isinstance(parts[1], str):
                ids.append(parts[1])
    return ids
