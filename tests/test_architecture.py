"""Automated architectural modularity & dependency-boundary invariants for CP2K Studio."""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple

SRC_ROOT = Path(__file__).resolve().parent.parent / "src" / "cp2k_studio"

_FEATURE_WIDGET_PACKAGES = {
    "cp2k_studio.widgets.editor",
    "cp2k_studio.widgets.export_image",
    "cp2k_studio.widgets.options",
    "cp2k_studio.widgets.predefined",
    "cp2k_studio.widgets.structure_panel",
    "cp2k_studio.widgets.viewport",
}


def _pkg_bucket(mod_name: str) -> str:
    parts = mod_name.split(".")
    return ".".join(parts[:3]) if len(parts) >= 3 else mod_name


def _scan_modules() -> Tuple[
    Dict[str, List[str]],
    List[Tuple[str, str]],
    List[Tuple[str, str, str]],
    List[Tuple[str, int]],
]:
    module_imports: Dict[str, List[str]] = {}
    core_to_widgets: List[Tuple[str, str]] = []
    private_cross: List[Tuple[str, str, str]] = []
    oversized: List[Tuple[str, int]] = []

    for path in sorted(SRC_ROOT.rglob("*.py")):
        rel = path.relative_to(SRC_ROOT)
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) > 400:
            oversized.append((str(rel), len(lines)))

        mod_name = "cp2k_studio." + ".".join(rel.with_suffix("").parts)
        if mod_name.endswith(".__init__"):
            mod_name = mod_name[:-9]

        tree = ast.parse("\n".join(lines), filename=str(path))
        imports: Set[str] = set()
        src_bucket = _pkg_bucket(mod_name)

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("cp2k_studio"):
                        imports.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level > 0:
                    base_parts = list(rel.parent.parts)
                    up = node.level - 1
                    if up > 0:
                        base_parts = base_parts[:-up]
                    full = ".".join(["cp2k_studio"] + base_parts + ([mod] if mod else []))
                else:
                    full = mod
                if full.startswith("cp2k_studio"):
                    imports.add(full)
                    dst_bucket = _pkg_bucket(full)
                    if dst_bucket != src_bucket:
                        for alias in node.names:
                            if alias.name.startswith("_") and not (
                                alias.name.startswith("__") and alias.name.endswith("__")
                            ):
                                private_cross.append((mod_name, full, alias.name))

        module_imports[mod_name] = sorted(imports)
        if mod_name.startswith("cp2k_studio.core"):
            for imp in imports:
                if imp.startswith("cp2k_studio.widgets") or imp.startswith("cp2k_studio.cli"):
                    core_to_widgets.append((mod_name, imp))

    return module_imports, core_to_widgets, private_cross, oversized


def _find_cycles(edges: Dict[str, Set[str]]) -> List[Tuple[str, ...]]:
    cycles: List[Tuple[str, ...]] = []
    visited: Set[str] = set()

    def _dfs(u: str, path: List[str]) -> None:
        for v in sorted(edges.get(u, ())):
            if v == u:
                continue
            if v in path:
                cyc = path[path.index(v) :] + [v]
                min_i = cyc[:-1].index(min(cyc[:-1]))
                norm = tuple(cyc[min_i:-1] + cyc[:min_i] + [cyc[min_i]])
                if norm not in cycles:
                    cycles.append(norm)
            elif v not in visited and len(path) < 8:
                _dfs(v, path + [v])

    for node in sorted(edges):
        _dfs(node, [node])
        visited.add(node)
    return cycles


def test_core_layer_is_strictly_independent_of_widgets() -> None:
    _, core_to_widgets, _, _ = _scan_modules()
    assert core_to_widgets == [], f"core -> widgets upward dependency violation: {core_to_widgets}"


def test_zero_package_and_module_cycles() -> None:
    module_imports, _, _, _ = _scan_modules()

    pkg_edges: Dict[str, Set[str]] = defaultdict(set)
    for src, imps in module_imports.items():
        sb = _pkg_bucket(src)
        for dst in imps:
            db = _pkg_bucket(dst)
            if sb != db:
                pkg_edges[sb].add(db)

    assert _find_cycles(pkg_edges) == [], f"Package-level circular dependencies: {_find_cycles(pkg_edges)}"

    mod_edges = {k: set(v) for k, v in module_imports.items()}
    assert _find_cycles(mod_edges) == [], f"Module-level circular dependencies: {_find_cycles(mod_edges)}"


def test_zero_cross_package_private_symbol_imports() -> None:
    _, _, private_cross, _ = _scan_modules()
    assert private_cross == [], f"Cross-package private symbol imports: {private_cross}"


def test_feature_widget_packages_are_mutually_independent() -> None:
    module_imports, _, _, _ = _scan_modules()
    violations: List[Tuple[str, str]] = []
    for src, imps in module_imports.items():
        sb = _pkg_bucket(src)
        if sb not in _FEATURE_WIDGET_PACKAGES:
            continue
        for dst in imps:
            db = _pkg_bucket(dst)
            if db != sb and db in _FEATURE_WIDGET_PACKAGES:
                violations.append((src, dst))
    assert violations == [], f"Feature widget packages must not depend on each other: {violations}"


def test_all_source_files_stay_modular_under_400_lines() -> None:
    _, _, _, oversized = _scan_modules()
    assert oversized == [], f"Source files exceeding 400 lines: {oversized}"


def test_cli_pure_python_commands_stay_widget_free() -> None:
    module_imports, _, _, _ = _scan_modules()
    violations: List[Tuple[str, str]] = []
    for mod_name, imps in module_imports.items():
        if not mod_name.startswith("cp2k_studio.cli"):
            continue
        if mod_name == "cp2k_studio.cli.cmd_volumetric":
            continue
        for imp in imps:
            if imp.startswith("cp2k_studio.widgets"):
                violations.append((mod_name, imp))
    assert violations == [], f"Pure-Python CLI modules must not import widgets: {violations}"
