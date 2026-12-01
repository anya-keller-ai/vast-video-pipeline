from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import TypedDict, cast

from .deploy_workbench_remote import BOOTSTRAP_NAME, MANIFEST_NAME

REMOTE_HELPER = "scripts/deploy_workbench_remote.py"
MAX_FILE_COUNT = 10_000
MAX_RELEASE_BYTES = 1024 * 1024 * 1024
RELEASE_ID_PATTERN = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}$")
DEFAULT_QUEUE_URL = "http://127.0.0.1:8188/queue"
ALLOWED_ROOT_DIRS = frozenset(
    {"comfy_nodes", "config", "postprocess", "scripts", "vast", "web", "workflows"}
)
ALLOWED_ROOT_FILES = frozenset(
    {".dockerignore", ".gitignore", "Dockerfile", "pyproject.toml"}
)
EXCLUDED_PARTS = frozenset(
    {
        ".git",
        ".github",
        ".venv",
        ".hallmark",
        ".vite",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "node_modules",
        "outputs",
        "inputs",
        "models",
        "workspace",
        "secrets",
        "specs",
        "tests",
        "e2e",
        "test-results",
        "playwright-report",
        "coverage",
        ".ssh",
        ".aws",
    }
)
EXCLUDED_ROOT_FILES = frozenset(
    {
        "CONTEXT.md",
        "__main__.py",
        "deployment-manifest.json",
        "deploy-state.json",
    }
)
EXCLUDED_MEDIA_SUFFIXES = frozenset(
    {
        ".aac",
        ".aiff",
        ".avi",
        ".bmp",
        ".flac",
        ".gif",
        ".heic",
        ".jpeg",
        ".jpg",
        ".m4a",
        ".mkv",
        ".mov",
        ".mpeg",
        ".mpg",
        ".mp3",
        ".mp4",
        ".oga",
        ".ogg",
        ".opus",
        ".png",
        ".tif",
        ".tiff",
        ".webp",
        ".wav",
        ".webm",
    }
)
EXCLUDED_MODEL_SUFFIXES = frozenset(
    {
        ".bin",
        ".ckpt",
        ".engine",
        ".gguf",
        ".model",
        ".onnx",
        ".pth",
        ".pt",
        ".safetensors",
        ".sft",
        ".trt",
        ".weights",
    }
)


class ManifestEntry(TypedDict):
    path: str
    sha256: str
    size: int
    mode: int


class Manifest(TypedDict):
    files: list[ManifestEntry]


class DeployError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class ArchiveMetadata:
    path: Path
    release_id: str
    sha256: str
    file_count: int
    payload_size: int


@dataclass(frozen=True, slots=True)
class ClientArguments:
    host: str
    port: int
    user: str
    identity: Path | None
    remote_root: Path
    queue_url: str
    activate_staged: str | None
    rollback: bool


def should_include(relative_path: str) -> bool:
    path = PurePosixPath(relative_path)
    if (
        not relative_path
        or path.is_absolute()
        or not path.parts
        or "\\" in relative_path
        or any(part in {"", ".", ".."} for part in path.parts)
        or any(part in EXCLUDED_PARTS for part in path.parts)
    ):
        return False
    if len(path.parts) == 1:
        if path.name not in ALLOWED_ROOT_FILES:
            return False
    elif path.parts[0] not in ALLOWED_ROOT_DIRS:
        return False
    name = path.name
    if (
        name in EXCLUDED_ROOT_FILES
        or name == ".DS_Store"
        or name.startswith("test_")
        or name.endswith((".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx"))
    ):
        return False
    if name.lower().startswith(".env") and name.lower() != ".env.example":
        return False
    if name.lower() == ".git-credentials":
        return False
    if name.lower().startswith(("id_rsa", "id_ecdsa", "id_ed25519")):
        return False
    if name.lower().startswith(
        ("credentials.", "secret.", "secrets.", "service-account.", "service_account.")
    ):
        return False
    if name.lower().endswith(
        (
            ".asc",
            ".cer",
            ".crt",
            ".der",
            ".gpg",
            ".jks",
            ".key",
            ".keystore",
            ".log",
            ".p12",
            ".pem",
            ".pgp",
            ".pid",
            ".pyc",
            ".pfx",
            ".secret",
            ".token",
        )
    ):
        return False
    suffix = path.suffix.lower()
    if suffix in EXCLUDED_MODEL_SUFFIXES:
        return False
    if suffix in EXCLUDED_MEDIA_SUFFIXES and path.parts[:2] != ("web", "dist"):
        return False
    return not (
        (path.parts[0] == "dist" or "dist" in path.parts[1:])
        and path.parts[:2] != ("web", "dist")
    )


def select_release_paths(candidate_paths: Iterable[str]) -> tuple[str, ...]:
    selected = sorted({path for path in candidate_paths if should_include(path)})
    if REMOTE_HELPER not in selected:
        raise DeployError(f"В release отсутствует обязательный файл {REMOTE_HELPER}.")
    return tuple(selected)


