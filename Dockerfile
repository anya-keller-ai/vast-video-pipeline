# syntax=docker/dockerfile:1.10

# Builds the workbench frontend; the runtime image never contains Node.js.
FROM node:24-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f AS web-build
ARG PNPM_VERSION=11.9.0
RUN corepack enable && corepack prepare "pnpm@${PNPM_VERSION}" --activate
WORKDIR /src
COPY config ./config
COPY workflows ./workflows
COPY web/package.json web/pnpm-lock.yaml ./web/
RUN pnpm --dir web install --frozen-lockfile
COPY web ./web
RUN pnpm --dir web build \
    && test -f web/dist/index.html

FROM pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime@sha256:c16f4c749e2d9e96878875cdf6cc45cddda1d1a36fddd371dd6f2360f1b6e2a2

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ARG COMFYUI_COMMIT=5ba116a40f1944f64e2e4a8ace826656e6293bf4
ARG MULTIGPU_COMMIT=b51c99a525e9607e43545ee2a8b7694c74a4775a
ARG KJ_NODES_COMMIT=d3cfe21625e5170126ce06fbfcfe1d88108688c3
ARG H3_TURBO_COMMIT=4274783a23afcfdbea3b4876cb79effd6c510785
ARG FLOW_DENOISE_COMMIT=2748fb42a883dceefb7e667f8521e6a138d6817d
ARG SEEDVR2_COMMIT=4490bd1f482e026674543386bb2a4d176da245b9
ARG VIDEO_HELPER_COMMIT=4d907bee61e92c2e65af3bd6383a4e4d356126d1
ARG FLASHVSR_PLUS_COMMIT=23fef7c3bf91f0b748d2a7a6163963213ed0dce8
ARG H3_CONTEXT_LOOP_COMMIT=43afeffcc570beb5f7382593e79e4b211c7e02f6
ARG H3_MULTIREF_COMMIT=361624fb406b63eb6694442eac6c895fc1533a70
ARG LATENT_UPSCALER_COMMIT=f34cadb19f10fee7e36091b690cac39b4eb40573
ARG HUGGINGFACE_HUB_VERSION=1.32.0
ARG TRANSFORMERS_VERSION=5.24.1
ARG PYDANTIC_VERSION=2.12.5
ARG PYTHON_VERSION=3.12

ENV DEBIAN_FRONTEND=noninteractive \
    COMFYUI_ROOT=/opt/ComfyUI \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Package versions are resolved by the pinned base-image snapshot.
