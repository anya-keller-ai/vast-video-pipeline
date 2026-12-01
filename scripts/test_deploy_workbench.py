from __future__ import annotations

import hashlib
import json
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts.deploy_workbench import (
    create_archive,
    select_release_paths,
    should_include,
)
from scripts.deploy_workbench_remote import (
    BOOTSTRAP_NAME,
    MANIFEST_NAME,
    DeployError,
    _deploy_lock,
    _extract_archive,
    _queue_is_idle,
    activate_release,
    rollback_release,
    stage_release,
)

REMOTE_HELPER = "scripts/deploy_workbench_remote.py"
RELEASE_ID = "20261128T130834Z-0123456789ab"


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        return self.body if size < 0 else self.body[:size]


def write_test_archive(
    archive: Path, files: dict[str, bytes], bad_sha: bool = False
) -> None:
    payload_files = {**files, REMOTE_HELPER: b"remote helper"}
    manifest_files = []
    for name, data in payload_files.items():
        manifest_files.append(
            {
                "path": name,
                "sha256": "0" * 64 if bad_sha else hashlib.sha256(data).hexdigest(),
                "size": len(data),
                "mode": 0o644,
            }
        )
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, data in payload_files.items():
            bundle.writestr(name, data)
        bundle.writestr(
            MANIFEST_NAME,
            json.dumps({"files": manifest_files}, sort_keys=True),
        )
        bundle.writestr(
            BOOTSTRAP_NAME, "from scripts.deploy_workbench_remote import main\n"
        )


