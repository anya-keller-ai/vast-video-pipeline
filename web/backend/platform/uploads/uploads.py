from __future__ import annotations

import asyncio
import shutil
import stat
import uuid
import zipfile
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from ..config import Settings

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".webm", ".m4v"})
AUDIO_EXTENSIONS = frozenset({".wav", ".mp3", ".flac", ".m4a", ".ogg", ".aac"})
UPLOAD_CHUNK_BYTES = 1024 * 1024
_BUNDLE_TOO_LARGE = "Архив больше допустимого лимита."


@dataclass(frozen=True, slots=True)
class UploadedFile:
    id: str
    filename: str
    path: Path
    kind: str

    @property
    def comfyui_filename(self) -> str:
        """Return the physical basename ComfyUI expects in its input directory."""
        return self.path.name


class UploadStore:
    def __init__(self, settings: Settings) -> None:
        self._settings: Settings = settings
        self._files: dict[str, UploadedFile] = {}

    async def store(
        self,
        upload_id: str,
        original_name: str,
        content_length: int | None,
        chunks: AsyncIterator[bytes],
    ) -> UploadedFile:
        normalized_id = _normalize_upload_id(upload_id)
        filename = _safe_original_name(original_name)
        extension = Path(filename).suffix.lower()
        kind = _file_kind(extension)
        self._settings.input_root.mkdir(parents=True, exist_ok=True)
        target = self._settings.input_root / f"workbench-{normalized_id}{extension}"

        available_bytes = shutil.disk_usage(self._settings.input_root).free
        if (
            content_length is not None
            and content_length + self._settings.min_free_bytes > available_bytes
        ):
            raise InsufficientStorageError(
                "Недостаточно места на диске с учётом системного резерва."
            )

        written_bytes = 0
        try:
            with target.open("xb") as output:
                async for chunk in chunks:
                    if (
                        len(chunk) + self._settings.min_free_bytes
                        > shutil.disk_usage(self._settings.input_root).free
                    ):
                        raise InsufficientStorageError(
                            "Достигнут резерв свободного места на диске."
                        )
                    written_bytes += len(chunk)
                    _ = await asyncio.to_thread(output.write, chunk)
        except FileExistsError as error:
            raise ValueError("Файл с таким upload ID уже существует.") from error
        except Exception:
            target.unlink(missing_ok=True)
            raise

        if written_bytes == 0:
            target.unlink(missing_ok=True)
            raise ValueError("Нельзя загрузить пустой файл.")
        if content_length is not None and written_bytes != content_length:
            target.unlink(missing_ok=True)
            raise ValueError("Получен неполный файл загрузки.")

        uploaded = UploadedFile(normalized_id, target.name, target, kind)
        self._files[normalized_id] = uploaded
        return uploaded

    def get(self, upload_id: str) -> UploadedFile:
        normalized_id = _normalize_upload_id(upload_id)
        uploaded = self._files.get(normalized_id)
        if uploaded is None:
            raise KeyError("Загруженный файл не найден; выбери и загрузи его повторно.")
        return uploaded

    def discard(self, upload_id: str) -> None:
        normalized_id = _normalize_upload_id(upload_id)
        uploaded = self._files.pop(normalized_id, None)
        if uploaded is not None:
            uploaded.path.unlink(missing_ok=True)

    def discard_many(self, upload_ids: set[str]) -> None:
        for upload_id in upload_ids:
            self.discard(upload_id)

    async def store_bundle(
        self,
        content_length: int | None,
        chunks: AsyncIterator[bytes],
    ) -> list[UploadedFile]:
        """Streams a ZIP of input files to disk and extracts them into the store."""
        limit = self._settings.upload_bundle_max_bytes
        if content_length is not None and content_length > limit:
            raise BundleTooLargeError(_BUNDLE_TOO_LARGE)
        self._settings.input_root.mkdir(parents=True, exist_ok=True)
        archive_path = self._settings.input_root / f"bundle-{uuid.uuid4().hex}.zip"
        try:
            written_bytes = 0
            with archive_path.open("xb") as output:
                async for chunk in chunks:
                    written_bytes += len(chunk)
                    if written_bytes > limit:
                        raise BundleTooLargeError(_BUNDLE_TOO_LARGE)
                    self._ensure_free_space(len(chunk))
                    _ = await asyncio.to_thread(output.write, chunk)
            if written_bytes == 0:
                raise ValueError("Нельзя загрузить пустой архив.")
            if content_length is not None and written_bytes != content_length:
                raise ValueError("Получен неполный архив загрузки.")
            return await asyncio.to_thread(self._extract_bundle, archive_path)
        finally:
            archive_path.unlink(missing_ok=True)

    def _ensure_free_space(self, needed_bytes: int) -> None:
        free_bytes = shutil.disk_usage(self._settings.input_root).free
        if needed_bytes + self._settings.min_free_bytes > free_bytes:
            raise InsufficientStorageError(
                "Достигнут резерв свободного места на диске."
            )

    def _extract_bundle(self, archive_path: Path) -> list[UploadedFile]:
        extracted: list[UploadedFile] = []
        try:
            with zipfile.ZipFile(archive_path) as bundle:
                members = _validated_members(bundle.infolist())
                total_bytes = sum(info.file_size for info, _, _ in members)
                self._ensure_free_space(total_bytes)
                for info, name, extension in members:
                    upload_id = uuid.uuid4().hex
                    target = self._settings.input_root / (
                        f"workbench-{upload_id}{extension}"
                    )
                    with bundle.open(info) as source, target.open("xb") as output:
                        shutil.copyfileobj(source, output, UPLOAD_CHUNK_BYTES)
                    uploaded = UploadedFile(
                        upload_id, name, target, _file_kind(extension)
                    )
                    self._files[upload_id] = uploaded
                    extracted.append(uploaded)
        except Exception:
            for uploaded in extracted:
                self.discard(uploaded.id)
            raise
        return extracted


