from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from http.client import HTTPResponse
from pathlib import Path, PurePosixPath
from typing import Literal, TypedDict, cast
from urllib.parse import urlsplit

MANIFEST_NAME = "deployment-manifest.json"
BOOTSTRAP_NAME = "__main__.py"
DEPLOY_STATE_NAME = "deploy-state.json"
MAX_FILE_COUNT = 10_000
MAX_RELEASE_BYTES = 1024 * 1024 * 1024
MAX_MANIFEST_BYTES = 5 * 1024 * 1024
RELEASE_ID_PATTERN = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}$")
LEGACY_RELEASE_ID_PATTERN = re.compile(r"^[0-9]{8}T[0-9]{6}-workbench$")


class DeployError(Exception):
    pass


class ManifestEntry(TypedDict):
    path: str
    sha256: str
    size: int
    mode: int


class Manifest(TypedDict):
    files: list[ManifestEntry]


class DeployState(TypedDict):
    release: str
    previous: str | None
    activated_at: str


@dataclass(frozen=True, slots=True)
class RemoteArguments:
    root: Path
    queue_url: str
    action: Literal["stage", "activate", "rollback"]
    release_id: str | None
    archive: Path | None
    archive_sha256: str | None


def _release_id(value: str) -> str:
    if (
        RELEASE_ID_PATTERN.fullmatch(value) is None
        and LEGACY_RELEASE_ID_PATTERN.fullmatch(value) is None
    ):
        raise DeployError("Некорректный идентификатор release.")
    return value


def _safe_member_path(value: str) -> PurePosixPath:
    member = PurePosixPath(value)
    if (
        not value
        or "\\" in value
        or "\x00" in value
        or member.is_absolute()
        or not member.parts
        or member.as_posix() != value
        or any(part in {"", ".", ".."} for part in member.parts)
        or ":" in member.parts[0]
    ):
        raise DeployError(f"Небезопасный путь в ZIP: {value!r}.")
    return member


def _manifest_from_bytes(raw: bytes) -> Manifest:
    if len(raw) > MAX_MANIFEST_BYTES:
        raise DeployError("Manifest превышает допустимый размер.")
    try:
        value = cast(object, json.loads(raw))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise DeployError("Manifest ZIP повреждён.") from error
    if not isinstance(value, dict):
        raise DeployError("Некорректный формат manifest.")
    manifest_object = cast(dict[str, object], value)
    raw_entries = manifest_object.get("files")
    if not isinstance(raw_entries, list):
        raise DeployError("Некорректный список файлов в manifest.")
    entries_value = cast(list[object], raw_entries)
    if len(entries_value) > MAX_FILE_COUNT:
        raise DeployError("Некорректный список файлов в manifest.")
    entries: list[ManifestEntry] = []
    seen_paths: set[str] = set()
    for raw_entry in entries_value:
        if not isinstance(raw_entry, dict):
            raise DeployError("Некорректная запись manifest.")
        entry = cast(dict[str, object], raw_entry)
        path = entry.get("path")
        digest = entry.get("sha256")
        size = entry.get("size")
        mode = entry.get("mode")
        if not isinstance(path, str) or not isinstance(digest, str):
            raise DeployError("В manifest отсутствует путь или SHA-256.")
        _ = _safe_member_path(path)
        if path in {MANIFEST_NAME, BOOTSTRAP_NAME, DEPLOY_STATE_NAME}:
            raise DeployError("Manifest содержит зарезервированное имя файла.")
        if path in seen_paths:
            raise DeployError(f"Повторный путь в manifest: {path}.")
        if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise DeployError(f"Некорректный SHA-256 для {path}.")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise DeployError(f"Некорректный размер файла {path}.")
        if (
            not isinstance(mode, int)
            or isinstance(mode, bool)
            or mode not in {0o644, 0o755}
        ):
            raise DeployError(f"Некорректные права файла {path}.")
        seen_paths.add(path)
        entries.append({"path": path, "sha256": digest, "size": size, "mode": mode})
    return {"files": entries}


