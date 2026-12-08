"""Vendor pinned ComfyUI custom nodes from GitHub archives into comfy_nodes/vendor.

Run once when pins change. Each pack is downloaded as a commit archive (no git history),
extracted into comfy_nodes/vendor/<dest>/ and described in VENDOR.md.
"""

from __future__ import annotations

import io
import shutil
import tarfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "comfy_nodes" / "vendor"


@dataclass(frozen=True, slots=True)
class Pack:
    dest: str
    repo: str
    commit: str


PACKS: tuple[Pack, ...] = (
    Pack(
        "ComfyUI-MultiGPU",
        "pollockjj/ComfyUI-MultiGPU",
        "b51c99a525e9607e43545ee2a8b7694c74a4775a",
    ),
    Pack(
        "ComfyUI-KJNodes",
        "kijai/ComfyUI-KJNodes",
        "d3cfe21625e5170126ce06fbfcfe1d88108688c3",
    ),
    Pack(
        "ComfyUI-VideoHelperSuite",
        "Kosinkadink/ComfyUI-VideoHelperSuite",
        "4d907bee61e92c2e65af3bd6383a4e4d356126d1",
    ),
    Pack(
        "Comfyui_Minimax_h3_latent_Upscaler",
        "LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler",
        "f34cadb19f10fee7e36091b690cac39b4eb40573",
    ),
    Pack(
        "was-node-suite-comfyui",
        "WASasquatch/was-node-suite-comfyui",
        "44aec45c569849f6cb0415e143ecbdc4a19b16ec",
    ),
    Pack(
        "ComfyUI-Open-H3-Regenerate",
        "rdh9616/ComfyUI-Open-H3-Regenerate",
        "46ff77854417ed6d6f99d10ee4430faa7e9e72bf",
    ),
    Pack(
        "ComfyUI-OpenH3Regenerate2KIC",
        "slmonker/ComfyUI-OpenH3Regenerate2KIC",
        "a85bd9664a752637c5ec88bf4b1930b4688fc251",
    ),
    Pack(
        "ComfyUI-H3-FaceRefine",
        "Carasibana/ComfyUI-H3-FaceRefine",
        "d8521d14fe0d721d80cd9417fff5a559cbc21aba",
    ),
    Pack(
        "ComfyUI-Impact-Pack",
        "ltdrdata/ComfyUI-Impact-Pack",
        "ae36fec6354d32a4d609e7b4c632646f0104ca2b",
    ),
)


def fetch(pack: Pack) -> None:
    url = f"https://codeload.github.com/{pack.repo}/tar.gz/{pack.commit}"
    destination = VENDOR / pack.dest
    with urllib.request.urlopen(url, timeout=120) as response:
        payload = response.read()
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        members = archive.getmembers()
        prefix = members[0].name.split("/", 1)[0]
        for member in members:
            if not member.isfile():
                continue
            relative = member.name[len(prefix) + 1 :]
            if not relative or relative.startswith(".git"):
                continue
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            extracted = archive.extractfile(member)
            if extracted is None:
                continue
            target.write_bytes(extracted.read())
    (destination / "VENDOR.md").write_text(
        f"# {pack.dest}\n\n"
        f"- Источник: https://github.com/{pack.repo}\n"
        f"- Коммит: `{pack.commit}`\n"
        "- Скопировано архивом коммита, история git не включена.\n"
        "- Лицензия: файл LICENSE (если есть) лежит в этой папке.\n",
        encoding="utf-8",
    )
    print(f"vendored {pack.dest}")


def main() -> None:
    VENDOR.mkdir(parents=True, exist_ok=True)
    for pack in PACKS:
        fetch(pack)


if __name__ == "__main__":
    main()
