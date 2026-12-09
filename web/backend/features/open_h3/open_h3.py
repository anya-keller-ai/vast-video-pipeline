from __future__ import annotations

import ipaddress
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast
from urllib.parse import urlparse

from ...platform.comfy import ComfyPrompt, JsonValue
from ...platform.config import WORKFLOWS_ROOT

OpenH3Route = Literal[
    "nvidia_regenerate_2k",
    "open_h3_ic_2k",
    "open_h3_ic_4k",
    "latent_upscale_2k_to_4k",
]

MODEL_SUFFIXES = (".safetensors", ".pth")
SAVE_VIDEO_WIDGETS = (
    "filename_prefix",
    "format",
    "format.codec",
    "format.codec.encoding",
)
UPSCALER_WIDGETS = (
    "model_name",
    "mode",
    "mode.width",
    "mode.height",
    "align",
    "enable_temporal_chunking",
    "force_unload",
    "device",
    "precision",
)


@dataclass(frozen=True, slots=True)
class OpenH3RouteSpec:
    workflow_file: str
    input_size: tuple[int, int]
    output_size: tuple[int, int]
    prompt_required: bool
    license_issues: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class OpenH3Inspection:
    missing_nodes: tuple[str, ...]
    missing_models: tuple[str, ...]
    schema_issues: tuple[str, ...]
    license_issues: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return not (self.missing_nodes or self.missing_models or self.schema_issues)


ROUTES: dict[OpenH3Route, OpenH3RouteSpec] = {
    "nvidia_regenerate_2k": OpenH3RouteSpec(
        workflow_file="nvidia-h3/regenerate-2k.json",
        input_size=(1344, 768),
        output_size=(2560, 1440),
        prompt_required=True,
        license_issues=(
            "Не подтверждены условия лицензии весов NVIDIA/Open-H3 Regenerate "
            "и checkpoint LBH latent upscaler.",
            "Территория и применимость лицензии MiniMax H3 base/VAE не подтверждены.",
        ),
    ),
    "open_h3_ic_2k": OpenH3RouteSpec(
        workflow_file="open-h3/regenerate-2k-ic.json",
        input_size=(1344, 768),
        output_size=(2560, 1440),
        prompt_required=True,
        license_issues=(
            "Не подтверждены условия лицензии LMS Sharp, IC LoRA и "
            "checkpoint LBH latent upscaler.",
            "Территория и применимость лицензии MiniMax H3 base/VAE не подтверждены.",
        ),
    ),
    "open_h3_ic_4k": OpenH3RouteSpec(
        workflow_file="open-h3/regenerate-4k-direct-ic.json",
        input_size=(1344, 768),
        output_size=(3840, 2176),
        prompt_required=True,
        license_issues=(
            "Не подтверждены условия лицензии LMS Sharp, IC LoRA и "
            "checkpoint LBH latent upscaler.",
            "Территория и применимость лицензии MiniMax H3 base/VAE не подтверждены.",
        ),
    ),
    "latent_upscale_2k_to_4k": OpenH3RouteSpec(
        workflow_file="open-h3/upscale-2k-to-4k.json",
        input_size=(2560, 1440),
        output_size=(3840, 2176),
        prompt_required=False,
        license_issues=(
            "Не подтверждены условия лицензии checkpoint LBH latent upscaler.",
            "Территория и применимость лицензии MiniMax H3 VAE не подтверждены.",
        ),
    ),
}

CREATE_VIDEO_WIDGETS = ("fps", "bit_depth", "color_space")
# Frontend-only widget saved in widgets_values right after seed-like inputs;
# it is never sent to the ComfyUI API.
CONTROL_AFTER_GENERATE_WIDGET = "\x00control_after_generate"
UI_ONLY_NODE_TYPES = frozenset({"MarkdownNote", "Note"})
# Nodes whose inputs are always set by explicit overrides: their schemas grow
# optional widgets or nested dynamic combos between ComfyUI releases.
DYNAMIC_OVERRIDE_TYPES = frozenset(
    {
        "CreateVideo",
        "SaveVideo",
        "MinimaxH3LatentUpscaler3D",
        "VAEDecodeTiled",
    }
)


class OpenH3WorkflowError(ValueError):
    pass


def route_spec(route: str) -> OpenH3RouteSpec:
    if route not in ROUTES:
        raise ValueError(f"Неизвестный H3-маршрут: {route}.")
    return ROUTES[cast(OpenH3Route, route)]