def _load_manifest(path: Path) -> tuple[Manifest, bytes]:
    raw = path.read_bytes()
    return _manifest_from_bytes(raw), raw


def _sha256(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as file:
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _is_legacy_python_cache(relative: str) -> bool:
    path = PurePosixPath(relative)
    return "__pycache__" in path.parts and path.suffix == ".pyc"


def _is_shared_environment_link(release: Path, path: Path) -> bool:
    if path.relative_to(release).as_posix() != "web/.env":
        return False
    shared_environment = release.parent.parent / "shared" / "workbench.env"
    try:
        target = path.resolve(strict=True)
        shared_target = shared_environment.resolve(strict=True)
    except OSError:
        return False
    return (
        not shared_environment.is_symlink()
        and shared_environment.is_file()
        and stat.S_IMODE(shared_environment.stat().st_mode) == 0o600
        and target == shared_target
    )


def _verify_legacy_release(release: Path) -> None:
    manifest_path = release / "manifest.sha256"
    expected: dict[str, str] = {}
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        if len(line) < 67 or line[64:66] != "  ":
            raise DeployError("Legacy manifest.sha256 имеет неверный формат.")
        digest = line[:64]
        relative = line[66:].removeprefix("./")
        _ = _safe_member_path(relative)
        if re.fullmatch(r"[0-9a-f]{64}", digest) is None or relative in expected:
            raise DeployError("Legacy manifest.sha256 содержит неверную запись.")
        expected[relative] = digest
    actual: set[str] = set()
    for path in release.rglob("*"):
        relative = path.relative_to(release).as_posix()
        if path.is_symlink():
            is_expected_environment = (
                relative == "web/.env"
                and relative not in expected
                and _is_shared_environment_link(release, path)
            )
            if is_expected_environment:
                continue
            raise DeployError(f"В release обнаружена символическая ссылка: {path}.")
        if not path.is_file() or relative == "manifest.sha256":
            continue
        if relative == DEPLOY_STATE_NAME and relative not in expected:
            continue
        if relative not in expected and _is_legacy_python_cache(relative):
            continue
        actual.add(relative)
    if actual != set(expected):
        raise DeployError("Состав legacy release не совпадает с manifest.sha256.")
    for relative, expected_digest in expected.items():
        digest, _ = _sha256(release / Path(*PurePosixPath(relative).parts))
        if digest != expected_digest:
            raise DeployError(f"Legacy SHA-256 не совпадает: {relative}.")


def _verify_release(release: Path) -> Manifest | None:
    if not release.is_dir() or release.is_symlink():
        raise DeployError(f"Release отсутствует или небезопасен: {release}.")
    if not (release / MANIFEST_NAME).is_file():
        if (release / "manifest.sha256").is_file():
            _verify_legacy_release(release)
            return None
        raise DeployError("В release отсутствует распознаваемый manifest.")
    manifest, _ = _load_manifest(release / MANIFEST_NAME)
    expected_paths = {entry["path"] for entry in manifest["files"]}
    actual_paths: set[str] = set()
    for path in release.rglob("*"):
        if path.is_symlink():
            raise DeployError(f"В release обнаружена символическая ссылка: {path}.")
        if path.is_file():
            relative = path.relative_to(release).as_posix()
            if relative not in {MANIFEST_NAME, DEPLOY_STATE_NAME}:
                actual_paths.add(relative)
    if actual_paths != expected_paths:
        raise DeployError("Состав staged release не совпадает с manifest.")
    for entry in manifest["files"]:
        path = release / Path(*PurePosixPath(entry["path"]).parts)
        digest, size = _sha256(path)
        if digest != entry["sha256"] or size != entry["size"]:
            raise DeployError(f"SHA-256 или размер не совпадает: {entry['path']}.")
    return manifest


def _extract_archive(archive: Path, destination: Path) -> Manifest:
    try:
        if archive.stat().st_size > MAX_RELEASE_BYTES:
            raise DeployError("ZIP-архив превышает допустимый размер.")
        with zipfile.ZipFile(archive) as bundle:
            infos = bundle.infolist()
            if len(infos) > MAX_FILE_COUNT + 2:
                raise DeployError("В ZIP слишком много файлов.")
            names = [info.filename for info in infos]
            if len(names) != len(set(names)):
                raise DeployError("В ZIP есть повторяющиеся имена файлов.")
            for info in infos:
                _ = _safe_member_path(info.filename)
                if info.is_dir() or info.flag_bits & 0x1:
                    raise DeployError("ZIP содержит директорию или зашифрованный файл.")
                file_type = stat.S_IFMT(info.external_attr >> 16)
                if file_type not in {0, stat.S_IFREG}:
                    raise DeployError("ZIP содержит не обычный файл.")
            try:
                manifest_info = bundle.getinfo(MANIFEST_NAME)
                if manifest_info.file_size > MAX_MANIFEST_BYTES:
                    raise DeployError("Manifest превышает допустимый размер.")
                manifest_raw = bundle.read(manifest_info)
                bootstrap = bundle.getinfo(BOOTSTRAP_NAME)
            except KeyError as error:
                raise DeployError(
                    "В ZIP отсутствует manifest или bootstrap."
                ) from error
            if bootstrap.file_size > MAX_MANIFEST_BYTES:
                raise DeployError("Bootstrap в ZIP превышает допустимый размер.")
            manifest = _manifest_from_bytes(manifest_raw)
            entries = {entry["path"]: entry for entry in manifest["files"]}
            expected_names = set(entries) | {MANIFEST_NAME, BOOTSTRAP_NAME}
            if set(names) != expected_names:
                raise DeployError("Состав ZIP не совпадает с manifest.")
            total_size = sum(entry["size"] for entry in manifest["files"])
            if total_size > MAX_RELEASE_BYTES:
                raise DeployError("Размер release превышает допустимый предел.")
            _ = destination.mkdir(parents=True, exist_ok=False)
            for entry in manifest["files"]:
                info = bundle.getinfo(entry["path"])
                if info.file_size != entry["size"]:
                    raise DeployError(f"Размер в ZIP не совпадает: {entry['path']}.")
                target = destination.joinpath(*PurePosixPath(entry["path"]).parts)
                _ = target.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                size = 0
                with bundle.open(info) as source, target.open("xb") as output:
                    while chunk := source.read(1024 * 1024):
                        size += len(chunk)
                        if size > entry["size"]:
                            raise DeployError(
                                f"Файл ZIP больше manifest: {entry['path']}."
                            )
                        digest.update(chunk)
                        _ = output.write(chunk)
                if size != entry["size"] or digest.hexdigest() != entry["sha256"]:
                    raise DeployError(
                        f"SHA-256 или размер не совпадает: {entry['path']}."
                    )
                _ = target.chmod(entry["mode"])
            _ = (destination / MANIFEST_NAME).write_bytes(manifest_raw)
            return manifest
    except zipfile.BadZipFile as error:
        raise DeployError("ZIP-архив повреждён.") from error


def _queue_is_idle(queue_url: str) -> bool | None:
    try:
        parsed_url = urlsplit(queue_url)
        if (
            parsed_url.scheme != "http"
            or parsed_url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed_url.port is None
            or parsed_url.username is not None
            or parsed_url.password is not None
            or parsed_url.path != "/queue"
            or parsed_url.query
            or parsed_url.fragment
        ):
            return None
    except ValueError:
        return None
    request = urllib.request.Request(queue_url, headers={"Accept": "application/json"})
    try:
        with cast(HTTPResponse, urllib.request.urlopen(request, timeout=5)) as response:
            raw = response.read(1024 * 1024 + 1)
    except (TimeoutError, OSError, ValueError, urllib.error.URLError):
        return None
    if len(raw) > 1024 * 1024:
        return None
    try:
        payload = cast(object, json.loads(raw))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    queue = cast(dict[str, object], payload)
    running = queue.get("queue_running")
    pending = queue.get("queue_pending")
    if not isinstance(running, list) or not isinstance(pending, list):
        return None
    return not running and not pending


def _current_release(root: Path) -> str | None:
    current = root / "current"
    if not current.is_symlink():
        if current.exists():
            raise DeployError(
                "current существует, но не является символической ссылкой."
            )
        return None
    target = current.resolve(strict=True)
    releases_root = (root / "releases").resolve(strict=True)
    if target.parent != releases_root:
        raise DeployError("current указывает за пределы каталога releases.")
    return _release_id(target.name)


def _set_current(root: Path, release_id: str) -> None:
    release_id = _release_id(release_id)
    release = root / "releases" / release_id
    if not release.is_dir() or release.is_symlink():
        raise DeployError(f"Release не найден: {release_id}.")
    temporary = root / f".current-{release_id}.new"
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(Path("releases") / release_id)
    os.replace(temporary, root / "current")


@contextmanager
def _deploy_lock(root: Path) -> Generator[None, None, None]:
    _ = root.mkdir(parents=True, exist_ok=True)
    lock_path = root / ".deploy.lock"
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise DeployError("Другой ZIP-деплой уже выполняется.") from error
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        _ = os.close(descriptor)


def stage_release(
    root: Path, release_id: str, archive: Path, expected_archive_sha256: str
) -> str:
    release_id = _release_id(release_id)
    if re.fullmatch(r"[0-9a-f]{64}", expected_archive_sha256) is None:
        raise DeployError("Некорректный SHA-256 ZIP-архива.")
    staging_root = root / "staging"
    releases_root = root / "releases"
    _ = staging_root.mkdir(parents=True, exist_ok=True)
    _ = releases_root.mkdir(parents=True, exist_ok=True)
    archive = archive.resolve(strict=True)
    if archive.parent != staging_root.resolve(strict=True):
        raise DeployError("ZIP должен находиться в каталоге staging.")
    archive_digest, _ = _sha256(archive)
    if archive_digest != expected_archive_sha256:
        raise DeployError("SHA-256 переданного ZIP не совпадает с локальным.")
    release = releases_root / release_id
    with _deploy_lock(root):
        if release.exists():
            _ = _verify_release(release)
            archive.unlink(missing_ok=True)
            return "already-staged"
        temporary = Path(tempfile.mkdtemp(prefix=f".{release_id}-", dir=staging_root))
        _ = temporary.rmdir()
        try:
            _ = _extract_archive(archive, temporary)
            if not (temporary / "scripts" / "deploy_workbench_remote.py").is_file():
                raise DeployError("Release не содержит удалённый deploy helper.")
            os.replace(temporary, release)
            archive.unlink()
        except Exception:
            if temporary.exists():
                shutil.rmtree(temporary)
            raise
    return "staged"


def _deferred_queue_status(queue_idle: bool | None) -> str:
    return "deferred-queue-busy" if queue_idle is False else "deferred-queue-unknown"


def activate_release(
    root: Path, release_id: str, queue_check: Callable[[], bool | None]
) -> str:
    release_id = _release_id(release_id)
    with _deploy_lock(root):
        release = root / "releases" / release_id
        _ = _verify_release(release)
        previous = _current_release(root)
        if previous == release_id:
            return "already-current"
        if previous is not None:
            _ = _verify_release(root / "releases" / previous)
        queue_idle = queue_check()
        if queue_idle is not True:
            return _deferred_queue_status(queue_idle)
        state: DeployState = {
            "release": release_id,
            "previous": previous,
            "activated_at": datetime.now(UTC).isoformat(),
        }
        state_path = release / DEPLOY_STATE_NAME
        temporary_state = release / f".{DEPLOY_STATE_NAME}.new"
        _ = temporary_state.write_text(
            json.dumps(state, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary_state, state_path)
        _set_current(root, release_id)
    return "activated"


def rollback_release(root: Path, queue_check: Callable[[], bool | None]) -> str:
    with _deploy_lock(root):
        current_id = _current_release(root)
        if current_id is None:
            raise DeployError("Нет активного release для отката.")
        current = root / "releases" / current_id
        _ = _verify_release(current)
        try:
            state_value = cast(
                object,
                json.loads((current / DEPLOY_STATE_NAME).read_text(encoding="utf-8")),
            )
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as error:
            raise DeployError(
                "Не удалось прочитать состояние активного release."
            ) from error
        if not isinstance(state_value, dict):
            raise DeployError("Некорректное состояние активного release.")
        state = cast(dict[str, object], state_value)
        state_release = state.get("release", state.get("release_id"))
        if state_release != current_id:
            raise DeployError("Состояние deploy не соответствует current release.")
        previous = state.get("previous", state.get("previous_release"))
        if previous is None:
            raise DeployError("Для активного release нет сохранённого предыдущего.")
        if not isinstance(previous, str):
            raise DeployError("Некорректный идентификатор предыдущего release.")
        previous = _release_id(previous)
        _ = _verify_release(root / "releases" / previous)
        queue_idle = queue_check()
        if queue_idle is not True:
            return _deferred_queue_status(queue_idle)
        _set_current(root, previous)
    return "rolled-back"


def _parse_arguments(argv: Sequence[str] | None = None) -> RemoteArguments:
    parser = argparse.ArgumentParser(
        description="Удалённая часть ZIP-деплоя мастерской"
    )
    _ = parser.add_argument("--root", type=Path, required=True)
    _ = parser.add_argument("--queue-url", required=True)
    subparsers = parser.add_subparsers(dest="action", required=True)
    stage_parser = subparsers.add_parser("stage")
    _ = stage_parser.add_argument("--release-id", required=True)
    _ = stage_parser.add_argument("--archive", type=Path, required=True)
    _ = stage_parser.add_argument("--archive-sha256", required=True)
    activate_parser = subparsers.add_parser("activate")
    _ = activate_parser.add_argument("--release-id", required=True)
    _ = activate_parser.add_argument("--archive", type=Path)
    rollback_parser = subparsers.add_parser("rollback")
    _ = rollback_parser.add_argument("--release-id")
    _ = rollback_parser.add_argument("--archive", type=Path)
    raw = parser.parse_args(argv)
    action = cast(Literal["stage", "activate", "rollback"], raw.action)
    return RemoteArguments(
        root=cast(Path, raw.root),
        queue_url=cast(str, raw.queue_url),
        action=action,
        release_id=cast(str | None, getattr(raw, "release_id", None)),
        archive=cast(Path | None, getattr(raw, "archive", None)),
        archive_sha256=cast(str | None, getattr(raw, "archive_sha256", None)),
    )


def main(argv: Sequence[str] | None = None) -> int:
    try:
        arguments = _parse_arguments(argv)
        root_value = str(arguments.root)
        if (
            not arguments.root.is_absolute()
            or ".." in arguments.root.parts
            or re.fullmatch(r"/[A-Za-z0-9._/-]+", root_value) is None
        ):
            raise DeployError("Remote root должен быть абсолютным безопасным путём.")
        if arguments.action == "stage":
            if (
                arguments.release_id is None
                or arguments.archive is None
                or arguments.archive_sha256 is None
            ):
                raise DeployError("Для staging нужны release ID, ZIP и SHA-256.")
            status = stage_release(
                arguments.root,
                arguments.release_id,
                arguments.archive,
                arguments.archive_sha256,
            )
            payload = {"status": status, "release_id": arguments.release_id}
        elif arguments.action == "activate":
            if arguments.release_id is None:
                raise DeployError("Для активации нужен release ID.")
            status = activate_release(
                arguments.root,
                arguments.release_id,
                lambda: _queue_is_idle(arguments.queue_url),
            )
            payload = {"status": status, "release_id": arguments.release_id}
        else:
            status = rollback_release(
                arguments.root, lambda: _queue_is_idle(arguments.queue_url)
            )
            payload = {"status": status}
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return 0
    except (DeployError, OSError, zipfile.BadZipFile) as error:
        print(
            json.dumps({"status": "error", "message": str(error)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