def tracked_paths(project_root: Path) -> tuple[str, ...]:
    try:
        result = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=project_root,
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise DeployError(
            "Не удалось получить список файлов проекта из Git."
        ) from error
    return tuple(os.fsdecode(path) for path in result.stdout.split(b"\0") if path)


def collect_release_paths(project_root: Path) -> tuple[str, ...]:
    dist_root = project_root / "web" / "dist"
    if not (dist_root / "index.html").is_file():
        raise DeployError("Сборка отсутствует: сначала выполните pnpm --dir web build.")
    dist_paths = (
        path.relative_to(project_root).as_posix()
        for path in dist_root.rglob("*")
        if path.is_file()
    )
    return select_release_paths((*tracked_paths(project_root), *dist_paths))


def _hash_path(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as file:
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _file_metadata(path: Path, relative_path: str) -> ManifestEntry:
    digest, size = _hash_path(path)
    return {
        "path": relative_path,
        "sha256": digest,
        "size": size,
        "mode": 0o755 if path.stat().st_mode & 0o111 else 0o644,
    }


def create_archive(
    project_root: Path, archive_path: Path, candidate_paths: Iterable[str]
) -> ArchiveMetadata:
    project_root = project_root.resolve(strict=True)
    selected = select_release_paths(candidate_paths)
    if len(selected) > MAX_FILE_COUNT:
        raise DeployError("В release слишком много файлов.")
    entries: list[ManifestEntry] = []
    total_size = 0
    with zipfile.ZipFile(
        archive_path, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as bundle:
        for relative_path in selected:
            source = project_root.joinpath(*PurePosixPath(relative_path).parts)
            if (
                source.is_symlink()
                or not source.is_file()
                or not source.resolve(strict=True).is_relative_to(project_root)
            ):
                raise DeployError(
                    f"Файл release отсутствует или является symlink: {relative_path}."
                )
            entry = _file_metadata(source, relative_path)
            total_size += entry["size"]
            if total_size > MAX_RELEASE_BYTES:
                raise DeployError("Размер release превышает допустимый предел.")
            entries.append(entry)
            bundle.write(source, arcname=relative_path)
        manifest: Manifest = {"files": entries}
        bundle.writestr(
            MANIFEST_NAME,
            json.dumps(
                manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ),
        )
        bundle.write(project_root / REMOTE_HELPER, arcname=BOOTSTRAP_NAME)
    archive_digest, _ = _hash_path(archive_path)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return ArchiveMetadata(
        path=archive_path,
        release_id=f"{timestamp}-{archive_digest[:12]}",
        sha256=archive_digest,
        file_count=len(entries),
        payload_size=total_size,
    )


def run_build(project_root: Path) -> None:
    try:
        _ = subprocess.run(
            ["pnpm", "--dir", "web", "build"], cwd=project_root, check=True
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise DeployError("Production build не прошёл; деплой остановлен.") from error


def _ssh_base(arguments: ClientArguments) -> list[str]:
    command = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "ExitOnForwardFailure=yes",
        "-p",
        str(arguments.port),
    ]
    if arguments.identity is not None:
        command.extend(["-o", "IdentitiesOnly=yes", "-i", str(arguments.identity)])
    return command


def _target(arguments: ClientArguments) -> str:
    return f"{arguments.user}@{arguments.host}"


def _run_ssh(arguments: ClientArguments, remote_command: Sequence[str]) -> str:
    command = _ssh_base(arguments) + [_target(arguments), shlex.join(remote_command)]
    try:
        result = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise DeployError(
            "SSH-команда завершилась ошибкой; release не активирован."
        ) from error
    return result.stdout.strip()


def _remote_helper(
    arguments: ClientArguments, helper: str, action: str, release_id: str | None = None
) -> str:
    command = [
        "python3",
        helper,
        "--root",
        str(arguments.remote_root),
        "--queue-url",
        arguments.queue_url,
        action,
    ]
    if release_id is not None:
        command.extend(["--release-id", release_id])
    return _run_ssh(arguments, command)


def _validate_arguments(arguments: ClientArguments) -> None:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", arguments.host):
        raise DeployError("Укажите корректный Vast host через --host.")
    if not 1 <= arguments.port <= 65535:
        raise DeployError("SSH port должен быть в диапазоне 1–65535.")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", arguments.user):
        raise DeployError("Некорректное SSH-имя пользователя.")
    remote_root = str(arguments.remote_root)
    if (
        not arguments.remote_root.is_absolute()
        or ".." in arguments.remote_root.parts
        or re.fullmatch(r"/[A-Za-z0-9._/-]+", remote_root) is None
    ):
        raise DeployError("remote-root должен быть абсолютным безопасным путём.")
    if arguments.identity is not None and not arguments.identity.expanduser().is_file():
        raise DeployError("SSH identity file не найден.")


def _stage_archive(
    arguments: ClientArguments, project_root: Path, metadata: ArchiveMetadata
) -> str:
    remote_archive = arguments.remote_root / "staging" / f"{metadata.release_id}.zip"
    target = _target(arguments)
    _ = _run_ssh(
        arguments,
        [
            "mkdir",
            "-p",
            "--",
            str(arguments.remote_root / "staging"),
            str(arguments.remote_root / "releases"),
        ],
    )
    scp_command = [
        "scp",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-P",
        str(arguments.port),
    ]
    if arguments.identity is not None:
        scp_command.extend(["-o", "IdentitiesOnly=yes", "-i", str(arguments.identity)])
    scp_command.extend([str(metadata.path), f"{target}:{remote_archive}"])
    try:
        _ = subprocess.run(
            scp_command,
            cwd=project_root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise DeployError("SCP не передал ZIP; текущий release не менялся.") from error
    return _run_ssh(
        arguments,
        [
            "python3",
            str(remote_archive),
            "--root",
            str(arguments.remote_root),
            "--queue-url",
            arguments.queue_url,
            "stage",
            "--release-id",
            metadata.release_id,
            "--archive",
            str(remote_archive),
            "--archive-sha256",
            metadata.sha256,
        ],
    )


def _parse_arguments(argv: Sequence[str] | None = None) -> ClientArguments:
    parser = argparse.ArgumentParser(
        description="Безопасный ZIP-деплой видеомастерской"
    )
    _ = parser.add_argument("--host", default=os.environ.get("VAST_SSH_HOST"))
    _ = parser.add_argument("--port", type=int, default=os.environ.get("VAST_SSH_PORT"))
    _ = parser.add_argument("--user", default=os.environ.get("VAST_SSH_USER", "root"))
    _ = parser.add_argument(
        "--identity",
        type=Path,
        default=os.environ.get("VAST_SSH_KEY"),
    )
    _ = parser.add_argument(
        "--remote-root",
        type=Path,
        default=os.environ.get("VIDEO_CREATION_REMOTE_ROOT"),
    )
    _ = parser.add_argument(
        "--queue-url",
        default=os.environ.get("COMFYUI_QUEUE_URL", DEFAULT_QUEUE_URL),
    )
    operations = parser.add_mutually_exclusive_group()
    _ = operations.add_argument("--activate-staged", metavar="RELEASE_ID")
    _ = operations.add_argument("--rollback", action="store_true")
    raw = parser.parse_args(argv)
    host = cast(str | None, raw.host)
    port = cast(int | None, raw.port)
    if host is None or port is None:
        parser.error("Укажите --host и --port или VAST_SSH_HOST/VAST_SSH_PORT.")
    remote_root_value = cast(Path | str | None, raw.remote_root)
    if remote_root_value is None:
        parser.error("Укажите --remote-root или VIDEO_CREATION_REMOTE_ROOT.")
    identity_value = cast(Path | str | None, raw.identity)
    return ClientArguments(
        host=host,
        port=port,
        user=cast(str, raw.user),
        identity=Path(identity_value).expanduser()
        if identity_value is not None
        else None,
        remote_root=Path(remote_root_value),
        queue_url=cast(str, raw.queue_url),
        activate_staged=cast(str | None, getattr(raw, "activate_staged", None)),
        rollback=cast(bool, raw.rollback),
    )


def main(argv: Sequence[str] | None = None) -> int:
    try:
        arguments = _parse_arguments(argv)
        _validate_arguments(arguments)
        if arguments.activate_staged is not None:
            if RELEASE_ID_PATTERN.fullmatch(arguments.activate_staged) is None:
                raise DeployError("Некорректный идентификатор release.")
            helper = str(
                arguments.remote_root
                / "releases"
                / arguments.activate_staged
                / REMOTE_HELPER
            )
            print(
                _remote_helper(arguments, helper, "activate", arguments.activate_staged)
            )
            return 0
        if arguments.rollback:
            helper = str(arguments.remote_root / "current" / REMOTE_HELPER)
            print(_remote_helper(arguments, helper, "rollback"))
            return 0

        project_root = Path(__file__).resolve().parents[1]
        run_build(project_root)
        candidate_paths = collect_release_paths(project_root)
        with tempfile.TemporaryDirectory(prefix="workbench-deploy-") as temporary:
            archive_path = Path(temporary) / "workbench-release.zip"
            metadata = create_archive(project_root, archive_path, candidate_paths)
            result = _stage_archive(arguments, project_root, metadata)
            print(
                json.dumps(
                    {
                        "result": result,
                        "release_id": metadata.release_id,
                        "archive_sha256": metadata.sha256,
                        "files": metadata.file_count,
                        "payload_bytes": metadata.payload_size,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
            )
        return 0
    except (DeployError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
