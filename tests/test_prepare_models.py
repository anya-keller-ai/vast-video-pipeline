import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prepare-models.sh"


@pytest.mark.parametrize("mode", ["mismatch", "read_error", "download_error", "ok"])
def test_prepare_models_preserves_failures(tmp_path: Path, mode: str) -> None:
    tools = tmp_path / "bin"
    tools.mkdir()
    commands = {
        "stat": "import os, sys\nprint(os.stat(sys.argv[-1]).st_size)\n",
        "hf": (
            "import os, sys\nfrom pathlib import Path\n"
            "mode = os.environ['TEST_MODE']\nsource = sys.argv[3]\n"
            "if source == 'a' and mode == 'download_error': sys.exit(7)\n"
            "path = Path(sys.argv[-1]) / source\n"
            "path.write_bytes(b'bad' if source == 'a' and mode == 'mismatch' "
            "else source.encode() * 3)\n"
        ),
        "sha256sum": (
            "import hashlib, os, sys\nvalue = sys.stdin.buffer.read()\n"
            "if value == b'aaa' and os.environ['TEST_MODE'] == 'read_error': "
            "sys.exit(1)\n"
            "print(hashlib.sha256(value).hexdigest(), ' -')\n"
        ),
    }
    for name, body in commands.items():
        path = tools / name
        path.write_text(f"#!/usr/bin/env python3\n{body}")
        path.chmod(0o755)
    models = tmp_path / "models"
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "models": [
                    {
                        "id": name,
                        "repository": "test/repo",
                        "revision": "test-revision",
                        "source": name,
                        "target": f"weights/{name}",
                        "bytes": 3,
                        "sha256": hashlib.sha256(name.encode() * 3).hexdigest(),
                    }
                    for name in ("a", "b")
                ]
            }
        )
    )
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True,
        encoding="utf-8",
        timeout=15,
        check=False,
        env={
            **os.environ,
            "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
            "MANIFEST_PATH": str(manifest),
            "MODEL_ROOT": str(models),
            "STAGING_ROOT": str(models / ".staging"),
            "HF_CACHE_ROOT": str(models / ".hf-cache"),
            "MIN_FREE_BYTES": "0",
            "MODEL_DOWNLOAD_JOBS": "2",
            "TEST_MODE": mode,
        },
    )
    stage = models / ".staging"
    assert (models / "weights/b").read_bytes() == b"bbb", result.stderr
    if mode == "ok":
        assert result.returncode == 0
        assert (models / "weights/a").read_bytes() == b"aaa"
        assert not (stage / "a").exists()
        return
    assert result.returncode != 0
    assert (stage / "last-failures.txt").read_text() == "a\n"
    assert not (models / "weights/a").exists()
    if mode == "mismatch":
        assert (stage / "a").read_bytes() == b"bad"
        assert "MODEL_ERROR a: SHA-256 не совпадает" in result.stderr
        assert hashlib.sha256(b"bad").hexdigest() in result.stderr
        assert hashlib.sha256(b"aaa").hexdigest() in result.stderr
    elif mode == "read_error":
        assert (stage / "a").read_bytes() == b"aaa"
        assert "MODEL_ERROR a: Не удалось прочитать файл" in result.stderr
    else:
        assert "MODEL_ERROR a: Скачивание с Hugging Face" in result.stderr
