from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypedDict, cast

type JsonValue = (
    str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]
)


class WorkflowNode(TypedDict):
    class_type: str
    inputs: dict[str, JsonValue]


type ComfyPrompt = dict[str, WorkflowNode]

GUIDE_NODE_CLASS = "MiniMaxH3AddGuide"

# Ids of the shared H3 graph nodes the guides are wired into.
_PROMPT_NODE_ID = "7"
_VAE_NODE_ID = "3"
_GUIDER_NODE_ID = "8"


@dataclass(frozen=True, slots=True)
class GuideRequest:
    """An uploaded image and the frame of the clip it must stand on."""

    image_id: str
    frame: int


@dataclass(frozen=True, slots=True)
class GuideFrame:
    """A guide image already placed in ComfyUI's input directory."""

    filename: str
    frame: int


def validate_guides(guides: Sequence[GuideFrame], frame_count: int) -> None:
    if len(guides) > frame_count:
        raise ValueError(
            "Число опорных изображений не может превышать число кадров клипа "
            + f"({frame_count})."
        )
    frames = [guide.frame for guide in guides]
    for frame in frames:
        if not 0 <= frame < frame_count:
            raise ValueError(
                f"Опорный кадр {frame} вне клипа: допустимо 0–{frame_count - 1}."
            )
    if len(set(frames)) != len(frames):
        raise ValueError("Два опорных изображения не могут стоять на одном кадре.")


def apply_guides(
    graph: ComfyPrompt, guides: Sequence[GuideFrame], frame_count: int
) -> None:
    """Chain MiniMaxH3AddGuide nodes after the reference conditioning.

    Does nothing without guides, so graphs without them stay unchanged.
    """
    validate_guides(guides, frame_count)
    numeric_ids = (int(node_id) for node_id in graph if node_id.isdecimal())
    next_node_id = max(numeric_ids, default=0) + 1
    previous_output = _link(_PROMPT_NODE_ID)
    for guide in guides:
        image_id = str(next_node_id)
        node_id = str(next_node_id + 1)
        next_node_id += 2
        graph[image_id] = {
            "class_type": "LoadImage",
            "inputs": {"image": guide.filename},
        }
        graph[node_id] = {
            "class_type": GUIDE_NODE_CLASS,
            "inputs": {
                "positive": previous_output,
                "vae": _link(_VAE_NODE_ID),
                "latent": _link(_PROMPT_NODE_ID, 1),
                "image": _link(image_id),
                "frame_idx": guide.frame,
            },
        }
        previous_output = _link(node_id)
    if guides:
        graph[_GUIDER_NODE_ID]["inputs"]["conditioning"] = previous_output


def _link(node_id: str, output: int = 0) -> JsonValue:
    return cast(JsonValue, [node_id, output])
