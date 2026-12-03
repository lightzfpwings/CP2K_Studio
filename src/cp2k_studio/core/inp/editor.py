"""Task/solver detection and path-accurate lossless AST parameter editor for CP2K inputs."""

from __future__ import annotations

import re
from typing import List, Optional, Tuple, Union

from .ast_nodes import AppliedChange, DetectionResult, Document, KeyValueNode, SectionNode

SEGMENT_RE = re.compile(r"^([A-Za-z_@][A-Za-z0-9_]*)(?:\[([^\]]+)\])?$")


def _is_section_enabled(sec: Optional[SectionNode]) -> bool:
    """Check whether a section (such as &OT or &DIAGONALIZATION) is present and not disabled."""
    if sec is None:
        return False
    if sec.param is not None and sec.param.strip().upper() in ("OFF", "F", "FALSE", ".FALSE.", "NO"):
        return False
    return True


def _classify_task(doc: Document, run_type: str) -> str:
    rt = run_type.upper()
    if rt == "ENERGY":
        return "energy"
    if rt in ("ENERGY_FORCE", "WFN_OPT"):
        return "energy_force"
    if rt == "CELL_OPT":
        return "cell_opt"
    if rt in ("VIBRATIONAL_ANALYSIS", "NORMAL_MODES"):
        return "vib"
    if rt in ("MD", "MOLECULAR_DYNAMICS", "PINT"):
        return "md"
    if rt == "BAND":
        return "band"
    if rt in ("GEO_OPT", "GEOMETRY_OPTIMIZATION"):
        motion = doc.find_section("MOTION")
        geo_opt = motion.find_section("GEO_OPT") if motion is not None else None
        if geo_opt is not None and (geo_opt.get_value("TYPE") or "").strip().upper() == "TRANSITION_STATE":
            return "ts"
        return "geo_opt"
    return rt.lower()


def detect_calculation(doc: Document) -> DetectionResult:
    """Inspect a parsed (ideally preprocessed) CP2K Document to determine task & solver."""
    global_sec = doc.find_section("GLOBAL")
    run_type = "ENERGY_FORCE"
    project: Optional[str] = None

    if global_sec is not None:
        rt = global_sec.get_value("RUN_TYPE")
        if rt:
            run_type = rt.strip().upper()
        proj = global_sec.get_value("PROJECT") or global_sec.get_value("PROJECT_NAME")
        if proj:
            project = proj.strip()

    task = _classify_task(doc, run_type)
    solver = "unknown"
    has_kpoints = has_smear = has_molden = has_tddft = False

    force_eval = doc.find_section("FORCE_EVAL")
    if force_eval is not None:
        dft = force_eval.find_section("DFT")
        if dft is not None:
            has_kpoints = _is_section_enabled(dft.find_section("KPOINTS"))
            dft_print = dft.find_section("PRINT")
            if dft_print is not None:
                has_molden = _is_section_enabled(dft_print.find_section("MO_MOLDEN"))

            scf = dft.find_section("SCF")
            if scf is not None:
                ot_on = _is_section_enabled(scf.find_section("OT"))
                diag_on = _is_section_enabled(scf.find_section("DIAGONALIZATION"))
                has_smear = _is_section_enabled(scf.find_section("SMEAR"))
                if ot_on and not diag_on:
                    solver = "ot"
                elif diag_on:
                    solver = "diis"
                elif ot_on:
                    solver = "ot"
                elif _is_section_enabled(scf.find_section("MIXING")) or has_smear:
                    solver = "diis"

        props = force_eval.find_section("PROPERTIES")
        if props is not None:
            has_tddft = _is_section_enabled(props.find_section("TDDFPT"))

    return DetectionResult(
        run_type=run_type,
        task=task,
        solver=solver,
        project=project,
        has_kpoints=has_kpoints,
        has_smear=has_smear,
        has_molden=has_molden,
        has_tddft=has_tddft,
    )


def _parse_path_segments(path: str) -> List[Tuple[str, Optional[str]]]:
    """Parse 'FORCE_EVAL.SUBSYS.KIND[C].BASIS_SET' into [(name, param), ...]."""
    raw_parts = [p.strip() for p in path.split(".") if p.strip()]
    if not raw_parts:
        raise ValueError(f"Empty path specification: '{path}'")

    segments: List[Tuple[str, Optional[str]]] = []
    for part in raw_parts:
        m = SEGMENT_RE.match(part)
        if not m:
            raise ValueError(f"Invalid path segment '{part}' in path '{path}'")
        name = m.group(1).upper()
        param = m.group(2).strip() if m.group(2) is not None else None
        segments.append((name, param))
    return segments


def _find_matching_sections(
    parent: Union[Document, SectionNode], name: str, param: Optional[str]
) -> List[SectionNode]:
    target = name.upper()
    target_param = param.upper() if param is not None else None
    matches: List[SectionNode] = []
    for child in parent.children:
        if isinstance(child, SectionNode) and child.canonical_name == target:
            if target_param is None or (child.param is not None and child.param.strip().upper() == target_param):
                matches.append(child)
    return matches