def _normalize_upload_id(upload_id: str) -> str:
    try:
        return uuid.UUID(upload_id).hex
    except (ValueError, AttributeError) as error:
        raise ValueError("Upload id must be a UUID.") from error


def _safe_original_name(original_name: str) -> str:
    safe_name = Path(unquote(original_name)).name
    extension = Path(safe_name).suffix.lower()
    if extension not in IMAGE_EXTENSIONS | VIDEO_EXTENSIONS | AUDIO_EXTENSIONS:
        raise ValueError(
            "Поддерживаются изображения JPG/PNG/WebP, видео MP4/WebM/MOV "
            "и аудио WAV/MP3/FLAC/M4A/OGG/AAC."
        )
    return safe_name


def _file_kind(extension: str) -> str:
    if extension in IMAGE_EXTENSIONS:
        return "image"
    return "audio" if extension in AUDIO_EXTENSIONS else "video"


class InsufficientStorageError(Exception):
    pass


class BundleTooLargeError(Exception):
    pass


def _validated_members(
    infos: list[zipfile.ZipInfo],
) -> list[tuple[zipfile.ZipInfo, str, str]]:
    members: list[tuple[zipfile.ZipInfo, str, str]] = []
    names: set[str] = set()
    for info in infos:
        mode = info.external_attr >> 16
        if info.is_dir():
            raise ValueError("ZIP содержит каталоги; клади файлы в корень архива.")
        if info.flag_bits & 0x1:
            raise ValueError("ZIP содержит зашифрованные файлы.")
        file_type = stat.S_IFMT(mode)
        if file_type not in {0, stat.S_IFREG}:
            raise ValueError("ZIP содержит не обычный файл.")
        if info.file_size == 0:
            raise ValueError("ZIP содержит пустой файл.")
        name = _bundle_member_name(info.filename)
        if name in names:
            raise ValueError("В ZIP есть повторяющиеся имена файлов.")
        names.add(name)
        members.append((info, name, Path(name).suffix.lower()))
    if not members:
        raise ValueError("ZIP пуст.")
    return members


def _bundle_member_name(raw_name: str) -> str:
    if "\\" in raw_name or raw_name.startswith("/"):
        raise ValueError("Небезопасный путь в ZIP.")
    parts = PurePosixPath(raw_name).parts
    if len(parts) != 1 or parts[0] in {".", ".."}:
        raise ValueError("ZIP поддерживает только файлы в корне архива.")
    return _safe_original_name(parts[0])
