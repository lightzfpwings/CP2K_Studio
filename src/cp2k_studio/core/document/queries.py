"""Pure AST query, alias lookup, pruning, and structure-signature helpers for DocumentController."""

from __future__ import annotations

from typing import Optional, Tuple

from cp2k_studio.core.inp import (
    Document,
    KeyValueNode,
    SectionNode,
    parse_path_segments,
    resolve_sections,
)
from cp2k_studio.core.schema import canonical_schema_keyword, keyword_aliases_for
from cp2k_studio.core.structure import StructureData

from .engine import CP2KEngine

_KEEP_STRUCTURAL_SECTIONS = frozenset(
    {
        "GLOBAL",
        "FORCE_EVAL",
        "DFT",
        "SUBSYS",
        "COORD",
        "CELL",
        "KIND",
        "XC",
        "XC_FUNCTIONAL",
        "MGRID",
        "QS",
        "SCF",
    }
)


def structure_signature(st: StructureData) -> Tuple:
    """Return an immutable content fingerprint used to detect structure changes."""
    return (
        st.natoms,
        tuple(st.symbols),
        tuple(st.kinds),
        st.pbc,
        frozenset(st.fixed_indices),
        tuple(st.charges),
        st.source_note,
        st.positions.tobytes() if st.natoms else b"",
        st.cell.tobytes() if (st.has_cell and st.cell is not None) else b"",
    )


def resolve_alias_path_in_doc(engine: CP2KEngine, doc: Optional[Document], path_expr: str) -> str:
    """If an official CP2K alias already exists in `doc`, target it to prevent duplicate lines."""
    if doc is None or "." not in path_expr:
        return path_expr
    sec_part, _, kw = path_expr.rpartition(".")
    if kw.strip().upper() == "@PARAM":
        return path_expr
    if engine.get_parameter(doc, path_expr) is not None:
        return path_expr
    for alias in keyword_aliases_for(sec_part, kw):
        cand = f"{sec_part}.{alias}"
        if engine.get_parameter(doc, cand) is not None:
            return cand
    return path_expr


def prune_empty_optional_sections(doc: Document, section_path: str) -> None:
    """Remove empty non-structural CP2K subsections upward after resetting parameters to default."""
    parts = [p.strip() for p in section_path.split(".") if p.strip()]
    while parts:
        cur_name = parts[-1].split("[", 1)[0].strip().upper()
        if cur_name in _KEEP_STRUCTURAL_SECTIONS:
            break
        cur_path = ".".join(parts)
        try:
            segs = parse_path_segments(cur_path)
            matches = resolve_sections(doc, segs, create_missing=False)
        except ValueError:
            break
        if not matches:
            break
        sec = matches[-1]
        has_content = any(isinstance(ch, (SectionNode, KeyValueNode)) for ch in sec.children)
        if has_content or (sec.param and sec.param.strip()):
            break
        if len(parts) == 1:
            doc.children = [ch for ch in doc.children if ch is not sec]
        else:
            parent_path = ".".join(parts[:-1])
            try:
                p_matches = resolve_sections(doc, parse_path_segments(parent_path), create_missing=False)
            except ValueError:
                break
            if p_matches:
                p_matches[-1].children = [ch for ch in p_matches[-1].children if ch is not sec]
        parts.pop()


def find_section_in_doc(doc: Optional[Document], section_path: str) -> Optional[SectionNode]:
    """Resolve a dot-separated CP2K section path such as `FORCE_EVAL.SUBSYS.KIND[O]`."""
    if doc is None or not section_path.strip():
        return None
    try:
        segments = parse_path_segments(section_path)
    except ValueError:
        return None
    matches = resolve_sections(doc, segments, create_missing=False)
    return matches[-1] if matches else None


def collect_flat_parameter_map(doc: Optional[Document]) -> dict[str, str]:
    """Single O(N) AST walk mapping canonical `SECTION.KEYWORD` -> value."""
    out: dict[str, str] = {}
    if doc is None:
        return out

    def _walk(node, prefix: str, *, is_coord: bool = False) -> None:
        for ch in node.children:
            if isinstance(ch, SectionNode):
                sec_name = ch.canonical_name
                sec_path = f"{prefix}.{sec_name}" if prefix else sec_name
                if ch.param and ch.param.strip():
                    out[f"{sec_path}.@PARAM"] = ch.param.strip()
                _walk(ch, sec_path, is_coord=(sec_name == "COORD"))
            elif isinstance(ch, KeyValueNode) and prefix:
                kw_raw = ch.canonical_key
                if is_coord and kw_raw not in ("SCALED", "UNIT"):
                    continue
                canon_kw = canonical_schema_keyword(prefix, kw_raw)
                out[f"{prefix}.{kw_raw}"] = ch.value
                out[f"{prefix}.{canon_kw}"] = ch.value

    _walk(doc, "")
    return out


def get_parameter_with_aliases(
    engine: CP2KEngine,
    doc: Optional[Document],
    path_expr: str,
) -> Optional[str]:
    """Read a parameter value from `doc`, falling back to official CP2K keyword aliases."""
    if doc is None:
        return None
    val = engine.get_parameter(doc, path_expr)
    if val is not None or "." not in path_expr:
        return val
    sec_part, _, kw = path_expr.rpartition(".")
    if kw.strip().upper() == "@PARAM":
        return None
    for alias in keyword_aliases_for(sec_part, kw):
        if alias == kw.strip().upper():
            continue
        val = engine.get_parameter(doc, f"{sec_part}.{alias}")
        if val is not None:
            return val
    return None