def _resolve_sections(
    doc: Document,
    section_segments: List[Tuple[str, Optional[str]]],
    create_missing: bool,
) -> List[SectionNode]:
    """Traverse (and optionally create) nested sections along section_segments."""
    if not section_segments:
        return []

    current_parents: List[Union[Document, SectionNode]] = [doc]
    for name, param in section_segments:
        next_parents: List[SectionNode] = []
        for parent in current_parents:
            found = _find_matching_sections(parent, name, param)
            if found:
                next_parents.extend(found)
            elif create_missing:
                new_sec = SectionNode(name=name, param=param, raw_name=name, close_name=name)
                parent.children.append(new_sec)
                next_parents.append(new_sec)
        current_parents = next_parents  # type: ignore[assignment]
        if not current_parents:
            return []
    return current_parents  # type: ignore[return-value]


def _insert_keyword_in_section(section: SectionNode, kv: KeyValueNode) -> None:
    """Insert a new keyword right after existing keywords (before child sections)."""
    insert_idx = 0
    for i, child in enumerate(section.children):
        if isinstance(child, SectionNode):
            break
        insert_idx = i + 1
    section.children.insert(insert_idx, kv)


def _matches_section_selector(child: SectionNode, name: str, param: Optional[str]) -> bool:
    return child.canonical_name == name and (
        param is None or (child.param or "").strip().upper() == param.upper()
    )


def get_param(doc: Document, path: str) -> Optional[str]:
    """Read a keyword value (or section `@PARAM`) by dot-separated CP2K path."""
    segments = _parse_path_segments(path)
    if segments[-1][0] == "@PARAM":
        targets = _resolve_sections(doc, segments[:-1], create_missing=False)
        return targets[-1].param if targets else None
    if len(segments) < 2:
        raise ValueError(
            f"Keyword path must include at least one section (e.g. GLOBAL.PROJECT), got: '{path}'"
        )
    leaf_name = segments[-1][0]
    for parent in reversed(_resolve_sections(doc, segments[:-1], create_missing=False)):
        val = parent.get_value(leaf_name)
        if val is not None:
            return val
    return None


def set_param(
    doc: Document,
    path: str,
    value: str,
    *,
    create_missing: bool = False,
    update_only: bool = False,
    source: str = "studio",
) -> List[AppliedChange]:
    """Modify or insert a single CP2K parameter (or section `@PARAM`) on an AST Document."""
    if create_missing and update_only:
        raise ValueError("create_missing and update_only cannot both be True")

    segments = _parse_path_segments(path)
    changes: List[AppliedChange] = []

    if segments[-1][0] == "@PARAM":
        sec_segs = segments[:-1]
        if not sec_segs:
            raise ValueError(f"Cannot set @PARAM at document root: '{path}'")
        for sec in _resolve_sections(doc, sec_segs, create_missing=create_missing):
            old, new_val = sec.param, (value or None)
            if old != new_val:
                sec.param = new_val
                changes.append(AppliedChange("param_updated", path, old, new_val, source))
        return changes

    if len(segments) < 2:
        raise ValueError(
            f"Keyword path must include at least one section (e.g. GLOBAL.PROJECT), got: '{path}'"
        )

    leaf_name, leaf_param = segments[-1]
    if leaf_param is not None:
        raise ValueError(f"Leaf keyword cannot have '[param]' selector: '{path}'")

    parents = _resolve_sections(doc, segments[:-1], create_missing=create_missing)
    new_val = value or ""

    for parent in parents:
        existing_kvs = parent.iter_keywords(leaf_name)
        if existing_kvs:
            for kv in existing_kvs:
                if kv.value != new_val:
                    old_val = kv.value
                    kv.value = new_val
                    kv.raw_body = None
                    changes.append(AppliedChange("updated", path, old_val, new_val, source))
        elif not update_only:
            _insert_keyword_in_section(parent, KeyValueNode(key=leaf_name, value=new_val, raw_key=leaf_name))
            changes.append(AppliedChange("inserted", path, None, new_val, source))
    return changes


def delete_param(doc: Document, path: str, *, source: str = "studio") -> List[AppliedChange]:
    """Delete a keyword or section at `path` from an in-memory AST Document."""
    segments = _parse_path_segments(path)
    changes: List[AppliedChange] = []

    if len(segments) == 1:
        target_name, target_param = segments[0]
        kept = []
        for child in doc.children:
            if isinstance(child, SectionNode) and _matches_section_selector(child, target_name, target_param):
                changes.append(AppliedChange("deleted", path, f"&{target_name}", None, source))
            else:
                kept.append(child)
        doc.children = kept
        return changes

    leaf_name, leaf_param = segments[-1]
    for parent in _resolve_sections(doc, segments[:-1], create_missing=False):
        kept = []
        for child in parent.children:
            if isinstance(child, SectionNode) and _matches_section_selector(child, leaf_name, leaf_param):
                changes.append(AppliedChange("deleted", path, f"&{leaf_name}", None, source))
            elif isinstance(child, KeyValueNode) and leaf_param is None and child.canonical_key == leaf_name:
                changes.append(AppliedChange("deleted", path, child.value, None, source))
            else:
                kept.append(child)
        parent.children = kept
    return changes
