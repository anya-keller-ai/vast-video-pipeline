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
ARG ONNXRUNTIME_VERSION=1.20.1
ARG TELA_VERSION=v0.5.8
ARG TELA_SHA256=ab84b6710b3d9aa44eea64bbae48359defa85a2e14bf0a6ed428a0d4b47b66b1
ARG HUGGINGFACE_HUB_VERSION=1.32.0
ARG TRANSFORMERS_VERSION=5.24.1
ARG PYDANTIC_VERSION=2.12.5
ARG PYTHON_VERSION=3.12

ENV DEBIAN_FRONTEND=noninteractive \
    COMFYUI_ROOT=/opt/ComfyUI \
    PYTHONPATH=/opt/ComfyUI:/opt/ComfyUI/custom_nodes \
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
    clone_at https://github.com/comfyanonymous/ComfyUI.git "$COMFYUI_COMMIT" /opt/ComfyUI

# Pinned custom nodes are vendored under comfy_nodes/vendor (see VENDOR.md in each folder).
COPY comfy_nodes/vendor/ComfyUI-MultiGPU /opt/ComfyUI/custom_nodes/ComfyUI-MultiGPU
COPY comfy_nodes/vendor/ComfyUI-KJNodes /opt/ComfyUI/custom_nodes/ComfyUI-KJNodes
COPY comfy_nodes/vendor/ComfyUI-VideoHelperSuite /opt/ComfyUI/custom_nodes/ComfyUI-VideoHelperSuite
COPY comfy_nodes/vendor/Comfyui_Minimax_h3_latent_Upscaler /opt/ComfyUI/custom_nodes/Comfyui_Minimax_h3_latent_Upscaler
COPY comfy_nodes/vendor/was-node-suite-comfyui /opt/ComfyUI/custom_nodes/was-node-suite-comfyui
COPY comfy_nodes/vendor/ComfyUI-Open-H3-Regenerate /opt/ComfyUI/custom_nodes/ComfyUI-Open-H3-Regenerate
COPY comfy_nodes/vendor/ComfyUI-OpenH3Regenerate2KIC /opt/ComfyUI/custom_nodes/ComfyUI-OpenH3Regenerate2KIC
COPY comfy_nodes/vendor/ComfyUI-H3-FaceRefine /opt/ComfyUI/custom_nodes/ComfyUI-H3-FaceRefine
COPY comfy_nodes/vendor/ComfyUI-Impact-Pack /opt/ComfyUI/custom_nodes/ComfyUI-Impact-Pack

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
COPY comfy_nodes/workbench_relayvsr /opt/ComfyUI/custom_nodes/workbench_relayvsr
COPY comfy_nodes/workbench_video /opt/ComfyUI/workbench_video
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
    && python -m compileall -q /opt/ComfyUI/custom_nodes/workbench_interpolate /opt/ComfyUI/custom_nodes/workbench_relayvsr /opt/ComfyUI/workbench_video /opt/ComfyUI/custom_nodes/workbench_h3 /opt/vast/web/backend \
    && PYTHONPATH=/opt/ComfyUI:/opt/ComfyUI/custom_nodes python -c "import sys; sys.argv = ['python', '--cpu']; import comfy.options; comfy.options.enable_args_parsing(); import asyncio, workbench_relayvsr; extension = asyncio.run(workbench_relayvsr.comfy_entrypoint()); nodes = asyncio.run(extension.get_node_list()); assert [node.__name__ for node in nodes] == ['WorkbenchRelayVSRStream']; nodes[0].define_schema()" \
    && python -c "import aiohttp, sys; major, minor = (int(part) for part in aiohttp.__version__.split('.')[:2]); sys.exit(0 if (major, minor) >= (3, 12) and major < 4 else 'aiohttp 3.12+ (<4) is required, found ' + aiohttp.__version__)" \
    && PYTHONPATH=/opt/vast python -c "import web.backend.application" \
    && test -f /opt/vast/web/dist/index.html

EXPOSE 8188
WORKDIR /opt/ComfyUI
ENTRYPOINT ["/opt/vast/scripts/start.sh"]