ROUTE_BUNDLE_IDS: dict[OpenH3Route, str] = {
    "nvidia_regenerate_2k": "nvidia_regenerate_2k",
    "open_h3_ic_2k": "open_h3_ic",
    "open_h3_ic_4k": "open_h3_ic",
    "latent_upscale_2k_to_4k": "open_h3_latent_upscale_2k_to_4k",
}


def route_bundle_id(route: str) -> str:
    _ = route_spec(route)
    return ROUTE_BUNDLE_IDS[cast(OpenH3Route, route)]


def open_h3_workflow_path(route: str) -> Path:
    spec = route_spec(route)
    return WORKFLOWS_ROOT / spec.workflow_file


def load_open_h3_workflow(route: str) -> dict[str, object]:
    path = open_h3_workflow_path(route)
    try:
        value: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise OpenH3WorkflowError(
            f"Не удалось загрузить локальный workflow: {path.name}."
        ) from error
    workflow = _string_mapping(value)
    if workflow is None:
        raise OpenH3WorkflowError("Локальный H3 workflow должен быть JSON-объектом.")
    validate_open_h3_workflow(workflow)
    return workflow


def validate_open_h3_workflow(workflow: Mapping[str, object]) -> None:
    raw_nodes = workflow.get("nodes")
    raw_links = workflow.get("links")
    if not isinstance(raw_nodes, list) or not isinstance(raw_links, list):
        raise OpenH3WorkflowError("Workflow должен содержать nodes и links.")

    node_ids: set[int] = set()
    nodes: dict[int, Mapping[str, object]] = {}
    for value in raw_nodes:
        node = _string_mapping(value)
        if node is None or not isinstance(node.get("id"), int):
            raise OpenH3WorkflowError("Workflow содержит узел без числового id.")
        node_id = cast(int, node["id"])
        if node_id in node_ids:
            raise OpenH3WorkflowError(f"Повторяется id узла {node_id}.")
        node_ids.add(node_id)
        nodes[node_id] = node

    link_ids: set[int] = set()
    for value in raw_links:
        if not isinstance(value, list) or len(value) != 6:
            raise OpenH3WorkflowError("Workflow содержит связь неверного формата.")
        link = cast(list[object], value)
        if not all(isinstance(link[index], int) for index in range(5)):
            raise OpenH3WorkflowError("Связь workflow содержит нечисловой id или слот.")
        link_id, source_id, source_slot, target_id, target_slot = cast(
            tuple[int, int, int, int, int], tuple(link[:5])
        )
        if link_id in link_ids:
            raise OpenH3WorkflowError(f"Повторяется id связи {link_id}.")
        link_ids.add(link_id)
        source = nodes.get(source_id)
        target = nodes.get(target_id)
        if source is None or target is None:
            raise OpenH3WorkflowError(
                f"Связь {link_id} ссылается на отсутствующий узел."
            )
        outputs = _list_value(source.get("outputs"))
        inputs = _list_value(target.get("inputs"))
        if source_slot >= len(outputs) or target_slot >= len(inputs):
            raise OpenH3WorkflowError(
                f"Связь {link_id} ссылается на отсутствующий слот."
            )
        source_output = _string_mapping(outputs[source_slot])
        target_input = _string_mapping(inputs[target_slot])
        if source_output is None or target_input is None:
            raise OpenH3WorkflowError(f"Связь {link_id} имеет неверные сокеты.")
        output_links = _list_value(source_output.get("links"))
        if link_id not in output_links or target_input.get("link") != link_id:
            raise OpenH3WorkflowError(
                f"Связь {link_id} не согласована с сокетами узлов."
            )


def workflow_node_classes(route: str) -> tuple[str, ...]:
    workflow = load_open_h3_workflow(route)
    classes: set[str] = set()
    for raw_node in _list_value(workflow.get("nodes")):
        node = _string_mapping(raw_node)
        if node is None or _node_is_disabled(node):
            continue
        node_type = node.get("type")
        if isinstance(node_type, str) and node_type not in UI_ONLY_NODE_TYPES:
            classes.add(node_type)
    return tuple(sorted(classes))


