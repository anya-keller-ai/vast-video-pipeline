"""Strict Layering rules of web/backend: see specs/strict-layering.md."""

from __future__ import annotations

import ast
import unittest
from dataclasses import dataclass
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ("web", "backend")
LAYERS = ("platform", "features", "application")
APPLICATION_MODULE = "entry"
LAYER_MARKER = "__layer__"
TESTING_CONTRACT = "testing"
# Package files at web/backend/ that only start the application.
ENTRY_FILES = ("__init__.py", "__main__.py")


@dataclass(frozen=True, slots=True)
class Owner:
    layer: str
    module: str


@dataclass(frozen=True, slots=True)
class SourceFile:
    """A Python file of the backend package, path relative to web/backend."""

    path: tuple[str, ...]
    source: str


def owner_of(path: tuple[str, ...]) -> Owner | None:
    if len(path) == 1:
        is_entry = path[0] in ENTRY_FILES
        return Owner("application", APPLICATION_MODULE) if is_entry else None
    layer = path[0]
    if layer not in LAYERS:
        return None
    if layer == "application":
        return Owner(layer, APPLICATION_MODULE) if len(path) == 2 else None
    if len(path) == 2:
        return Owner(layer, LAYER_MARKER) if path[1] == "__init__.py" else None
    return Owner(layer, path[1])


def resolve_import(
    path: tuple[str, ...], node: ast.ImportFrom
) -> tuple[str, ...] | None:
    """Returns the imported path relative to web.backend; None for external code."""
    if node.level == 0:
        parts = tuple((node.module or "").split("."))
        if parts[: len(PACKAGE)] != PACKAGE:
            return None
        return parts[len(PACKAGE) :]
    package = list(path[:-1])
    for _ in range(node.level - 1):
        if not package:
            raise ValueError(f"{'/'.join(path)}: relative import beyond web/backend")
        package.pop()
    return tuple(package) + tuple(filter(None, (node.module or "").split(".")))


def is_public_target(
    target: tuple[str, ...], owner: Owner, source_is_test: bool
) -> bool:
    if owner.layer == "application":
        return True
    module_root = (owner.layer, owner.module)
    if target == module_root:
        return True
    return source_is_test and target == (*module_root, TESTING_CONTRACT)


def find_layering_violations(files: list[SourceFile]) -> list[str]:
    violations: list[str] = []
    edges: dict[Owner, set[Owner]] = {}
    for file in files:
        name = "/".join(file.path)
        source = owner_of(file.path)
        if source is None:
            violations.append(f"{name}: файл вне схемы <layer>/<module>/")
            continue
        is_test = file.path[-1].startswith("test_")
        for node in ast.walk(ast.parse(file.source)):
            if not isinstance(node, ast.ImportFrom):
                continue
            target_path = resolve_import(file.path, node)
            if target_path is None:
                continue
            target = owner_of((*target_path, "__init__.py")) if target_path else None
            if target is None:
                target = (
                    owner_of(target_path)
                    if target_path
                    else Owner("application", APPLICATION_MODULE)
                )
            if target is None:
                violations.append(f"{name}: импорт вне схемы {'.'.join(target_path)}")
                continue
            delta = LAYERS.index(source.layer) - LAYERS.index(target.layer)
            if delta not in (0, 1):
                violations.append(
                    f"{name}: {source.layer} не может импортировать {target.layer} "
                    + f"({'.'.join(target_path)})"
                )
            if target != source:
                if not is_public_target(target_path, target, is_test):
                    violations.append(
                        f"{name}: импорт внутреннего файла чужого модуля "
                        + ".".join(target_path)
                    )
                edges.setdefault(source, set()).add(target)
    violations.extend(_module_cycles(edges))
    return violations


def _module_cycles(edges: dict[Owner, set[Owner]]) -> list[str]:
    cycles: list[str] = []
    state: dict[Owner, str] = {}

    def visit(node: Owner, trail: list[Owner]) -> None:
        current = state.get(node)
        if current == "done":
            return
        if current == "visiting":
            loop = [*trail[trail.index(node) :], node]
            cycles.append(
                "цикл модулей: " + " → ".join(f"{o.layer}/{o.module}" for o in loop)
            )
            return
        state[node] = "visiting"
        for target in sorted(edges.get(node, set()), key=lambda o: (o.layer, o.module)):
            visit(target, [*trail, node])
        state[node] = "done"

    for node in sorted(edges, key=lambda o: (o.layer, o.module)):
        visit(node, [])
    return cycles


def read_backend_sources() -> list[SourceFile]:
    return [
        SourceFile(
            path.relative_to(BACKEND_ROOT).parts, path.read_text(encoding="utf-8")
        )
        for path in sorted(BACKEND_ROOT.rglob("*.py"))
        if "__pycache__" not in path.parts
    ]


def _line(clause: str, module: str) -> str:
    """Builds an import line without leaving a real import in this file's source."""
    return " ".join(("from", module, "import", clause))


class StrictLayeringTests(unittest.TestCase):
    def test_backend_follows_strict_layering(self) -> None:
        self.assertEqual(find_layering_violations(read_backend_sources()), [])

    def test_rejects_skips_upward_and_deep_imports_cycles_and_strays(self) -> None:
        files = [
            SourceFile(
                ("platform", "comfy", "client.py"), _line("x", "...features.jobs")
            ),
            SourceFile(("application", "__init__.py"), _line("y", "..platform.config")),
            SourceFile(("features", "pika", "pika.py"), _line("z", "..h3.workflow")),
            SourceFile(("features", "h3", "__init__.py"), _line("p", "..pika")),
            SourceFile(("features", "pika", "__init__.py"), _line("h", "..h3")),
            SourceFile(
                ("features", "jobs", "jobs.py"), _line("t", "..open_h3.testing")
            ),
            SourceFile(("stray.py",), ""),
            SourceFile(("features", "loose.py"), ""),
        ]
        violations = find_layering_violations(files)
        expected = (
            "platform/comfy/client.py: platform не может импортировать features",
            "application/__init__.py: application не может импортировать platform",
            "features/pika/pika.py: импорт внутреннего файла чужого модуля",
            "features/jobs/jobs.py: импорт внутреннего файла чужого модуля",
            "цикл модулей",
            "features/loose.py: файл вне схемы",
            "stray.py: файл вне схемы",
        )
        for fragment in expected:
            with self.subTest(fragment=fragment):
                self.assertTrue(
                    any(fragment in violation for violation in violations), violations
                )


if __name__ == "__main__":
    _ = unittest.main()
