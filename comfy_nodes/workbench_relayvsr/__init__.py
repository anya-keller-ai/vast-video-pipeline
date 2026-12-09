"""ComfyUI output node that streams RelayFlash-decoded frames to H.264."""

from __future__ import annotations

import logging
import os
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import override

import comfy.model_prefetch
import comfy.utils
import folder_paths
import torch
import torch.nn.functional as F
from comfy import model_management
from comfy.ldm.wan.model_vsr import RelayFlash, relay_keyframes
from comfy.sd import VAE
from comfy_api.latest import ComfyExtension, io, ui
from workbench_video import build_h264_command, encode_frames, probe_video

from .plan import relay_decode_windows

log = logging.getLogger(__name__)


def _ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if path is None:
        raise RuntimeError("ffmpeg не найден на сервере.")
    return path


class WorkbenchRelayVSRStream(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="WorkbenchRelayVSRStream",
            display_name="Workbench: Stream RelayVSR to MP4",
            category="video/RelayVSR",
            description=(
                "Decodes RelayFlash one frame at a time and pipes RGB frames to H.264."
            ),
            inputs=[
                io.Vae.Input("vae"),
                io.Latent.Input("samples"),
                io.Image.Input("images"),
                io.String.Input("source_video"),
                io.Float.Input("detail", default=1.0, min=0.0, max=2.0, step=0.01),
                io.String.Input("filename_prefix", default="video/relayvsr"),
                io.Int.Input("crf", default=18, min=0, max=40),
            ],
            outputs=[],
            is_output_node=True,
        )

    @classmethod
    def execute(
        cls,
        vae: VAE,
        samples: dict[str, object],
        images: torch.Tensor,
        source_video: str,
        detail: float,
        filename_prefix: str,
        crf: int,
    ) -> io.NodeOutput:
        latent = samples.get("samples")
        if not isinstance(latent, torch.Tensor) or latent.ndim != 5:
            raise ValueError("RelayVSR требует пятимерный video latent tensor.")
        if latent.shape[0] != 1:
            raise ValueError("RelayVSR stream поддерживает один video batch.")
        if images.ndim != 4 or images.shape[0] <= 0:
            raise ValueError("RelayVSR требует непустой batch исходных кадров.")

        decoder = vae.first_stage_model
        if not isinstance(decoder, RelayFlash):
            raise TypeError("Для RelayVSR нужен штатный RelayFlash VAE decoder.")

        source = folder_paths.get_annotated_filepath(source_video)
        info = probe_video(source)
        frame_count = images.shape[0]
        if (images.shape[1], images.shape[2]) != (info.height, info.width):
            raise ValueError("Размер исходных кадров не совпадает с видеофайлом.")
        output_shape = decoder.decode_output_shape(
            latent.shape, lq_images=images, detail=detail
        )
        output_height, output_width = output_shape[-2:]
        keyframes = relay_keyframes(frame_count)
        windows = tuple(relay_decode_windows(keyframes))
        output_frames = sum(
            window.last_frame - window.first_output_frame + 1 for window in windows
        )
        if output_frames != frame_count:
            raise RuntimeError(
                f"RelayVSR frame plan produced {output_frames}, expected {frame_count}."
            )

        folder, name, counter, subfolder, _ = folder_paths.get_save_image_path(
            filename_prefix,
            folder_paths.get_output_directory(),
            output_width,
            output_height,
        )
        os.makedirs(folder, exist_ok=True)
        output_name = f"{name}_{counter:05}_.mp4"
        target = Path(folder) / output_name
        command = build_h264_command(
            _ffmpeg(),
            source,
            str(target),
            info,
            output_width,
            output_height,
            crf,
        )
        progress = comfy.utils.ProgressBar(frame_count)

        def decoded_frames() -> Iterator[bytes]:
            with (
                torch.inference_mode(),
                model_management.cuda_device_context(vae.device),
            ):
                memory_required = vae.memory_used_decode(latent.shape, vae.vae_dtype)
                with comfy.model_prefetch.pause_malloc_graph():
                    model_management.load_models_gpu(
                        [vae.patcher],
                        memory_required=memory_required,
                        force_full_load=vae.disable_offload,
                    )

                model_latent = latent.to(device=vae.device, dtype=vae.vae_dtype)
                device = model_latent.device
                latent_height, latent_width = model_latent.shape[-2:]
                freqs = decoder.grid_rope(0, latent_height, latent_width, device)
                freqs_past = decoder.grid_rope(-1, latent_height, latent_width, device)
                condition_start = decoder.prepare_condition(
                    model_latent[:, :, 0], freqs
                )
                batch_size = model_latent.shape[0]
                depth = len(decoder.backbone.blocks)
                for window in windows:
                    model_management.throw_exception_if_processing_interrupted()
                    end_index = min(window.index + 1, len(keyframes) - 1)
                    condition_end = decoder.prepare_condition(
                        model_latent[:, :, end_index], freqs
                    )
                    condition = list(zip(condition_start, condition_end, strict=True))
                    history = [None] * depth
                    lr_window = (
                        images[window.first_frame : window.last_frame + 1]
                        .to(device=device)[..., :3]
                        .movedim(-1, 1)
                        .mul(2.0)
                        .sub(1.0)
                    )
                    padded_height = latent_height * decoder.latent_stride
                    padded_width = latent_width * decoder.latent_stride
                    lr_window = F.pad(
                        lr_window,
                        (
                            0,
                            padded_width - info.width,
                            0,
                            padded_height - info.height,
                        ),
                        mode="replicate",
                    )
                    for frame_index in range(window.first_frame, window.last_frame + 1):
                        model_management.throw_exception_if_processing_interrupted()
                        local_index = frame_index - window.first_frame
                        decoded, history = decoder.decode_frame(
                            lr_window[local_index : local_index + 1].expand(
                                batch_size, -1, -1, -1
                            ),
                            model_latent.dtype,
                            freqs,
                            freqs_past,
                            condition,
                            history,
                            detail,
                        )
                        if frame_index >= window.first_output_frame:
                            frame = (
                                decoded[0, :, :output_height, :output_width]
                                .add_(1.0)
                                .div_(2.0)
                                .clamp_(0.0, 1.0)
                                .mul_(255.0)
                                .round_()
                                .to(device="cpu", dtype=torch.uint8)
                                .permute(1, 2, 0)
                                .contiguous()
                            )
                            frame_bytes = frame.numpy().tobytes()
                            del decoded, frame
                            progress.update(1)
                            yield frame_bytes
                    condition_start = condition_end

        expected_frame_bytes = output_width * output_height * 3
        written = encode_frames(
            decoded_frames(),
            command,
            target,
            expected_frames=frame_count,
            frame_bytes=expected_frame_bytes,
        )
        if written != frame_count:
            raise RuntimeError(
                f"Записано {written} кадров RelayVSR вместо {frame_count}."
            )
        log.info("RelayVSR streaming finished: %d frames -> %s", written, target)
        return io.NodeOutput(
            ui=ui.PreviewVideo(
                [ui.SavedResult(output_name, subfolder, io.FolderType.output)]
            )
        )


class WorkbenchRelayVSRExtension(ComfyExtension):
    @override
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return [WorkbenchRelayVSRStream]


async def comfy_entrypoint() -> WorkbenchRelayVSRExtension:
    return WorkbenchRelayVSRExtension()