def inspect_open_h3_readiness(
    route: str, object_info: Mapping[str, object]
) -> OpenH3Inspection:
    spec = route_spec(route)
    workflow = load_open_h3_workflow(route)
    nodes = _active_nodes(workflow)
    node_types = {
        node_type
        for node in nodes
        if isinstance((node_type := node.get("type")), str)
        and node_type not in UI_ONLY_NODE_TYPES
    }
    missing_nodes = tuple(sorted(node_types - object_info.keys()))
    missing_models: list[str] = []
    schema_issues: list[str] = []

    for node in nodes:
        node_type = node.get("type")
        if not isinstance(node_type, str) or node_type in UI_ONLY_NODE_TYPES:
            continue
        node_info = _string_mapping(object_info.get(node_type))
        if node_info is None:
            continue
        for filename in _node_model_files(node):
            choices = {
                _basename(value)
                for value in _recursive_strings(node_info.get("input"))
                if value.lower().endswith(MODEL_SUFFIXES)
            }
            if _basename(filename) not in choices:
                missing_models.append(filename)
        if node_type not in DYNAMIC_OVERRIDE_TYPES:
            try:
                _widget_inputs(node, node_info)
            except OpenH3WorkflowError as error:
                schema_issues.append(f"{node_type}: {error}")

    schema_issues.extend(_dynamic_schema_issues(route, object_info))
    return OpenH3Inspection(
        missing_nodes=missing_nodes,
        missing_models=tuple(dict.fromkeys(missing_models)),
        schema_issues=tuple(dict.fromkeys(schema_issues)),
        license_issues=spec.license_issues,
    )


def is_supported_open_h3_frame_count(route: str, frame_count: int) -> bool:
    route_spec(route)
    if route in {"open_h3_ic_2k", "open_h3_ic_4k"}:
        return 124 <= frame_count <= 362 and (frame_count - 5) % 17 == 0
    return 120 <= frame_count <= 360


def open_h3_frame_count_error(route: str) -> str:
    route_spec(route)
    if route in {"open_h3_ic_2k", "open_h3_ic_4k"}:
        return (
            "Для Open-H3 IC требуется длина 5 + 17×k кадров (124–362 кадра) при 24 FPS."
        )
    return "Поддерживаются клипы длительностью 5–15 секунд при 24 FPS."


def build_open_h3_prompt(
    route: str,
    object_info: Mapping[str, object],
    source_filename: str,
    prompt_text: str,
    job_id: str,
    seed: int,
    source_fps: float,
    frame_count: int,
) -> ComfyPrompt:
    spec = route_spec(route)
    if not source_filename or Path(source_filename).name != source_filename:
        raise ValueError("Имя входного видео должно быть безопасным именем файла.")
    if spec.prompt_required and not prompt_text.strip():
        raise ValueError("Для выбранного H3-маршрута нужен ручной промт.")
    if not spec.prompt_required and prompt_text.strip():
        raise ValueError("Для latent upscale промт не используется.")
    if not 0 <= seed < 2**64:
        raise ValueError("Seed должен быть целым числом от 0 до 2⁶⁴−1.")
    if not is_supported_open_h3_frame_count(route, frame_count):
        raise ValueError(open_h3_frame_count_error(route))
    if not 0 < source_fps < 1000:
        raise ValueError("FPS исходного видео должен быть положительным числом.")

    workflow = load_open_h3_workflow(route)
    _set_single_widget(workflow, "LoadVideo", 0, source_filename)
    overrides: dict[str, dict[str, JsonValue]] = {}

    if route == "nvidia_regenerate_2k":
        _set_single_widget(workflow, "CLIPTextEncode", 0, prompt_text)
        _set_single_widget(workflow, "RandomNoise", 0, seed)
        _set_single_widget(workflow, "OpenH3RegenPrepareDraft", 1, 360)
        overrides[_node_id(_single_node(workflow, "CreateVideo"))] = {
            "fps": 24.0,
            "bit_depth": "auto",
            "color_space": "sRGB",
        }
    elif route in {"open_h3_ic_2k", "open_h3_ic_4k"}:
        width, height = spec.output_size
        draft = _single_node(workflow, "OpenH3ICDraft")
        values = _list_value(draft.get("widgets_values"))
        if len(values) != 7:
            raise OpenH3WorkflowError(
                "OpenH3ICDraft содержит неожиданный набор параметров."
            )
        draft["widgets_values"] = [
            source_fps,
            1344,
            768,
            frame_count,
            24,
            "cover",
            "trim_pad",
        ]
        prompt_node = _single_node(workflow, "OpenH3ICPrompt")
        prompt_node["widgets_values"] = [prompt_text]
        ref_to_video = _single_node(workflow, "MiniMaxH3ReferenceToVideo")
        ref_values = _list_value(ref_to_video.get("widgets_values"))
        if len(ref_values) != 5:
            raise OpenH3WorkflowError(
                "MiniMaxH3ReferenceToVideo содержит неожиданный набор параметров."
            )
        ref_to_video["widgets_values"] = ["", width, height, frame_count, "match"]
        overrides[_node_id(_single_node(workflow, "MinimaxH3LatentUpscaler3D"))] = (
            _upscaler_inputs(width, height)
        )
        overrides[_node_id(_single_node(workflow, "VAEDecodeTiled"))] = {
            "tile_size": 512,
            "overlap": 64,
            "temporal_size": 64,
            "temporal_overlap": 8,
        }
        overrides[_node_id(_single_node(workflow, "CreateVideo"))] = {
            "fps": 24,
            "bit_depth": 8,
            "color_space": "sRGB",
        }
    else:
        overrides[_node_id(_single_node(workflow, "MinimaxH3LatentUpscaler3D"))] = (
            _upscaler_inputs(*spec.output_size)
        )
        overrides[_node_id(_single_node(workflow, "VAEDecodeTiled"))] = {
            "tile_size": 512,
            "overlap": 64,
            "temporal_size": 64,
            "temporal_overlap": 8,
        }
        overrides[_node_id(_single_node(workflow, "CreateVideo"))] = {
            "fps": 24,
            "bit_depth": 8,
            "color_space": "sRGB",
        }

    save_node = _single_node(workflow, "SaveVideo")
    overrides[_node_id(save_node)] = {
        "filename_prefix": f"video/open_h3_{route}/{job_id}",
        "format": "mp4",
        "format.codec": "h264",
        "format.codec.encoding": "auto",
    }
    return _workflow_to_prompt(workflow, object_info, overrides)


