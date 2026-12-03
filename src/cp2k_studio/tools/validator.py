"""Syntax, preprocessor, semantic, CP2K 2025/2026 deprecation, and optional XML schema validator."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from .ast_nodes import Diagnostic, Document, KeyValueNode, SectionNode
from .parser import parse_source_lines
from .patcher import _is_section_enabled, detect_calculation
from .preprocessor import PreprocessResult, preprocess_file, preprocess_text

REMOVED_KEYWORDS_GLOBAL: Dict[str, str] = {
    "SINGLE_PRECISION_MATRICES": "Removed in recent CP2K releases.",
    "KP_RI_EXTENSION_FACTOR": "Removed from RI k-point routines in recent CP2K releases.",
}

REMOVED_VALUES_BY_PATH: Dict[Tuple[str, ...], Dict[str, str]] = {
    ("FORCE_EVAL", "DFT", "SCF", "MIXING", "METHOD"): {
        "BROYDEN_MIXING_NEW": "BROYDEN_MIXING_NEW was removed in recent CP2K releases; use BROYDEN_MIXING.",
    }
}

# Official CP2K &XC_FUNCTIONAL SECTION_PARAMETERS enum shortcuts.
# Parametrizations such as revPBE / PBEsol and functionals such as SCAN / HSE06
# are NOT valid SECTION_PARAMETERS shortcuts and cause CP2K to abort on startup.
VALID_XC_FUNCTIONAL_SHORTCUTS: Set[str] = {
    "B3LYP",
    "BEEFVDW",
    "BLYP",
    "BP",
    "HCTH120",
    "LDA",
    "NO_SHORTCUT",
    "NONE",
    "OLYP",
    "PADE",
    "PBE",
    "PBE0",
    "TPSS",
}

_NON_3D_PERIODIC_VALUES: Set[str] = {"NONE", "X", "Y", "Z", "XY", "XZ", "YZ"}


def _try_float(val: Optional[str]) -> Optional[float]:
    if not val:
        return None
    try:
        return float(val.strip().split()[0].replace("D", "E").replace("d", "e"))
    except ValueError:
        return None


def _try_int(val: Optional[str]) -> Optional[int]:
    if not val:
        return None
    try:
        return int(val.strip().split()[0])
    except ValueError:
        return None


class CP2KXmlSchema:
    """Lightweight schema index built from `cp2k.psmp --xml` output."""

    def __init__(self, sections: Dict[Tuple[str, ...], Tuple[Set[str], Set[str]]]) -> None:
        self.sections = sections

    @classmethod
    def from_file(cls, xml_path: Path) -> "CP2KXmlSchema":
        root = ET.parse(str(xml_path)).getroot()
        sections: Dict[Tuple[str, ...], Tuple[Set[str], Set[str]]] = {}

        def _walk(elem: ET.Element, path: Tuple[str, ...]) -> None:
            child_secs: Set[str] = set()
            keywords: Set[str] = set()
            for child in elem:
                tag = child.tag.upper()
                if tag == "SECTION":
                    name_el = child.find("NAME")
                    sec_name = (
                        (name_el.text or "").strip().upper()
                        if name_el is not None
                        else child.attrib.get("name", "").strip().upper()
                    )
                    if sec_name:
                        child_secs.add(sec_name)
                        _walk(child, path + (sec_name,))
                elif tag in ("KEYWORD", "DEFAULT_KEYWORD"):
                    for name_el in child.findall("NAME"):
                        if name_el.text and name_el.text.strip():
                            keywords.add(name_el.text.strip().upper())
                    attr_name = child.attrib.get("name", "").strip().upper()
                    if attr_name:
                        keywords.add(attr_name)
            sections[path] = (child_secs, keywords)

        _walk(root, ())
        return cls(sections)

    def validate(self, doc: Document) -> List[Diagnostic]:
        diagnostics: List[Diagnostic] = []

        def _check_section(sec: SectionNode, path: Tuple[str, ...]) -> None:
            if path not in self.sections:
                return
            allowed_secs, allowed_kws = self.sections[path]
            for child in sec.children:
                if isinstance(child, SectionNode):
                    cname = child.canonical_name
                    if allowed_secs and cname not in allowed_secs:
                        diagnostics.append(
                            Diagnostic(
                                "error",
                                "SCH001",
                                f"Unknown section '&{cname}' under '{'.'.join(path)}' per CP2K XML schema",
                                child.file_path,
                                child.line,
                            )
                        )
                    else:
                        _check_section(child, path + (cname,))
                elif isinstance(child, KeyValueNode):
                    if sec.preserved or sec.canonical_name in ("COORD", "VELOCITY"):
                        continue
                    kname = child.canonical_key
                    if allowed_kws and kname not in allowed_kws:
                        diagnostics.append(
                            Diagnostic(
                                "warning",
                                "SCH002",
                                f"Unknown keyword '{kname}' under '{'.'.join(path)}' per CP2K XML schema",
                                child.file_path,
                                child.line,
                            )
                        )

        root_allowed = self.sections.get((), (set(), set()))[0]
        for child in doc.children:
            if isinstance(child, SectionNode):
                cname = child.canonical_name
                if root_allowed and cname not in root_allowed:
                    diagnostics.append(
                        Diagnostic(
                            "error",
                            "SCH001",
                            f"Unknown root section '&{cname}' per CP2K XML schema",
                            child.file_path,
                            child.line,
                        )
                    )
                else:
                    _check_section(child, (cname,))
        return diagnostics


def _validate_force_eval(fe: SectionNode, run_type: str, task: str, diags: List[Diagnostic]) -> None:
    dft = fe.find_section("DFT")
    subsys = fe.find_section("SUBSYS")

    if run_type == "CELL_OPT":
        st = (fe.get_value("STRESS_TENSOR") or "").strip().upper()
        if not st or st == "NONE":
            diags.append(
                Diagnostic(
                    "error",
                    "SEM005",
                    "RUN_TYPE is CELL_OPT but FORCE_EVAL/STRESS_TENSOR is missing or NONE (typically set STRESS_TENSOR ANALYTICAL)",
                    fe.file_path,
                    fe.line,
                )
            )

    if subsys is not None:
        defined_kinds: Set[str] = set()
        for kind_sec in subsys.iter_sections("KIND"):
            if kind_sec.param:
                defined_kinds.add(kind_sec.param.strip().split()[0].upper())
            for kv in kind_sec.iter_keywords("POTENTIAL_TYPE"):
                diags.append(
                    Diagnostic(
                        "warning",
                        "DEP003",
                        "KIND/POTENTIAL_TYPE is deprecated in recent CP2K; use POTENTIAL instead",
                        kv.file_path,
                        kv.line,
                    )
                )

        coord_sec = subsys.find_section("COORD")
        if coord_sec is not None and defined_kinds:
            missing: Set[str] = set()
            for kv in coord_sec.iter_keywords():
                if kv.canonical_key in ("UNIT", "SCALED", "DEFAULT_KEYWORD"):
                    continue
                elem = kv.canonical_key
                if elem not in defined_kinds and elem not in missing:
                    missing.add(elem)
                    label = kv.raw_key or elem
                    diags.append(
                        Diagnostic(
                            "error",
                            "SEM007",
                            f"Atom kind '{label}' in &COORD has no matching '&KIND {label}' in &SUBSYS",
                            kv.file_path,
                            kv.line,
                        )
                    )

    if dft is None:
        return

    # Validate &XC_FUNCTIONAL section parameter enum (prevents runtime CP2K enumeration abort)
    xc_sec = dft.find_section("XC")
    xcf_sec = xc_sec.find_section("XC_FUNCTIONAL") if xc_sec is not None else None
    if xcf_sec is not None and xcf_sec.param and xcf_sec.param.strip():
        raw_param = xcf_sec.param.strip().split()[0]
        tok_upper = raw_param.upper()
        if not tok_upper.startswith("$") and tok_upper not in VALID_XC_FUNCTIONAL_SHORTCUTS:
            if tok_upper in ("REVPBE", "PBESOL"):
                hint = f"use nested '&PBE / PARAMETRIZATION {tok_upper}' inside &XC_FUNCTIONAL"
            elif tok_upper == "SCAN":
                hint = "use nested '&LIBXC' (MGGA_X_SCAN + MGGA_C_SCAN) inside &XC_FUNCTIONAL"
            elif tok_upper == "HSE06":
                hint = "use '&XWPBE' + '&PBE' with '&HF' screened exchange instead of a shortcut"
            else:
                hint = "not a valid CP2K XC_FUNCTIONAL SECTION_PARAMETERS enum value"
            diags.append(
                Diagnostic(
                    "error",
                    "SEM012",
                    f"Invalid &XC_FUNCTIONAL shortcut '{raw_param}' ({hint})",
                    xcf_sec.file_path,
                    xcf_sec.line,
                )
            )

    # Validate &CELL PERIODIC vs &DFT/&POISSON consistency for 0D/1D/2D systems
    cell_sec = subsys.find_section("CELL") if subsys is not None else None
    if cell_sec is not None:
        cell_per_raw = (cell_sec.get_value("PERIODIC") or "XYZ").strip().split()[0].upper()
        if not cell_per_raw.startswith("$") and cell_per_raw in _NON_3D_PERIODIC_VALUES:
            poisson_sec = dft.find_section("POISSON")
            if poisson_sec is None:
                diags.append(
                    Diagnostic(
                        "warning",
                        "SEM013",
                        f"&CELL PERIODIC is '{cell_per_raw}' but &DFT/&POISSON is missing "
                        f"(CP2K defaults to 3D XYZ; add &POISSON with PERIODIC {cell_per_raw} and e.g. POISSON_SOLVER MT)",
                        cell_sec.file_path,
                        cell_sec.line,
                    )
                )
            else:
                p_per = (poisson_sec.get_value("PERIODIC") or "XYZ").strip().split()[0].upper()
                p_sol = (poisson_sec.get_value("POISSON_SOLVER") or "PERIODIC").strip().split()[0].upper()
                if not p_per.startswith("$") and p_per != cell_per_raw:
                    diags.append(
                        Diagnostic(
                            "warning",
                            "SEM013",
                            f"&POISSON PERIODIC '{p_per}' does not match &CELL PERIODIC '{cell_per_raw}'",
                            poisson_sec.file_path,
                            poisson_sec.line,
                        )
                    )
                elif not p_sol.startswith("$") and p_sol == "PERIODIC":
                    diags.append(
                        Diagnostic(
                            "warning",
                            "SEM013",
                            f"POISSON_SOLVER PERIODIC requires 3D periodicity, incompatible with PERIODIC {cell_per_raw} "
                            "(use e.g. MT, ANALYTIC, or WAVELET)",
                            poisson_sec.file_path,
                            poisson_sec.line,
                        )
                    )

    kpoints_on = _is_section_enabled(dft.find_section("KPOINTS"))
    dft_print = dft.find_section("PRINT")
    molden_sec = dft_print.find_section("MO_MOLDEN") if dft_print else None
    if _is_section_enabled(molden_sec) and kpoints_on and molden_sec is not None:
        diags.append(
            Diagnostic(
                "warning",
                "SEM006",
                "&MO_MOLDEN only supports Gamma-only calculations; conflict with &KPOINTS",
                molden_sec.file_path,
                molden_sec.line,
            )
        )

    scf = dft.find_section("SCF")
    if scf is None:
        return

    ot_sec = scf.find_section("OT")
    diag_sec = scf.find_section("DIAGONALIZATION")
    smear_sec = scf.find_section("SMEAR")
    mixing_sec = scf.find_section("MIXING")
    outer_sec = scf.find_section("OUTER_SCF")

    if _is_section_enabled(ot_sec):
        ot_fp, ot_ln = (ot_sec.file_path, ot_sec.line) if ot_sec else (scf.file_path, scf.line)
        if _is_section_enabled(diag_sec):
            diags.append(Diagnostic("error", "SEM001", "&OT cannot be enabled together with &DIAGONALIZATION", ot_fp, ot_ln))
        if _is_section_enabled(smear_sec) and smear_sec is not None:
            diags.append(
                Diagnostic(
                    "error",
                    "SEM002",
                    "&OT cannot be used with &SMEAR (switch to &DIAGONALIZATION for smearing)",
                    smear_sec.file_path,
                    smear_sec.line,
                )
            )
        if kpoints_on:
            diags.append(
                Diagnostic("error", "SEM003", "&OT is incompatible with &KPOINTS in CP2K (use &DIAGONALIZATION)", ot_fp, ot_ln)
            )
        added_mos = _try_int(scf.get_value("ADDED_MOS"))
        if added_mos is not None and added_mos > 0:
            diags.append(Diagnostic("error", "SEM004", f"&OT cannot be combined with ADDED_MOS={added_mos} (>0)", scf.file_path, scf.line))

    for sec, sec_label, expected in (
        (mixing_sec, "&MIXING", "BROYDEN_MIXING"),
        (smear_sec, "&SMEAR", "FERMI_DIRAC"),
    ):
        if sec is not None:
            method = (sec.get_value("METHOD") or "").strip().upper()
            if method in ("QS", "QUICKSTEP"):
                diags.append(
                    Diagnostic(
                        "error",
                        "SEM010",
                        f"Invalid {sec_label}/METHOD '{method}' (likely corrupted by a global METHOD replacement; expected e.g. {expected})",
                        sec.file_path,
                        sec.line,
                    )
                )

    inner_eps = _try_float(scf.get_value("EPS_SCF"))
    if outer_sec is not None:
        outer_eps = _try_float(outer_sec.get_value("EPS_SCF"))
        if inner_eps is not None and outer_eps is not None and abs(inner_eps - outer_eps) > 1e-18:
            diags.append(
                Diagnostic(
                    "warning",
                    "SEM008",
                    f"SCF/EPS_SCF ({scf.get_value('EPS_SCF')}) differs from OUTER_SCF/EPS_SCF ({outer_sec.get_value('EPS_SCF')})",
                    outer_sec.file_path,
                    outer_sec.line,
                )
            )

    if task == "vib" and inner_eps is not None and inner_eps > 1e-6:
        diags.append(
            Diagnostic(
                "warning",
                "SEM009",
                f"VIBRATIONAL_ANALYSIS has loose EPS_SCF={scf.get_value('EPS_SCF')} (recommend <= 1.0E-07 for accurate vibrational frequencies)",
                scf.file_path,
                scf.line,
            )
        )


def _validate_deprecations(doc: Document, diags: List[Diagnostic]) -> None:
    for path, sec in doc.walk_sections():
        if path == ("MOTION", "CELL_OPT"):
            for kv in sec.iter_keywords("TYPE"):
                diags.append(
                    Diagnostic(
                        "warning",
                        "DEP001",
                        "MOTION/CELL_OPT/TYPE was removed in CP2K 2026.1 (CELL_OPT now always uses DIRECT_CELL_OPT)",
                        kv.file_path,
                        kv.line,
                    )
                )
        elif path == ("MOTION", "MD", "REFTRAJ"):
            for old_kw in ("EVAL_ENERGY_FORCES", "EVAL_FORCES"):
                for kv in sec.iter_keywords(old_kw):
                    diags.append(
                        Diagnostic(
                            "warning",
                            "DEP002",
                            f"MOTION/MD/REFTRAJ/{old_kw} was removed in CP2K 2026.1 (use the unified EVAL keyword instead)",
                            kv.file_path,
                            kv.line,
                        )
                    )

        if not sec.preserved:
            for kv in sec.iter_keywords():
                if kv.canonical_key in REMOVED_KEYWORDS_GLOBAL:
                    diags.append(
                        Diagnostic(
                            "warning",
                            "DEP004",
                            f"Keyword '{kv.canonical_key}': {REMOVED_KEYWORDS_GLOBAL[kv.canonical_key]}",
                            kv.file_path,
                            kv.line,
                        )
                    )
                full_kw_path = path + (kv.canonical_key,)
                if full_kw_path in REMOVED_VALUES_BY_PATH:
                    val_upper = kv.value.strip().upper()
                    if val_upper in REMOVED_VALUES_BY_PATH[full_kw_path]:
                        diags.append(
                            Diagnostic("warning", "DEP004", REMOVED_VALUES_BY_PATH[full_kw_path][val_upper], kv.file_path, kv.line)
                        )


def validate_document(doc: Document, schema: Optional[CP2KXmlSchema] = None) -> List[Diagnostic]:
    """Run semantic, compatibility, CP2K 2025/2026 deprecation, and optional XML checks on an AST."""
    diagnostics: List[Diagnostic] = list(doc.diagnostics)
    det = detect_calculation(doc)

    if doc.find_section("GLOBAL") is None:
        diagnostics.append(Diagnostic("warning", "SEM011", "Missing '&GLOBAL' section", doc.file_path))
    force_evals = doc.iter_sections("FORCE_EVAL")
    if not force_evals:
        diagnostics.append(Diagnostic("warning", "SEM011", "Missing '&FORCE_EVAL' section", doc.file_path))

    for fe in force_evals:
        _validate_force_eval(fe, det.run_type, det.task, diagnostics)

    # Warn if VIBRATIONAL_ANALYSIS explicitly sets NPROC_REP=1 on large systems (>= 60 atoms)
    vib_sec = doc.find_section("VIBRATIONAL_ANALYSIS")
    if vib_sec is not None:
        nproc_rep = _try_int(vib_sec.get_value("NPROC_REP"))
        if nproc_rep == 1:
            natoms = 0
            for fe in force_evals:
                subsys = fe.find_section("SUBSYS")
                coord = subsys.find_section("COORD") if subsys is not None else None
                if coord is not None:
                    natoms += sum(
                        1
                        for kv in coord.iter_keywords()
                        if kv.canonical_key not in ("UNIT", "SCALED", "DEFAULT_KEYWORD")
                    )
            if natoms >= 60:
                diagnostics.append(
                    Diagnostic(
                        "warning",
                        "SEM014",
                        f"VIBRATIONAL_ANALYSIS uses NPROC_REP 1 on a {natoms}-atom system "
                        "(spawns 1 single-core replica per MPI rank, risking OOM on multi-core nodes; "
                        "consider NPROC_REP 4/8/16 dividing your total MPI cores)",
                        vib_sec.file_path,
                        vib_sec.line,
                    )
                )

    _validate_deprecations(doc, diagnostics)

    if schema is not None:
        diagnostics.extend(schema.validate(doc))

    return diagnostics


def validate_file(
    path: Path,
    schema_path: Optional[Path] = None,
    initial_vars: Optional[Dict[str, str]] = None,
) -> Tuple[List[Diagnostic], PreprocessResult, Document]:
    """Preprocess, parse, and validate a CP2K input file on disk."""
    pp = preprocess_file(path, initial_vars=initial_vars)
    doc = parse_source_lines(pp.lines, file_path=str(path.resolve()))
    schema = CP2KXmlSchema.from_file(schema_path) if schema_path else None
    diags = list(pp.diagnostics) + validate_document(doc, schema=schema)
    return diags, pp, doc


def validate_text(
    text: str,
    file_path: Optional[str] = None,
    base_dir: Optional[Path] = None,
    schema: Optional[CP2KXmlSchema] = None,
    initial_vars: Optional[Dict[str, str]] = None,
) -> Tuple[List[Diagnostic], PreprocessResult, Document]:
    """Preprocess, parse, and validate CP2K input text in memory."""
    pp = preprocess_text(text, file_path=file_path, base_dir=base_dir, initial_vars=initial_vars)
    doc = parse_source_lines(pp.lines, file_path=file_path or "<memory>")
    diags = list(pp.diagnostics) + validate_document(doc, schema=schema)
    return diags, pp, doc