def create_release(root: Path, release_id: str, filename: str) -> Path:
    release = root / "releases" / release_id
    release.mkdir(parents=True)
    data = f"content for {release_id}".encode()
    (release / filename).write_bytes(data)
    manifest = {
        "files": [
            {
                "path": filename,
                "sha256": hashlib.sha256(data).hexdigest(),
                "size": len(data),
                "mode": 0o644,
            }
        ]
    }
    (release / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    return release


class ReleaseSelectionTests(unittest.TestCase):
    def test_excludes_local_secrets_and_user_assets_but_keeps_runtime_files(
        self,
    ) -> None:
        candidates = [
            REMOTE_HELPER,
            "config/models.lock.json",
            "web/.env.example",
            "web/.env",
            ".aws/credentials",
            "id_ed25519",
            "service-account.json",
            "web/dist/index.html",
            "web/dist/assets/logo.png",
            "models/checkpoint.safetensors",
            "reference.mp4",
            "outputs/result.mp4",
            "inputs/reference.png",
            "CONTEXT.md",
            "README.md",
            "misc/user-data.json",
            "specs/private.md",
            ".hallmark/session.json",
            ".vite/cache.json",
            "scripts/test_deploy_workbench.py",
            "web/e2e/flow.spec.ts",
        ]
        self.assertEqual(
            select_release_paths(candidates),
            (
                "config/models.lock.json",
                REMOTE_HELPER,
                "web/.env.example",
                "web/dist/assets/logo.png",
                "web/dist/index.html",
            ),
        )

    def test_rejects_unsafe_and_empty_relative_paths(self) -> None:
        for path in (
            "",
            ".",
            "../outside",
            "/absolute",
            "web/../outside",
            "web\\outside",
        ):
            with self.subTest(path=path):
                self.assertFalse(should_include(path))

    def test_archive_contains_manifest_and_zipapp_entrypoint(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            helper = root / REMOTE_HELPER
            helper.parent.mkdir(parents=True)
            shutil.copyfile(
                Path(__file__).with_name("deploy_workbench_remote.py"), helper
            )
            (root / "config").mkdir()
            (root / "config" / "models.lock.json").write_text("{}", encoding="utf-8")
            (root / "web" / "dist").mkdir(parents=True)
            (root / "web" / "dist" / "index.html").write_text(
                "<main/>", encoding="utf-8"
            )
            (root / "web" / "dist" / "assets").mkdir()
            (root / "web" / "dist" / "assets" / "logo.png").write_bytes(b"png")
            (root / "web").joinpath(".env.example").write_text(
                "REAL_CONNECTION=false\n", encoding="utf-8"
            )
            (root / "web").joinpath(".env").write_text("SECRET=never", encoding="utf-8")
            archive = root / "release.zip"
            metadata = create_archive(
                root,
                archive,
                [
                    REMOTE_HELPER,
                    "config/models.lock.json",
                    "web/dist/index.html",
                    "web/dist/assets/logo.png",
                    "web/.env.example",
                    "web/.env",
                ],
            )
            with zipfile.ZipFile(archive) as bundle:
                names = set(bundle.namelist())
                manifest = json.loads(bundle.read(MANIFEST_NAME))
            self.assertIn(BOOTSTRAP_NAME, names)
            self.assertIn("web/.env.example", names)
            self.assertNotIn("web/.env", names)
            self.assertEqual(metadata.file_count, 5)
            self.assertEqual(len(manifest["files"]), 5)
            self.assertRegex(metadata.release_id, r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}$")
            result = subprocess.run(
                [sys.executable, str(archive), "--help"],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn("Удалённая часть ZIP-деплоя", result.stdout)


class RemoteArchiveTests(unittest.TestCase):
    def test_extracts_and_verifies_manifest_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "bundle.zip"
            destination = root / "release"
            write_test_archive(archive, {"web/dist/index.html": b"ok"})
            manifest = _extract_archive(archive, destination)
            self.assertEqual(len(manifest["files"]), 2)
            self.assertEqual((destination / "web/dist/index.html").read_bytes(), b"ok")
            self.assertEqual(
                (destination / REMOTE_HELPER).read_bytes(), b"remote helper"
            )
            self.assertTrue((destination / MANIFEST_NAME).is_file())

    def test_rejects_path_traversal_before_writing_outside_destination(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "unsafe.zip"
            destination = root / "release"
            write_test_archive(archive, {"../outside.txt": b"bad"})
            with self.assertRaises(DeployError):
                _extract_archive(archive, destination)
            self.assertFalse((root / "outside.txt").exists())

    def test_rejects_manifest_hash_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "mismatch.zip"
            write_test_archive(archive, {"file.txt": b"payload"}, bad_sha=True)
            with self.assertRaises(DeployError):
                _extract_archive(archive, root / "release")

    def test_rejects_world_writable_manifest_mode(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "unsafe-mode.zip"
            content = b"payload"
            manifest = {
                "files": [
                    {
                        "path": "file.txt",
                        "sha256": hashlib.sha256(content).hexdigest(),
                        "size": len(content),
                        "mode": 0o777,
                    }
                ]
            }
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("file.txt", content)
                bundle.writestr(MANIFEST_NAME, json.dumps(manifest))
                bundle.writestr(BOOTSTRAP_NAME, "pass\\n")
            with self.assertRaises(DeployError):
                _extract_archive(archive, root / "release")

    def test_rejects_symlink_zip_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "symlink.zip"
            data = b"target"
            manifest = {
                "files": [
                    {
                        "path": "link",
                        "sha256": hashlib.sha256(data).hexdigest(),
                        "size": len(data),
                        "mode": 0o777,
                    }
                ]
            }
            with zipfile.ZipFile(archive, "w") as bundle:
                info = zipfile.ZipInfo("link")
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                bundle.writestr(info, data)
                bundle.writestr(MANIFEST_NAME, json.dumps(manifest))
                bundle.writestr(BOOTSTRAP_NAME, "pass\n")
            with self.assertRaises(DeployError):
                _extract_archive(archive, root / "release")

    def test_stage_checks_archive_digest_and_removes_upload_after_verification(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            staging = root / "staging"
            staging.mkdir()
            archive = staging / f"{RELEASE_ID}.zip"
            write_test_archive(archive, {"web/dist/index.html": b"ready"})
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            status = stage_release(root, RELEASE_ID, archive, digest)
            self.assertEqual(status, "staged")
            self.assertFalse(archive.exists())
            self.assertEqual(
                (root / "releases" / RELEASE_ID / "web/dist/index.html").read_bytes(),
                b"ready",
            )
            self.assertTrue((root / "releases" / RELEASE_ID / REMOTE_HELPER).is_file())

    def test_stage_rejects_transferred_archive_digest_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            staging = root / "staging"
            staging.mkdir()
            archive = staging / f"{RELEASE_ID}.zip"
            write_test_archive(archive, {"file.txt": b"payload"})
            with self.assertRaises(DeployError):
                stage_release(root, RELEASE_ID, archive, "0" * 64)
            self.assertTrue(archive.exists())


class QueueAndActivationTests(unittest.TestCase):
    def test_queue_check_distinguishes_idle_busy_and_unknown(self) -> None:
        cases = (
            (b'{"queue_running": [], "queue_pending": []}', True),
            (b'{"queue_running": [[1]], "queue_pending": []}', False),
            (b'{"queue_running": [], "queue_pending": null}', None),
            (b"not json", None),
        )
        for body, expected in cases:
            with (
                self.subTest(body=body),
                patch(
                    "scripts.deploy_workbench_remote.urllib.request.urlopen",
                    return_value=FakeResponse(body),
                ),
            ):
                self.assertIs(_queue_is_idle("http://127.0.0.1:8188/queue"), expected)
        self.assertIsNone(_queue_is_idle("file:///etc/passwd"))

    def test_active_or_unknown_queue_never_changes_current(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            create_release(root, RELEASE_ID, "index.html")
            for queue_state, expected in (
                (False, "deferred-queue-busy"),
                (None, "deferred-queue-unknown"),
            ):
                with self.subTest(queue_state=queue_state):
                    self.assertEqual(
                        activate_release(
                            root, RELEASE_ID, lambda state=queue_state: state
                        ),
                        expected,
                    )
                    self.assertFalse((root / "current").exists())

    def test_competing_deploy_lock_blocks_activation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            create_release(root, RELEASE_ID, "index.html")
            with (
                _deploy_lock(root),
                self.assertRaises(DeployError),
            ):
                activate_release(root, RELEASE_ID, lambda: True)
            self.assertFalse((root / "current").exists())

    def test_idle_queue_allows_atomic_activation_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old_id = "20261127T130834Z-0123456789ab"
            create_release(root, old_id, "index.html")
            create_release(root, RELEASE_ID, "index.html")
            (root / "current").symlink_to(Path("releases") / old_id)
            self.assertEqual(
                activate_release(root, RELEASE_ID, lambda: True), "activated"
            )
            self.assertEqual((root / "current").resolve().name, RELEASE_ID)
            self.assertEqual(rollback_release(root, lambda: True), "rolled-back")
            self.assertEqual((root / "current").resolve().name, old_id)

    def test_activation_verifies_legacy_runtime_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            legacy_id = "20261128T130834-workbench"
            legacy = root / "releases" / legacy_id
            legacy.mkdir(parents=True)
            shared_env = root / "shared" / "workbench.env"
            shared_env.parent.mkdir()
            shared_env.write_text("REAL_CONNECTION=true\n", encoding="utf-8")
            _ = shared_env.chmod(0o600)
            env_link = legacy / "web" / ".env"
            _ = env_link.parent.mkdir(parents=True)
            env_link.symlink_to(shared_env)

            legacy_files = {
                "web/index.html": b"legacy",
                "deploy-state.json": b'{"release":"legacy"}\n',
            }
            manifest_lines = []
            for relative, content in legacy_files.items():
                path = legacy / relative
                _ = path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
                digest = hashlib.sha256(content).hexdigest()
                manifest_lines.append(f"{digest}  ./{relative}")
            (legacy / "manifest.sha256").write_text(
                "\n".join(manifest_lines) + "\n", encoding="utf-8"
            )
            cache = (
                legacy / "web" / "backend" / "__pycache__" / "server.cpython-312.pyc"
            )
            _ = cache.parent.mkdir(parents=True)
            cache.write_bytes(b"runtime bytecode")

            create_release(root, RELEASE_ID, "index.html")
            (root / "current").symlink_to(Path("releases") / legacy_id)
            self.assertEqual(
                activate_release(root, RELEASE_ID, lambda: True), "activated"
            )
            self.assertEqual((root / "current").resolve().name, RELEASE_ID)

    def test_legacy_verifier_rejects_unsafe_env_symlink_and_extra_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release_id = "20261128T130834-workbench"
            release = root / "releases" / release_id
            release.mkdir(parents=True)
            content = b"legacy"
            legacy_file = release / "web" / "index.html"
            _ = legacy_file.parent.mkdir(parents=True)
            legacy_file.write_bytes(content)
            digest = hashlib.sha256(content).hexdigest()
            (release / "manifest.sha256").write_text(
                f"{digest}  ./web/index.html\n", encoding="utf-8"
            )

            shared = root / "shared"
            shared.mkdir()
            allowed_env = shared / "workbench.env"
            allowed_env.write_text("REAL_CONNECTION=true\n", encoding="utf-8")
            _ = allowed_env.chmod(0o600)
            outside_env = root / "outside.env"
            outside_env.write_text("REAL_CONNECTION=false\n", encoding="utf-8")
            (release / "web" / ".env").symlink_to(outside_env)
            create_release(root, RELEASE_ID, "index.html")
            (root / "current").symlink_to(Path("releases") / release_id)
            with self.assertRaises(DeployError):
                activate_release(root, RELEASE_ID, lambda: True)

            (release / "web" / ".env").unlink()
            (release / "unexpected.bin").write_bytes(b"untracked")
            with self.assertRaises(DeployError):
                activate_release(root, RELEASE_ID, lambda: True)

    def test_legacy_verifier_rejects_modified_manifest_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release_id = "20261128T130834-workbench"
            release = root / "releases" / release_id
            release.mkdir(parents=True)
            legacy_file = release / "web" / "index.html"
            _ = legacy_file.parent.mkdir(parents=True)
            legacy_file.write_bytes(b"original")
            digest = hashlib.sha256(b"original").hexdigest()
            (release / "manifest.sha256").write_text(
                f"{digest}  ./web/index.html\n", encoding="utf-8"
            )
            legacy_file.write_bytes(b"modified")
            create_release(root, RELEASE_ID, "index.html")
            (root / "current").symlink_to(Path("releases") / release_id)
            with self.assertRaises(DeployError):
                activate_release(root, RELEASE_ID, lambda: True)

    def test_rollback_verifies_legacy_sha256sum_release(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            legacy_id = "20261128T130834-workbench"
            legacy = root / "releases" / legacy_id
            legacy.mkdir(parents=True)
            legacy_file = legacy / "web" / "index.html"
            legacy_file.parent.mkdir()
            legacy_file.write_bytes(b"legacy")
            legacy_digest = hashlib.sha256(b"legacy").hexdigest()
            (legacy / "manifest.sha256").write_text(
                f"{legacy_digest}  ./web/index.html\n", encoding="utf-8"
            )
            active = create_release(root, RELEASE_ID, "index.html")
            (active / "deploy-state.json").write_text(
                json.dumps({"release": RELEASE_ID, "previous": legacy_id}),
                encoding="utf-8",
            )
            (root / "current").symlink_to(Path("releases") / RELEASE_ID)
            self.assertEqual(rollback_release(root, lambda: True), "rolled-back")
            self.assertEqual((root / "current").resolve().name, legacy_id)

    def test_rollback_is_deferred_for_busy_queue(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old_id = "20261127T130834Z-0123456789ab"
            create_release(root, old_id, "index.html")
            release = create_release(root, RELEASE_ID, "index.html")
            (release / "deploy-state.json").write_text(
                json.dumps({"release_id": RELEASE_ID, "previous_release": old_id}),
                encoding="utf-8",
            )
            (root / "current").symlink_to(Path("releases") / RELEASE_ID)
            self.assertEqual(
                rollback_release(root, lambda: False), "deferred-queue-busy"
            )
            self.assertEqual((root / "current").resolve().name, RELEASE_ID)


if __name__ == "__main__":
    unittest.main()