def is_loopback_comfy_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        if parsed.scheme not in {"http", "https"} or host is None:
            return False
        if host.lower() == "localhost":
            return True
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _workflow_to_prompt(
    workflow: Mapping[str, object],
    object_info: Mapping[str, object],
    overrides: Mapping[str, dict[str, JsonValue]],
) -> ComfyPrompt:
    nodes = _active_nodes(workflow)
    prompt: ComfyPrompt = {}
    links: dict[int, tuple[str, int]] = {}
    for raw_link in _list_value(workflow.get("links")):
        if not isinstance(raw_link, list) or len(raw_link) != 6:
            raise OpenH3WorkflowError("Workflow содержит связь неверного формата.")
        link = cast(list[object], raw_link)
        if not all(isinstance(link[index], int) for index in range(5)):
            raise OpenH3WorkflowError("Workflow содержит неверный id связи.")
        link_id, source_id, source_slot = cast(tuple[int, int, int], tuple(link[:3]))
        links[link_id] = (str(source_id), source_slot)

    for node in nodes:
        node_id = _node_id(node)
        node_type = node.get("type")
        if not isinstance(node_type, str) or node_type in UI_ONLY_NODE_TYPES:
            continue
        node_info = _string_mapping(object_info.get(node_type))
        if node_info is None:
            raise OpenH3WorkflowError(f"Схема узла {node_type} отсутствует в ComfyUI.")
        inputs = overrides.get(node_id)
        if inputs is None:
            inputs = _widget_inputs(node, node_info)
        for raw_socket in _list_value(node.get("inputs")):
            socket = _string_mapping(raw_socket)
            if socket is None:
                continue
            link_id = socket.get("link")
            name = socket.get("name")
            if link_id is None or not isinstance(name, str):
                continue
            if not isinstance(link_id, int) or link_id not in links:
                raise OpenH3WorkflowError(
                    f"Узел {node_type} ссылается на неизвестную связь."
                )
            inputs[name] = cast(JsonValue, list(links[link_id]))
        prompt[node_id] = {"class_type": node_type, "inputs": inputs}

    for node_id, node in prompt.items():
        for value in node["inputs"].values():
            if (
                isinstance(value, list)
                and len(value) == 2
                and isinstance(value[0], str)
                and value[1] in {0, 1, 2, 3}
                and value[0].isdecimal()
                and value[0] not in prompt
            ):
                raise OpenH3WorkflowError(
                    f"Узел {node_id} ссылается на отсутствующий API-узел {value[0]}."
                )
    return prompt


