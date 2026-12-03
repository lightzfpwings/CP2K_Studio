"""Shared pure-Python helpers for CP2K Studio CLI commands."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, List, Optional, Tuple

from cp2k_studio.core.document import CP2KEngine
from cp2k_studio.core.io import detect_input_file_kind, import_structure_file
from cp2k_studio.core.structure import (
    StructureData,
    extract_structure_from_document,
    parse_fixed_atoms_list,
)
from cp2k_studio.core.volumetric import (
    MoldenDataset,
    parse_cube_file,
    parse_molden_file,
)

GRID_QUALITY_POINTS = {
    "fast": 36,
    "medium": 56,
    "fine": 84,
    "ultra": 112,
}


def print_json(payload: Any) -> None:
    """Write deterministic formatted UTF-8 JSON to stdout."""
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def read_text_input(path_str: str) -> Tuple[str, Optional[Path]]:
    """Read UTF-8 text from disk or stdin when `path_str == '-'`."""
    if path_str == "-":
        return sys.stdin.read().replace("\r\n", "\n"), None
    resolved = Path(path_str).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Input file not found: {path_str}")
    text = resolved.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    return text, resolved


def write_text_output(
    text: str,
    *,
    output: Optional[str] = None,
    in_place: bool = False,
    source_path: Optional[Path] = None,
) -> Optional[Path]:
    """Write generated text to `-o/--output`, overwrite `source_path` with `-i`, or print to stdout."""
    if output and in_place:
        raise ValueError("Cannot specify both --in-place (-i) and --output (-o).")
    if in_place:
        if source_path is None:
            raise ValueError("Cannot use --in-place (-i) when reading from stdin ('-').")
        source_path.write_text(text, encoding="utf-8", newline="\n")
        return source_path
    if output:
        dest = Path(output)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8", newline="\n")
        return dest
    sys.stdout.write(text)
    if text and not text.endswith("\n"):
        sys.stdout.write("\n")
    return None


def load_structure_any(path_str: str) -> Tuple[StructureData, str]:
    """Load an atomic structure from CP2K `.inp`, Molden, Cube, or any ASE/text structure file."""
    path = Path(path_str).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path_str}")
    kind = detect_input_file_kind(path)
    if kind == "cp2k_inp":
        engine = CP2KEngine()
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        doc = engine.parse(text, file_path=path)
        return extract_structure_from_document(doc, base_dir=path.parent), kind
    if kind == "molden":
        return parse_molden_file(path).structure, kind
    if kind == "cube":
        return parse_cube_file(path).structure, kind
    return import_structure_file(path), kind


def parse_atom_index_spec(spec: str) -> List[int]:
    """Parse 1-based comma/space-separated atom indices/ranges (e.g. `1,2,5..8`) to 0-based list."""
    tokens = [tok for part in spec.replace(",", " ").split() for tok in (part.strip(),) if tok]
    parsed = sorted(parse_fixed_atoms_list(tokens))
    if not parsed:
        raise ValueError(f"No valid 1-based atom indices found in {spec!r}.")
    return parsed


def parse_ordered_atom_indices(spec: str) -> List[int]:
    """Parse 1-based comma/space-separated atom indices preserving user order (for measurements)."""
    raw_tokens = [tok.strip() for tok in spec.replace(",", " ").split() if tok.strip()]
    out: List[int] = []
    for tok in raw_tokens:
        try:
            idx_1 = int(tok)
        except ValueError as exc:
            raise ValueError(f"Invalid atom index {tok!r} (expected 1-based integer).") from exc
        if idx_1 < 1:
            raise ValueError(f"Atom index must be >= 1, got {idx_1}.")
        out.append(idx_1 - 1)
    if not out:
        raise ValueError("No atom indices specified.")
    return out


def resolve_molden_mo_index(dataset: MoldenDataset, selector: Optional[str]) -> int:
    """Resolve `--mo` selector (`homo`, `homo-1`, `lumo`, `lumo+1`, or 1-based index) to 0-based."""
    if not dataset.mos:
        raise ValueError("Molden dataset contains no [MO] molecular orbitals.")
    if selector is None or not selector.strip():
        return max(0, min(dataset.default_mo_index, len(dataset.mos) - 1))

    norm = selector.strip().lower()
    for idx, mo in enumerate(dataset.mos):
        if mo.tag and mo.tag.lower() == norm:
            return idx

    homo_idx = dataset.default_mo_index
    for idx, mo in enumerate(dataset.mos):
        if mo.tag.upper() == "HOMO":
            homo_idx = idx
            break
    if norm.startswith("homo"):
        rest = norm[4:].strip()
        delta = int(rest) if rest else 0
        target = homo_idx + delta
        if 0 <= target < len(dataset.mos):
            return target
        raise ValueError(f"MO selector {selector!r} out of range (1..{len(dataset.mos)}).")
    if norm.startswith("lumo"):
        lumo_idx = homo_idx + 1
        for idx, mo in enumerate(dataset.mos):
            if mo.tag.upper() == "LUMO":
                lumo_idx = idx
                break
        rest = norm[4:].strip()
        delta = int(rest) if rest else 0
        target = lumo_idx + delta
        if 0 <= target < len(dataset.mos):
            return target
        raise ValueError(f"MO selector {selector!r} out of range (1..{len(dataset.mos)}).")

    try:
        idx_1 = int(norm)
    except ValueError as exc:
        raise ValueError(f"Unsupported MO selector {selector!r}; use homo/lumo or 1-based index.") from exc
    if not (1 <= idx_1 <= len(dataset.mos)):
        raise ValueError(f"MO index {idx_1} out of range (1..{len(dataset.mos)}).")
    return idx_1 - 1


def parse_supercell_spec(spec: str) -> Tuple[int, int, int]:
    """Parse `AxBxC` or `A,B,C` supercell repeat counts into `(rx, ry, rz)`."""
    parts = [p.strip() for p in spec.lower().replace("x", ",").replace(" ", ",").split(",") if p.strip()]
    if len(parts) != 3:
        raise ValueError(f"Invalid supercell {spec!r}; expected AxBxC (e.g. 2x2x1).")
    vals = tuple(int(p) for p in parts)
    if any(v < 1 or v > 10 for v in vals):
        raise ValueError(f"Supercell repeats must be between 1 and 10, got {vals}.")
    return (vals[0], vals[1], vals[2])
