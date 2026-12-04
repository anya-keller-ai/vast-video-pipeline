"""Types and helpers for ComfyUI API-format graphs."""

from __future__ import annotations

from typing import TypedDict

type JsonValue = (
    str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]
)


class WorkflowNode(TypedDict):
    class_type: str
    inputs: dict[str, JsonValue]


type ComfyPrompt = dict[str, WorkflowNode]


def node(class_type: str, inputs: dict[str, JsonValue]) -> WorkflowNode:
    return {"class_type": class_type, "inputs": inputs}
