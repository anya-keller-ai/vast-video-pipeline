from __future__ import annotations

import json
import math
import secrets
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Literal, cast

from ...platform.comfy import ComfyPrompt, JsonValue, WorkflowNode
from ...platform.config import WORKFLOWS_ROOT

ContextLoopWorkflow = Literal["masked_video_inpaint", "ref2v_masked_video_inpaint"]

WORKFLOW_FILES: dict[ContextLoopWorkflow, str] = {
    "masked_video_inpaint": "Masked Video Inpaint - MiniMax H3 0.6.json",
    "ref2v_masked_video_inpaint": "Ref2V Masked Video Inpaint - MiniMax H3 0.6.json",
}
WORKBENCH_ADDED_NODE_CLASSES = ("ImageToMask",)
H3_VIDEO_FPS = 24.0
H3_CONTEXT_FRAMES = 39
H3_MIN_MASKED_FRAMES = 175
H3_MAX_MASKED_FRAMES = 362
H3_FRAME_GRID_OFFSET = 5
H3_FRAME_GRID_STEP = 17
H3_STEPS = 20
H3_WIDTH = 960
H3_HEIGHT = 544
MAX_PROMPT_CHARACTERS = 8_000
UI_ONLY_NODE_TYPES = frozenset({"Note"})


class ContextLoopWorkflowError(ValueError):
    pass


class ContextLoopReadinessError(Exception):
    pass