def _widget_inputs(
    node: Mapping[str, object], node_info: Mapping[str, object]
) -> dict[str, JsonValue]:
    names = _widget_names(node_info)
    raw_values = node.get("widgets_values")
    values = _list_value(raw_values)
    linked_names = {
        widget_name
        for raw_socket in _list_value(node.get("inputs"))
        if (socket := _string_mapping(raw_socket)) is not None
        and socket.get("link") is not None
        and (widget_name := _socket_widget_name(socket)) is not None
    }
    if len(values) == len(names):
        selected_names = names
    elif len(values) == len(names) - len(linked_names):
        selected_names = [name for name in names if name not in linked_names]
    elif not names and not values:
        return {}
    else:
        node_type = node.get("type")
        raise OpenH3WorkflowError(
            f"Нельзя сопоставить widgets_values узла {node_type}: "
            f"схема содержит {len(names)} полей, JSON — {len(values)} значений."
        )
    if len(selected_names) != len(values):
        raise OpenH3WorkflowError(
            "Число значений workflow не совпадает со схемой узла."
        )
    return {
        name: _serialize_widget(value)
        for name, value in zip(selected_names, values, strict=True)
        if name != CONTROL_AFTER_GENERATE_WIDGET
    }


def _widget_names(node_info: Mapping[str, object]) -> list[str]:
    input_order = _string_mapping(node_info.get("input_order"))
    input_order = input_order or {}
    input_schema = _string_mapping(node_info.get("input")) or {}
    names: list[str] = []
    for group in ("required", "optional"):
        order = _list_value(input_order.get(group))
        schema_group = _string_mapping(input_schema.get(group)) or {}
        for raw_name in order:
            if not isinstance(raw_name, str):
                continue
            spec = schema_group.get(raw_name)
            if _is_widget_spec(spec):
                names.append(raw_name)
                if _has_control_after_generate(spec):
                    names.append(CONTROL_AFTER_GENERATE_WIDGET)
    return names


def _has_control_after_generate(spec: object) -> bool:
    values = _list_value(spec)
    options = _string_mapping(values[1]) if len(values) > 1 else None
    return bool(options and options.get("control_after_generate"))


def _is_widget_spec(value: object) -> bool:
    if not isinstance(value, list) or not value:
        return False
    head = value[0]
    if isinstance(head, list):
        return True
    if not isinstance(head, str):
        return False
    return head in {
        "INT",
        "FLOAT",
        "STRING",
        "BOOLEAN",
        "COMBO",
        "COMFY_DYNAMICCOMBO_V3",
    }


def _serialize_widget(value: object) -> JsonValue:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return cast(JsonValue, value)
    if isinstance(value, list):
        return {"__value__": cast(list[JsonValue], value)}
    raise OpenH3WorkflowError("Workflow содержит неподдерживаемое значение widget.")


def _socket_widget_name(socket: Mapping[str, object]) -> str | None:
    widget = _string_mapping(socket.get("widget"))
    name = widget.get("name") if widget is not None else None
    return name if isinstance(name, str) else None


def _dynamic_schema_issues(route: str, object_info: Mapping[str, object]) -> list[str]:
    required_fields: dict[str, set[str]] = {
        "CreateVideo": set(CREATE_VIDEO_WIDGETS),
        "SaveVideo": set(SAVE_VIDEO_WIDGETS),
    }
    if route != "nvidia_regenerate_2k":
        required_fields["MinimaxH3LatentUpscaler3D"] = set(UPSCALER_WIDGETS)
        required_fields["VAEDecodeTiled"] = {
            "tile_size",
            "overlap",
            "temporal_size",
            "temporal_overlap",
        }
    issues: list[str] = []
    for node_type, expected in required_fields.items():
        info = _string_mapping(object_info.get(node_type))
        if info is None:
            continue
        actual = _schema_field_names(info)
        missing = sorted(expected - actual)
        if missing:
            issues.append(
                f"{node_type}: отсутствуют поля схемы " + ", ".join(missing) + "."
            )
    return issues


def _schema_field_names(node_info: Mapping[str, object]) -> set[str]:
    input_schema = _string_mapping(node_info.get("input")) or {}
    names = _input_group_field_names(input_schema, "")
    input_order = _string_mapping(node_info.get("input_order")) or {}
    for group_name in ("required", "optional"):
        names.update(
            value
            for value in _list_value(input_order.get(group_name))
            if isinstance(value, str)
        )
    return names