# hadolint ignore=DL3008
RUN apt-get update \
    && apt-get install --yes --no-install-recommends \
        bash \
        build-essential \
        ca-certificates \
        curl \
        ffmpeg \
        git \
        libfftw3-3 \
        libfftw3-dev \
        pkg-config \
    && rm -rf /var/lib/apt/lists/*

RUN /opt/conda/bin/conda install --yes "python=${PYTHON_VERSION}" \
    && /opt/conda/bin/conda clean --all --yes

RUN python -m pip install \
        --no-cache-dir \
        "huggingface_hub==${HUGGINGFACE_HUB_VERSION}" \
        "vapoursynth==80" \
        "vapoursynth-bm3d==10.1" \
        "vapoursynth-bestsource==22" \
        "sageattention==1.0.6"

# `local` is intentional because this function runs in Bash.
# hadolint ignore=SC3043
RUN set -eux; \
    clone_at() { \
        local repository="$1"; \
        local commit="$2"; \
        local destination="$3"; \
        git clone --filter=blob:none "$repository" "$destination"; \
        git -C "$destination" fetch --depth=1 origin "$commit"; \
        git -C "$destination" checkout --detach "$commit"; \
        git -C "$destination" config --unset core.sparseCheckout || true; \
        rm -rf "$destination/.git"; \
    }; \
    clone_at https://github.com/comfyanonymous/ComfyUI.git "$COMFYUI_COMMIT" /opt/ComfyUI; \
    clone_at https://github.com/pollockjj/ComfyUI-MultiGPU.git "$MULTIGPU_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-MultiGPU; \
    clone_at https://github.com/kijai/ComfyUI-KJNodes.git "$KJ_NODES_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-KJNodes; \
    clone_at https://github.com/Larryvrh/ComfyUI-MiniMax-H3-Turbo.git "$H3_TURBO_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-MiniMax-H3-Turbo; \
    clone_at https://github.com/AIMZ-GFX/ComfyUI-FlowDenoise.git "$FLOW_DENOISE_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-FlowDenoise; \
    clone_at https://github.com/numz/ComfyUI-SeedVR2_VideoUpscaler.git "$SEEDVR2_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-SeedVR2_VideoUpscaler; \
    clone_at https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git "$VIDEO_HELPER_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-VideoHelperSuite; \
    clone_at https://github.com/kkget/ComfyUI-FlashVSR_Plus.git "$FLASHVSR_PLUS_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-FlashVSR_Plus; \
    clone_at https://github.com/seitanism/ComfyUI-H3-Motion-Context-MultiRef.git "$H3_MULTIREF_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-H3-Motion-Context-MultiRef; \
    clone_at https://github.com/ethanfel/ComfyUI-MiniMaxH3-Context-Loop.git "$H3_CONTEXT_LOOP_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-MiniMaxH3-Context-Loop; \
    clone_at https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler.git "$LATENT_UPSCALER_COMMIT" /opt/ComfyUI/custom_nodes/Comfyui_Minimax_h3_latent_Upscaler

RUN python -m pip install --no-cache-dir \
        -r /opt/ComfyUI/requirements.txt \
        "transformers==${TRANSFORMERS_VERSION}" \
    && python -m pip install --no-cache-dir -r /opt/ComfyUI/custom_nodes/ComfyUI-KJNodes/requirements.txt \
    && python -m pip install --no-cache-dir -r /opt/ComfyUI/custom_nodes/ComfyUI-SeedVR2_VideoUpscaler/requirements.txt \
    && python -m pip install --no-cache-dir "pydantic==${PYDANTIC_VERSION}" \
    && python -m pip check

# FlashVSR+ asks to keep the CUDA torch that ComfyUI installed: pin the torch
# family and triton so this layer can never replace them.
RUN python -m pip freeze | grep -E '^(torch|torchvision|torchaudio|triton)==' > /tmp/torch-constraints.txt \
    && test -s /tmp/torch-constraints.txt \
    && python -m pip install --no-cache-dir -c /tmp/torch-constraints.txt \
        -r /opt/ComfyUI/custom_nodes/ComfyUI-FlashVSR_Plus/requirements.txt \
    && python -m pip check \
    && rm /tmp/torch-constraints.txt

COPY config /opt/vast/config
COPY scripts /opt/vast/scripts
COPY postprocess /opt/vast/postprocess
COPY postprocess/h3_staged_latent.py /opt/ComfyUI/custom_nodes/h3_staged_latent.py
COPY comfy_nodes/workbench_interpolate /opt/ComfyUI/custom_nodes/workbench_interpolate
COPY comfy_nodes/workbench_h3 /opt/ComfyUI/custom_nodes/workbench_h3
COPY workflows /opt/vast/workflows
COPY web/backend /opt/vast/web/backend
COPY --from=web-build /src/web/dist /opt/vast/web/dist
COPY README.md /opt/vast/README.md
COPY CONTEXT.md /opt/vast/CONTEXT.md

RUN chmod +x /opt/vast/scripts/*.sh \
    && mkdir -p /workspace/ComfyUI/models /workspace/ComfyUI/input /workspace/ComfyUI/output /workspace/ComfyUI/temp \
    && rm -rf /opt/ComfyUI/models \
    && ln -s /workspace/ComfyUI/models /opt/ComfyUI/models \
    && python -m compileall -q /opt/vast/postprocess /opt/ComfyUI/custom_nodes/workbench_interpolate /opt/ComfyUI/custom_nodes/workbench_h3 /opt/vast/web/backend \
    && python -c "import aiohttp, sys; major, minor = (int(part) for part in aiohttp.__version__.split('.')[:2]); sys.exit(0 if (major, minor) >= (3, 12) and major < 4 else 'aiohttp 3.12+ (<4) is required, found ' + aiohttp.__version__)" \
    && PYTHONPATH=/opt/vast python -c "import web.backend.application" \
    && test -f /opt/vast/web/dist/index.html

EXPOSE 8188
WORKDIR /opt/ComfyUI
ENTRYPOINT ["/opt/vast/scripts/start.sh"]