def load_context_loop_workflow(workflow: ContextLoopWorkflow) -> dict[str, object]:
    filename = WORKFLOW_FILES[workflow]
    path = WORKFLOWS_ROOT / "context-loop" / filename
    try:
        value = cast(object, json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as error:
        raise ContextLoopWorkflowError(
            f"Не удалось прочитать pinned Context Loop workflow: {filename}."
        ) from error
    mapping = _as_mapping(value)
    if mapping is None:
        raise ContextLoopWorkflowError(
            "Context Loop workflow должен быть JSON-объектом."
        )
    return mapping


def workflow_node_classes(workflow: ContextLoopWorkflow) -> tuple[str, ...]:
    graph = load_context_loop_workflow(workflow)
    nodes = _as_list(graph.get("nodes"))
    if nodes is None:
        raise ContextLoopWorkflowError("В pinned workflow отсутствует список узлов.")
    classes: set[str] = set(WORKBENCH_ADDED_NODE_CLASSES)
    for value in nodes:
        node = _as_mapping(value)
        if node is None:
            raise ContextLoopWorkflowError(
                "В pinned workflow найден некорректный узел."
            )
        node_type = node.get("type")
        mode = node.get("mode", 0)
        if not isinstance(node_type, str):
            raise ContextLoopWorkflowError("У узла pinned workflow нет типа.")
        if node_type in UI_ONLY_NODE_TYPES or mode in (2, 4):
            continue
        classes.add(node_type)
    return tuple(sorted(classes))


def context_loop_output_node_id(workflow: ContextLoopWorkflow) -> str:
    graph = load_context_loop_workflow(workflow)
    nodes = _as_list(graph.get("nodes"))
    if nodes is None:
        raise ContextLoopWorkflowError("В pinned workflow отсутствует список узлов.")
    node_ids: list[str] = []
    for value in nodes:
        node = _as_mapping(value)
        if node is None:
            continue
        if node.get("type") == "MiniMaxH3ChainAssemble" and node.get("mode", 0) not in (
            2,
            4,
        ):
            node_id = node.get("id")
            if isinstance(node_id, (int, str)) and not isinstance(node_id, bool):
                node_ids.append(str(node_id))
    if len(node_ids) != 1:
        raise ContextLoopWorkflowError(
            "Pinned workflow должен содержать один активный узел сборки результата."
        )
    return node_ids[0]


def required_model_files(workflow: ContextLoopWorkflow) -> dict[str, tuple[str, str]]:
    graph = load_context_loop_workflow(workflow)
    nodes = _as_list(graph.get("nodes"))
    if nodes is None:
        raise ContextLoopWorkflowError("В pinned workflow отсутствует список узлов.")
    expected: dict[str, tuple[str, str]] = {}
    fields = {
        "UNETLoader": "unet_name",
        "CLIPLoader": "clip_name",
        "VAELoader": "vae_name",
    }
    for value in nodes:
        node = _as_mapping(value)
        if node is None:
            continue
        node_type = node.get("type")
        if not isinstance(node_type, str) or node_type not in fields:
            continue
        values = _as_list(node.get("widgets_values"))
        if not values or not isinstance(values[0], str):
            raise ContextLoopWorkflowError(
                f"Не удалось определить имя модели в узле {node_type}."
            )
        field = fields[node_type]
        filename = values[0]
        if node_type == "VAELoader":
            expected[f"{node_type}:{node.get('id')}:{field}"] = (field, filename)
        else:
            expected[node_type] = (field, filename)
    if not {"UNETLoader", "CLIPLoader"}.issubset(expected):
        raise ContextLoopWorkflowError("В workflow не найдены загрузчики H3-моделей.")
    if len([key for key in expected if key.startswith("VAELoader:")]) != 2:
        raise ContextLoopWorkflowError("В workflow должны быть два H3 VAE.")
    return expected


def inspect_context_loop_readiness(
    workflow: ContextLoopWorkflow,
    object_info: Mapping[str, object],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    missing_nodes = tuple(
        node_type
        for node_type in workflow_node_classes(workflow)
        if node_type not in object_info
    )
    missing_models: list[str] = []
    for node_type, (input_name, filename) in required_model_files(workflow).items():
        node_class = "VAELoader" if node_type.startswith("VAELoader:") else node_type
        node_info = _as_mapping(object_info.get(node_class))
        if node_info is None or not _has_model_choice(node_info, input_name, filename):
            missing_models.append(filename)
    return missing_nodes, tuple(missing_models)


def ui_workflow_to_prompt(
    workflow: Mapping[str, object], object_info: Mapping[str, object]
) -> ComfyPrompt:
    nodes = _as_list(workflow.get("nodes"))
    links = _as_list(workflow.get("links"))
    if nodes is None or links is None:
        raise ContextLoopWorkflowError(
            "Pinned workflow должен содержать nodes и links."
        )
    link_sources = _link_sources(links)
    prompt: ComfyPrompt = {}
    for value in nodes:
        node = _as_mapping(value)
        if node is None:
            raise ContextLoopWorkflowError(
                "В pinned workflow найден некорректный узел."
            )
        raw_id, node_type, mode = node.get("id"), node.get("type"), node.get("mode", 0)
        if (
            not isinstance(raw_id, (int, str))
            or isinstance(raw_id, bool)
            or not isinstance(node_type, str)
        ):
            raise ContextLoopWorkflowError(
                "Узел pinned workflow имеет неверный id или type."
            )
        if mode in (2, 4) or node_type in UI_ONLY_NODE_TYPES:
            continue
        node_info = _as_mapping(object_info.get(node_type))
        if node_info is None:
            raise ContextLoopWorkflowError(f"В ComfyUI отсутствует узел {node_type}.")
        node_id = str(raw_id)
        inputs = _widget_inputs(node, node_info)
        for socket in _as_list(node.get("inputs")) or []:
            socket_data = _as_mapping(socket)
            if socket_data is None:
                raise ContextLoopWorkflowError(
                    f"Узел {node_type} содержит некорректный вход."
                )
            link_id = socket_data.get("link")
            name = socket_data.get("name")
            if link_id is None:
                continue
            if not isinstance(name, str) or not isinstance(link_id, int):
                raise ContextLoopWorkflowError(
                    f"Узел {node_type} содержит некорректную связь."
                )
            source = link_sources.get(link_id)
            if source is None:
                raise ContextLoopWorkflowError(
                    f"Связь {link_id} в узле {node_type} не найдена."
                )
            inputs[name] = cast(JsonValue, [source[0], source[1]])
        prompt[node_id] = {"class_type": node_type, "inputs": inputs}
    for node in prompt.values():
        for name, value in tuple(node["inputs"].items()):
            if (
                isinstance(value, list)
                and len(value) == 2
                and isinstance(value[0], str)
                and value[0] not in prompt
            ):
                del node["inputs"][name]
    return prompt


def build_context_loop_prompt(
    workflow: ContextLoopWorkflow,
    object_info: Mapping[str, object],
    source_filename: str,
    mask_filename: str,
    prompt_text: str,
    source_fps: float,
    canonical_frames: int,
    run_name: str,
    reference_filename: str | None = None,
    seed: int | None = None,
    frame_width: int | None = None,
    frame_height: int | None = None,
) -> ComfyPrompt:
    normalized_prompt = prompt_text.strip()
    if not normalized_prompt:
        raise ContextLoopWorkflowError("Для Context Loop нужен непустой промт.")
    if len(normalized_prompt) > MAX_PROMPT_CHARACTERS:
        raise ContextLoopWorkflowError(
            f"Промт Context Loop не должен превышать {MAX_PROMPT_CHARACTERS} символов."
        )
    if not math.isfinite(source_fps) or source_fps <= 0:
        raise ContextLoopWorkflowError("FPS исходного видео должен быть положительным.")
    if not run_name or not run_name.replace("_", "").isalnum():
        raise ContextLoopWorkflowError("Некорректное имя Context Loop run.")
    if workflow == "ref2v_masked_video_inpaint" and reference_filename is None:
        raise ContextLoopWorkflowError("Для Ref2V загрузите изображение-референс.")
    if workflow == "masked_video_inpaint" and reference_filename is not None:
        raise ContextLoopWorkflowError(
            "Изображение-референс доступно только в режиме Ref2V."
        )

    scene_lengths = context_loop_scene_lengths(canonical_frames)
    ui_workflow = load_context_loop_workflow(workflow)
    graph = ui_workflow_to_prompt(ui_workflow, object_info)
    output_node_id = context_loop_output_node_id(workflow)
    output_node = graph.get(output_node_id)
    if output_node is None or output_node["class_type"] != "MiniMaxH3ChainAssemble":
        raise ContextLoopWorkflowError(
            "В API workflow отсутствует узел сборки результата."
        )
    source_loader_id = _single_node_id(graph, "LoadVideo")
    source_components_id = _single_node_id(graph, "GetVideoComponents")
    mask_loader_id = _single_node_id(graph, "LoadImageMask")
    plan_id = _single_node_id(graph, "MiniMaxH3ChainPlanModern")
    mask_slice_id = _single_node_id(graph, "MiniMaxH3ContexLoopMaskSlice")
    source_loader = graph[source_loader_id]
    source_loader_inputs = source_loader["inputs"]
    upload_input = _video_upload_input_name(object_info, "LoadVideo")
    if upload_input not in source_loader_inputs:
        raise ContextLoopWorkflowError("Узел LoadVideo не содержит файловый вход.")
    source_loader_inputs[upload_input] = source_filename
    source_components = graph[source_components_id]
    if source_components["class_type"] != "GetVideoComponents":
        raise ContextLoopWorkflowError("Некорректный узел GetVideoComponents.")

    next_id = (
        max((int(node_id) for node_id in graph if node_id.isdecimal()), default=0) + 1
    )
    mask_loader_node_id = str(next_id)
    mask_components_node_id = str(next_id + 1)
    mask_loader: WorkflowNode = {
        "class_type": source_loader["class_type"],
        "inputs": dict(source_loader_inputs),
    }
    mask_loader["inputs"][upload_input] = mask_filename
    mask_components: WorkflowNode = {
        "class_type": "GetVideoComponents",
        "inputs": {"video": cast(JsonValue, [mask_loader_node_id, 0])},
    }
    original_mask_node = graph[mask_loader_id]
    channel = original_mask_node["inputs"].get("channel", "red")
    graph[mask_loader_id] = {
        "class_type": "ImageToMask",
        "inputs": {
            "image": cast(JsonValue, [mask_components_node_id, 0]),
            "channel": channel,
        },
    }
    graph[mask_loader_node_id] = mask_loader
    graph[mask_components_node_id] = mask_components
    graph[mask_slice_id]["inputs"]["source_fps"] = source_fps

    if workflow == "ref2v_masked_video_inpaint":
        reference_loader_id = _single_node_id(graph, "LoadImage")
        graph[reference_loader_id]["inputs"]["image"] = cast(str, reference_filename)

    plan_json = _make_plan_json(
        normalized_prompt,
        scene_lengths,
        seed,
        workflow == "ref2v_masked_video_inpaint",
    )
    plan_node = graph[plan_id]
    plan_node["inputs"]["plan_json"] = plan_json
    plan_node["inputs"]["run_name"] = run_name
    plan_node["inputs"]["generation_fingerprint"] = (
        f"context-loop-workbench-v1:{workflow}:mask-video"
    )
    for node in graph.values():
        if node["class_type"] == "MiniMaxH3ChainAssemble":
            node["inputs"]["run_name"] = run_name
    _disable_interactive_review(graph)
    if frame_width is not None and frame_height is not None:
        _apply_frame_size(graph, frame_width, frame_height)
    return graph


PLAN_NODE_CLASSES = frozenset({"MiniMaxH3ChainPlanModern", "MiniMaxH3ChainPlanStudio"})
H3_GRID_MULTIPLE = 32


def _apply_frame_size(
    graph: Mapping[str, WorkflowNode], width: int, height: int
) -> None:
    for value, label in ((width, "ширина"), (height, "высота")):
        if value <= 0 or value % H3_GRID_MULTIPLE != 0:
            raise ContextLoopWorkflowError(
                f"Размер кадра Context Loop ({label} {value}) должен быть "
                f"положительным и кратным {H3_GRID_MULTIPLE}."
            )
    for node in graph.values():
        if node["class_type"] in PLAN_NODE_CLASSES:
            node["inputs"]["width"] = width
            node["inputs"]["height"] = height


def _disable_interactive_review(graph: Mapping[str, WorkflowNode]) -> None:
    for node in graph.values():
        if node["class_type"] == "MiniMaxH3ChainReview":
            node["inputs"]["enabled"] = False


def context_loop_scene_lengths(canonical_frames: int) -> tuple[int, ...]:
    if canonical_frames < H3_MIN_MASKED_FRAMES:
        raise ContextLoopWorkflowError(
            f"Context Loop требует не менее {H3_MIN_MASKED_FRAMES} кадров "
            "после приведения к 24 fps."
        )
    remainder = canonical_frames - H3_FRAME_GRID_OFFSET
    if remainder % H3_FRAME_GRID_STEP != 0:
        raise ContextLoopWorkflowError(
            "Длина ролика после приведения к 24 fps должна соответствовать "
            "сетке H3 17k+5 кадров; подготовь видео и mask-video одной длины."
        )
    total_units = remainder // H3_FRAME_GRID_STEP
    first_units = H3_MIN_MASKED_FRAMES // H3_FRAME_GRID_STEP
    if total_units < first_units:
        raise ContextLoopWorkflowError("Длина ролика короче минимального окна H3.")

    extra_units = total_units - first_units
    if extra_units == 0:
        return (H3_MIN_MASKED_FRAMES,)
    if extra_units < 8:
        max_units = (H3_MAX_MASKED_FRAMES - H3_FRAME_GRID_OFFSET) // H3_FRAME_GRID_STEP
        if total_units <= max_units:
            return (canonical_frames,)
        raise ContextLoopWorkflowError("Не удалось разбить ролик на окна H3.")

    later_count = math.ceil(extra_units / 19)
    if later_count * 8 > extra_units:
        raise ContextLoopWorkflowError("Не удалось разбить ролик на окна H3.")
    parts = [8] * later_count
    remaining = extra_units - later_count * 8
    for index in range(later_count):
        added = min(11, remaining)
        parts[index] += added
        remaining -= added
    if remaining != 0:
        raise ContextLoopWorkflowError("Не удалось распределить окна H3 по ролику.")
    lengths = (
        H3_MIN_MASKED_FRAMES,
        *(H3_FRAME_GRID_OFFSET + H3_FRAME_GRID_STEP * (part + 2) for part in parts),
    )
    if sum(lengths) - H3_CONTEXT_FRAMES * (len(lengths) - 1) != canonical_frames:
        raise ContextLoopWorkflowError("Внутренняя ошибка расчёта длины H3-сегментов.")
    return tuple(lengths)


def canonical_frame_count(frame_count: int, source_fps: float) -> int:
    if frame_count <= 0 or not math.isfinite(source_fps) or source_fps <= 0:
        raise ContextLoopWorkflowError(
            "Не удалось определить FPS и число кадров видео."
        )
    return max(1, round(frame_count * H3_VIDEO_FPS / source_fps))


def _make_plan_json(
    prompt_text: str,
    lengths: Sequence[int],
    seed: int | None,
    use_reference: bool,
) -> str:
    scene_prompt = _format_scene_prompt(prompt_text, use_reference)
    first_seed = secrets.randbits(64) if seed is None else seed
    shots: list[JsonValue] = []
    for index, length in enumerate(lengths, start=1):
        shots.append(
            {
                "id": f"context_loop_{index:03d}",
                "prompt": scene_prompt,
                "length": length,
                "steps": H3_STEPS,
                "seed": str(first_seed + index - 1),
            }
        )
    plan: dict[str, JsonValue] = {
        "defaults": {"length": H3_MIN_MASKED_FRAMES, "steps": H3_STEPS},
        "shots": shots,
    }
    return json.dumps(plan, ensure_ascii=False, separators=(",", ":"))


def _format_scene_prompt(prompt_text: str, use_reference: bool) -> str:
    reference_instruction = (
        " The appearance reference <Picture 1> defines the replacement "
        "appearance inside the editable mask."
        if use_reference
        else ""
    )
    edit = (
        "Edit the supplied source video in place. White mask regions are "
        "editable; black regions must preserve the source. Keep the original "
        "camera, timing, background, and every unmasked pixel unchanged."
        + reference_instruction
        + " Preserve the synchronized source soundtrack and add no replacement "
        "sound. Requested edit: " + prompt_text
    )
    return (
        "integrated_multimodal_description:\n[Shot 1] "
        + edit
        + "\n\noverall_soundscape:\nPreserve the source audio exactly. "
        "Generate no replacement sound.\n\nnon_diegetic_music:\nN/A"
    )


def _single_node_id(graph: ComfyPrompt, node_type: str) -> str:
    node_ids = [
        node_id for node_id, node in graph.items() if node["class_type"] == node_type
    ]
    if len(node_ids) != 1:
        raise ContextLoopWorkflowError(
            "Pinned workflow должен содержать один узел "
            f"{node_type}; найдено {len(node_ids)}."
        )
    return node_ids[0]


def _link_sources(links: list[object]) -> dict[int, tuple[str, int]]:
    sources: dict[int, tuple[str, int]] = {}
    for value in links:
        link = _as_list(value)
        if link is None or len(link) < 6:
            raise ContextLoopWorkflowError(
                "В pinned workflow найдена некорректная связь."
            )
        link_id, origin_id, origin_slot = link[:3]
        if (
            not isinstance(link_id, int)
            or isinstance(link_id, bool)
            or not isinstance(origin_id, (int, str))
            or isinstance(origin_id, bool)
            or not isinstance(origin_slot, int)
            or isinstance(origin_slot, bool)
        ):
            raise ContextLoopWorkflowError("В pinned workflow найдена неверная связь.")
        sources[link_id] = (str(origin_id), origin_slot)
    return sources


def _video_upload_input_name(object_info: Mapping[str, object], node_class: str) -> str:
    info = _as_mapping(object_info.get(node_class))
    inputs = _as_mapping(info.get("input")) if info is not None else None
    required = _as_mapping(inputs.get("required")) if inputs is not None else None
    for name, spec in (required or {}).items():
        spec_list = _as_list(spec)
        options = (
            _as_mapping(spec_list[1]) if spec_list and len(spec_list) > 1 else None
        )
        if options is not None and options.get("video_upload") is True:
            return name
    raise ContextLoopWorkflowError(f"В схеме {node_class} нет файлового входа видео.")


def _widget_inputs(
    node: Mapping[str, object], node_info: Mapping[str, object]
) -> dict[str, JsonValue]:
    values = _as_list(node.get("widgets_values")) or []
    names = _widget_names(node_info)
    while len(values) > len(names) and _is_frontend_control_value(values[-1]):
        values = values[:-1]
    if len(values) != len(names):
        raise ContextLoopWorkflowError(
            f"Workflow widgets_values не совпадает с текущей схемой узла "
            f"{node.get('type')}: {len(values)} значений для {len(names)} виджетов."
        )
    return {
        name: _serialize_widget_value(value)
        for name, value in zip(names, values, strict=True)
    }


FRONTEND_CONTROL_VALUES = frozenset({"fixed", "increment", "decrement", "randomize"})


def _is_frontend_control_value(value: object) -> bool:
    return isinstance(value, str) and value in FRONTEND_CONTROL_VALUES


def _serialize_widget_value(value: object) -> JsonValue:
    if isinstance(value, list):
        return {"__value__": cast(JsonValue, value)}
    return cast(JsonValue, value)


def _widget_names(node_info: Mapping[str, object]) -> list[str]:
    inputs = _as_mapping(node_info.get("input"))
    order = _as_mapping(node_info.get("input_order"))
    names: list[str] = []
    for group in ("required", "optional"):
        fields = _as_mapping(inputs.get(group)) if inputs is not None else None
        if fields is None:
            continue
        ordered = order.get(group) if order is not None else None
        field_names = (
            [item for item in _as_list(ordered) or [] if isinstance(item, str)]
            if ordered is not None
            else list(fields)
        )
        for name in field_names:
            spec = fields.get(name)
            if _is_widget_spec(spec):
                names.append(name)
    return names


def _is_widget_spec(value: object) -> bool:
    spec = _as_list(value)
    if not spec:
        return False
    input_type = spec[0]
    options = _as_mapping(spec[1]) if len(spec) > 1 else None
    if options is not None and options.get("forceInput") is True:
        return False
    return (
        isinstance(input_type, str)
        and input_type in {"INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"}
    ) or (
        isinstance(input_type, list)
        and all(
            isinstance(choice, (str, int)) and not isinstance(choice, bool)
            for choice in cast(list[object], input_type)
        )
    )


def _has_model_choice(
    node_info: Mapping[str, object], input_name: str, filename: str
) -> bool:
    inputs = _as_mapping(node_info.get("input"))
    if inputs is None:
        return False
    for group in ("required", "optional"):
        fields = _as_mapping(inputs.get(group))
        spec = fields.get(input_name) if fields is not None else None
        entries = _as_list(spec)
        choices = _as_list(entries[0]) if entries else None
        if choices is not None:
            return any(
                isinstance(choice, str) and Path(choice).name == filename
                for choice in choices
            )
    return False


def _as_mapping(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return None
    values = cast(dict[object, object], value)
    if not all(isinstance(key, str) for key in values):
        return None
    return cast(dict[str, object], values)


def _as_list(value: object) -> list[object] | None:
    return cast(list[object], value) if isinstance(value, list) else None