def _input_group_field_names(inputs: Mapping[str, object], prefix: str) -> set[str]:
    """Collect field names, expanding dynamic combos into dotted child names."""
    names: set[str] = set()
    for group_name in ("required", "optional"):
        group = _string_mapping(inputs.get(group_name)) or {}
        for name, spec in group.items():
            full_name = f"{prefix}{name}"
            names.add(full_name)
            for option_inputs in _dynamic_combo_option_inputs(spec):
                names.update(_input_group_field_names(option_inputs, f"{full_name}."))
    return names


def _dynamic_combo_option_inputs(spec: object) -> list[Mapping[str, object]]:
    values = _list_value(spec)
    if len(values) < 2 or values[0] != "COMFY_DYNAMICCOMBO_V3":
        return []
    options = _string_mapping(values[1]) or {}
    result: list[Mapping[str, object]] = []
    for raw_option in _list_value(options.get("options")):
        option = _string_mapping(raw_option)
        option_inputs = _string_mapping(option.get("inputs")) if option else None
        if option_inputs is not None:
            result.append(option_inputs)
    return result


def _active_nodes(workflow: Mapping[str, object]) -> list[Mapping[str, object]]:
    result: list[Mapping[str, object]] = []
    for value in _list_value(workflow.get("nodes")):
        node = _string_mapping(value)
        if node is not None and not _node_is_disabled(node):
            result.append(node)
    return result


def _node_is_disabled(node: Mapping[str, object]) -> bool:
    mode = node.get("mode")
    return isinstance(mode, int) and mode in {2, 4}


def _node_model_files(node: Mapping[str, object]) -> tuple[str, ...]:
    result: list[str] = []
    for value in _list_value(node.get("widgets_values")):
        if isinstance(value, str) and value.lower().endswith(MODEL_SUFFIXES):
            result.append(value)
    return tuple(result)


def _recursive_strings(value: object) -> Sequence[str]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list):
        return tuple(item for child in value for item in _recursive_strings(child))
    if isinstance(value, dict):
        return tuple(
            item for child in value.values() for item in _recursive_strings(child)
        )
    return ()


def _basename(value: str) -> str:
    return value.replace("\\", "/").rsplit("/", maxsplit=1)[-1]


def _single_node(workflow: Mapping[str, object], node_type: str) -> dict[str, object]:
    matches = [
        _string_mapping(value)
        for value in _list_value(workflow.get("nodes"))
        if (_string_mapping(value) or {}).get("type") == node_type
    ]
    selected = [match for match in matches if match is not None]
    if len(selected) != 1:
        raise OpenH3WorkflowError(
            f"Workflow должен содержать ровно один узел {node_type}."
        )
    return cast(dict[str, object], selected[0])


def _set_single_widget(
    workflow: Mapping[str, object], node_type: str, index: int, value: JsonValue
) -> None:
    node = _single_node(workflow, node_type)
    values = _list_value(node.get("widgets_values"))
    if index < 0 or index >= len(values):
        raise OpenH3WorkflowError(f"Узел {node_type} не содержит widget {index}.")
    values[index] = value
    node["widgets_values"] = values


def _node_id(node: Mapping[str, object]) -> str:
    node_id = node.get("id")
    if not isinstance(node_id, int):
        raise OpenH3WorkflowError("Workflow содержит узел без числового id.")
    return str(node_id)


def _upscaler_inputs(width: int, height: int) -> dict[str, JsonValue]:
    return {
        "model_name": "minimax_h3_latent_upscaler_3d_fp16.safetensors",
        "mode": "target dimensions",
        "mode.width": width,
        "mode.height": height,
        "align": 32,
        "enable_temporal_chunking": True,
        "force_unload": True,
        "device": "cuda",
        "precision": "fp16",
    }


def _list_value(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []


def _string_mapping(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        return None
    return cast(dict[str, object], value)


def workflow_to_prompt(
    workflow: Mapping[str, object],
    object_info: Mapping[str, object],
    overrides: Mapping[str, dict[str, JsonValue]] | None = None,
) -> ComfyPrompt:
    """Convert a UI-format workflow to an API prompt using the live node schema."""
    return _workflow_to_prompt(workflow, object_info, overrides or {})
