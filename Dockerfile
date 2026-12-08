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

ARG COMFYUI_COMMIT=8c0b9b2e2c908dc4c708eae46b65b08ee90a9d6a
ARG MULTIGPU_COMMIT=b51c99a525e9607e43545ee2a8b7694c74a4775a
ARG KJ_NODES_COMMIT=d3cfe21625e5170126ce06fbfcfe1d88108688c3
ARG VIDEO_HELPER_COMMIT=4d907bee61e92c2e65af3bd6383a4e4d356126d1
ARG LATENT_UPSCALER_COMMIT=f34cadb19f10fee7e36091b690cac39b4eb40573
ARG WAS_NODE_SUITE_COMMIT=44aec45c569849f6cb0415e143ecbdc4a19b16ec
ARG FACEREFINE_COMMIT=d8521d14fe0d721d80cd9417fff5a559cbc21aba
ARG IMPACT_PACK_COMMIT=ae36fec6354d32a4d609e7b4c632646f0104ca2b
ARG ONNXRUNTIME_VERSION=1.20.1
ARG OPEN_H3_REGENERATE_COMMIT=46ff77854417ed6d6f99d10ee4430faa7e9e72bf
ARG OPEN_H3_IC_COMMIT=a85bd9664a752637c5ec88bf4b1930b4688fc251
ARG TELA_VERSION=v0.5.8
ARG TELA_SHA256=ab84b6710b3d9aa44eea64bbae48359defa85a2e14bf0a6ed428a0d4b47b66b1
ARG HUGGINGFACE_HUB_VERSION=1.32.0
ARG TRANSFORMERS_VERSION=5.24.1
ARG PYDANTIC_VERSION=2.12.5
ARG PYTHON_VERSION=3.12

ENV DEBIAN_FRONTEND=noninteractive \
    COMFYUI_ROOT=/opt/ComfyUI \
    TELA_BIN=/opt/tela/bin/tela \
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
        pkg-config \
    && rm -rf /var/lib/apt/lists/*

RUN /opt/conda/bin/conda install --yes "python=${PYTHON_VERSION}" \
    && /opt/conda/bin/conda clean --all --yes

RUN python -m pip install \
        --no-cache-dir \
        "huggingface_hub==${HUGGINGFACE_HUB_VERSION}" \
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
    clone_at https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git "$VIDEO_HELPER_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-VideoHelperSuite; \
    clone_at https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler.git "$LATENT_UPSCALER_COMMIT" /opt/ComfyUI/custom_nodes/Comfyui_Minimax_h3_latent_Upscaler; \
    clone_at https://github.com/WASasquatch/was-node-suite-comfyui.git "$WAS_NODE_SUITE_COMMIT" /opt/ComfyUI/custom_nodes/was-node-suite-comfyui; \
    clone_at https://github.com/rdh9616/ComfyUI-Open-H3-Regenerate.git "$OPEN_H3_REGENERATE_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-Open-H3-Regenerate; \
    clone_at https://github.com/slmonker/ComfyUI-OpenH3Regenerate2KIC.git "$OPEN_H3_IC_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-OpenH3Regenerate2KIC; \
    clone_at https://github.com/Carasibana/ComfyUI-H3-FaceRefine.git "$FACEREFINE_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-H3-FaceRefine; \
    clone_at https://github.com/ltdrdata/ComfyUI-Impact-Pack.git "$IMPACT_PACK_COMMIT" /opt/ComfyUI/custom_nodes/ComfyUI-Impact-Pack

RUN python -m pip install --no-cache-dir \
        -r /opt/ComfyUI/requirements.txt \
        "transformers==${TRANSFORMERS_VERSION}" \
    && python -m pip install --no-cache-dir -r /opt/ComfyUI/custom_nodes/ComfyUI-KJNodes/requirements.txt \
    && python -m pip install --no-cache-dir -r /opt/ComfyUI/custom_nodes/ComfyUI-H3-FaceRefine/requirements.txt "onnxruntime==${ONNXRUNTIME_VERSION}" \
    && python -m pip install --no-cache-dir -r /opt/ComfyUI/custom_nodes/ComfyUI-Impact-Pack/requirements.txt \
    && python -m pip install --no-cache-dir "pydantic==${PYDANTIC_VERSION}" \
    && python -m pip check

# Tela (BUSL-1.1) renders Pika on request; pinned release archive with a checked digest.
RUN curl --fail --location --retry 3 --output /tmp/tela.tar.gz \
        "https://github.com/sfumato-ai/tela/releases/download/${TELA_VERSION}/tela-linux-x86_64-cu134.tar.gz" \
    && echo "${TELA_SHA256}  /tmp/tela.tar.gz" | sha256sum --check - \
    && mkdir -p /opt/tela \
    && tar -xzf /tmp/tela.tar.gz -C /opt/tela \
    && rm /tmp/tela.tar.gz \
    && test -x /opt/tela/bin/tela

COPY config /opt/vast/config
COPY scripts /opt/vast/scripts
COPY comfy_nodes/workbench_interpolate /opt/ComfyUI/custom_nodes/workbench_interpolate
COPY comfy_nodes/viggle_remake /opt/ComfyUI/custom_nodes/ComfyUI-Viggle-Remake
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
    && python -m compileall -q /opt/ComfyUI/custom_nodes/workbench_interpolate /opt/ComfyUI/custom_nodes/workbench_h3 /opt/vast/web/backend \
    && python -c "import aiohttp, sys; major, minor = (int(part) for part in aiohttp.__version__.split('.')[:2]); sys.exit(0 if (major, minor) >= (3, 12) and major < 4 else 'aiohttp 3.12+ (<4) is required, found ' + aiohttp.__version__)" \
    && PYTHONPATH=/opt/vast python -c "import web.backend.application" \
    && test -f /opt/vast/web/dist/index.html

EXPOSE 8188
WORKDIR /opt/ComfyUI
ENTRYPOINT ["/opt/vast/scripts/start.sh"]
