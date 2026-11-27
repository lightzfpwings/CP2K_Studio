"""Multiwfn-inspired pre-defined CP2K 2026 calculation mode & precision presets with persistence.

Covers 8 Calculation Mode templates (`energy`, `geo_opt`, `cell_opt`, `ci_neb`, `bsse`, `md_nvt`,
`freq_vib`, `pdos_multiwfn`) and 4 Precision presets (`fast`, `standard`, `accurate`, `ultra`):
- Calculation Mode templates control task type, functional/dispersion, SCF solver, motion/MD/BAND/
  BSSE/frequency workflow, and output blocks.
- Precision presets control multigrid cutoff, QS accuracy, SCF convergence, and geometry/cell
  optimization convergence thresholds.
- Users can customize and save overrides for both Calculation Mode templates and Precision presets
  (persisted in `~/.cp2k_studio/predefined_templates.json`), or restore all built-in factory
  defaults at any time.
- Applying any template/precision combination strictly preserves the active project's atomic
  structure (`&COORD`/`&TOPOLOGY`), basis sets & potentials (`&KIND`, `BASIS_SET_FILE_NAME`,
  `POTENTIAL_FILE_NAME`), unit cell (`&CELL`), and fixed-atom constraints (`&FIXED_ATOMS`).
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from cp2k_tools import (
    CP2KPlugin,
    Document,
    KeyValueNode,
    SectionNode,
    delete_param,
    format_document,
    set_param,
)

from cp2k_studio.core.i18n import get_language_manager
from cp2k_studio.core.structure_bridge import (
    StructureData,
    apply_fixed_atoms_to_document,
    apply_structure_to_document,
    compute_bonds,
    compute_periodic_bonds,
    find_molecule_component,
    format_fixed_atoms_list,
)

TEMPLATE_STORE_SCHEMA_VERSION = 1
DEFAULT_PRECISION_ID = "standard"

# Optional override path (primarily for deterministic isolated testing)
_USER_TEMPLATES_PATH_OVERRIDE: Optional[Path] = None


@dataclass(frozen=True)
class CP2KTemplateSpec:
    """Metadata for a pre-defined CP2K calculation mode template."""

    template_id: str
    short_en: str
    short_zh: str
    name_en: str
    name_zh: str
    desc_en: str
    desc_zh: str
    run_type: str

    def short_name(self, *, is_cjk: Optional[bool] = None) -> str:
        cjk = get_language_manager().is_cjk if is_cjk is None else is_cjk
        return self.short_zh if cjk else self.short_en

    def display_name(self, *, is_cjk: Optional[bool] = None) -> str:
        cjk = get_language_manager().is_cjk if is_cjk is None else is_cjk
        return self.name_zh if cjk else self.name_en

    def description(self, *, is_cjk: Optional[bool] = None) -> str:
        cjk = get_language_manager().is_cjk if is_cjk is None else is_cjk
        return self.desc_zh if cjk else self.desc_en


@dataclass(frozen=True)
class CP2KPrecisionSpec:
    """Metadata and default parameter map for a CP2K precision preset tier."""

    precision_id: str
    name_en: str
    name_zh: str
    desc_en: str
    desc_zh: str
    params: Tuple[Tuple[str, str], ...]

    def display_name(self, *, is_cjk: Optional[bool] = None) -> str:
        cjk = get_language_manager().is_cjk if is_cjk is None else is_cjk
        return self.name_zh if cjk else self.name_en

    def description(self, *, is_cjk: Optional[bool] = None) -> str:
        cjk = get_language_manager().is_cjk if is_cjk is None else is_cjk
        return self.desc_zh if cjk else self.desc_en

    def default_params_dict(self) -> Dict[str, str]:
        return dict(self.params)


PREDEFINED_TEMPLATES: Tuple[CP2KTemplateSpec, ...] = (
    CP2KTemplateSpec(
        "energy",
        "Energy",
        "单点能量",
        "Single-Point Energy (PBE-D3(BJ))",
        "单点能量计算 (Energy · PBE-D3(BJ))",
        "Multiwfn-style single-point energy with PBE-D3(BJ) and OT DIIS.",
        "参考 Multiwfn 风格的 PBE-D3(BJ) 单点能量模板（OT DIIS 求解器）。",
        "ENERGY",
    ),
    CP2KTemplateSpec(
        "geo_opt",
        "Geo Opt",
        "结构优化",
        "Geometry Optimization (GEO_OPT)",
        "结构优化 (GEO_OPT · BFGS)",
        "Fixed-cell atomic relaxation using BFGS and XYZ trajectory output.",
        "固定晶胞的原子坐标几何优化模板（BFGS 优化器 + 轨迹输出）。",
        "GEO_OPT",
    ),
    CP2KTemplateSpec(
        "cell_opt",
        "Cell Opt",
        "晶胞优化",
        "Cell Optimization (CELL_OPT)",
        "晶胞优化 (CELL_OPT · 含应力张量)",
        "Simultaneous cell and atomic relaxation with analytical stress tensor and DIRECT_CELL_OPT.",
        "同时优化晶胞参数与原子坐标（解析应力张量 + DIRECT_CELL_OPT）。",
        "CELL_OPT",
    ),
    CP2KTemplateSpec(
        "tddft",
        "TDDFPT",
        "激发态 TDDFT",
        "Excited States / UV-Vis (TDDFPT)",
        "电子激发态与吸收光谱 (TDDFPT · Multiwfn)",
        "Linear-response TDDFPT excited states with Diagonalization and MO_MOLDEN output for Multiwfn NTO/UV-Vis analysis.",
        "基于 &PROPERTIES/&TDDFPT 的激发态计算（对角化 + 无展宽 + MO_MOLDEN 波函数输出，便于 Multiwfn 激发态分析）。",
        "ENERGY",
    ),
    CP2KTemplateSpec(
        "ci_neb",
        "CI-NEB",
        "过渡态 CI-NEB",
        "Transition State Search (CI-NEB)",
        "过渡态搜索 (CI-NEB · BAND)",
        "Climbing-Image Nudged Elastic Band reaction pathway search under &MOTION/&BAND.",
        "基于 &MOTION/&BAND 的爬坡微动弹性带（CI-NEB）过渡态与反应路径搜索模板。",
        "BAND",
    ),
    CP2KTemplateSpec(
        "bsse",
        "BSSE",
        "BSSE 校正",
        "BSSE Counterpoise Correction",
        "基组重叠误差校正 (BSSE)",
        "Fragment interaction energy with &FORCE_EVAL/&BSSE (auto-detects molecular fragments when present).",
        "基于 &FORCE_EVAL/&BSSE 的片段相互作用能模板（多分子体系自动划分片段原子列表）。",
        "BSSE",
    ),
    CP2KTemplateSpec(
        "md_nvt",
        "AIMD (NVT)",
        "分子动力学",
        "AIMD Molecular Dynamics (NVT · CSVR)",
        "从头算分子动力学 (AIMD · NVT/CSVR)",
        "Canonical NVT molecular dynamics at 300 K with CSVR thermostat and 0.5 fs timestep.",
        "300 K 正则系综（NVT + CSVR 热浴，0.5 fs 步长）从头算分子动力学模板。",
        "MD",
    ),
    CP2KTemplateSpec(
        "freq_vib",
        "Frequency",
        "振动频率",
        "Vibrational Analysis / Frequency",
        "振动频率分析 (Vibrational Analysis)",
        "Finite-difference Hessian with IR intensities, thermochemistry, and Molden normal-mode output.",
        "有限差分振动频率、红外强度、热化学与 Molden 简正模式输出模板（建议配合高精度预设）。",
        "VIBRATIONAL_ANALYSIS",
    ),
    CP2KTemplateSpec(
        "pdos_multiwfn",
        "PDOS / WFN",
        "PDOS / 波函数",
        "PDOS & Electronic Structure (Multiwfn)",
        "PDOS 与电子结构波函数 (Multiwfn 分析)",
        "Diagonalization + Fermi-Dirac smearing with PDOS, MO_CUBES, and Molden wavefunction export.",
        "对角化 + 展宽 + PDOS / MO_CUBES / Molden 波函数导出模板，便于 Multiwfn 后处理分析。",
        "ENERGY",
    ),
)

PREDEFINED_PRECISIONS: Tuple[CP2KPrecisionSpec, ...] = (
    CP2KPrecisionSpec(
        "fast",
        "Fast",
        "快速",
        "Multiwfn fast screening: CUTOFF 300 Ry, REL_CUTOFF 40 Ry, EPS_SCF 1E-5, OT 25×10.",
        "Multiwfn 快速粗算：CUTOFF 300 Ry，REL_CUTOFF 40 Ry，EPS_SCF 1E-5，OT 循环 25×10。",
        (
            ("FORCE_EVAL.DFT.MGRID.CUTOFF", "300"),
            ("FORCE_EVAL.DFT.MGRID.REL_CUTOFF", "40"),
            ("FORCE_EVAL.DFT.MGRID.NGRIDS", "4"),
            ("FORCE_EVAL.DFT.QS.EPS_DEFAULT", "1.0E-10"),
            ("FORCE_EVAL.DFT.SCF.EPS_SCF", "1.0E-5"),
            ("FORCE_EVAL.DFT.SCF.MAX_SCF", "25"),
            ("FORCE_EVAL.DFT.SCF.MAX_SCF_HISTORY", "0"),
            ("FORCE_EVAL.DFT.SCF.MAX_DIIS", "4"),
            ("FORCE_EVAL.DFT.SCF.OUTER_SCF.EPS_SCF", "1.0E-5"),
            ("FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF", "10"),
            ("MOTION.GEO_OPT.MAX_FORCE", "1.0E-3"),
            ("MOTION.GEO_OPT.RMS_FORCE", "6.0E-4"),
            ("MOTION.GEO_OPT.MAX_DR", "6.0E-3"),
            ("MOTION.GEO_OPT.RMS_DR", "3.0E-3"),
        ),
    ),
    CP2KPrecisionSpec(
        "standard",
        "Standard",
        "标准",
        "Multiwfn recommended default: CUTOFF 400 Ry, REL_CUTOFF 55 Ry, EPS_SCF 1E-6, OT 25×20.",
        "Multiwfn 推荐默认：CUTOFF 400 Ry，REL_CUTOFF 55 Ry，EPS_SCF 1E-6，OT 循环 25×20。",
        (
            ("FORCE_EVAL.DFT.MGRID.CUTOFF", "400"),
            ("FORCE_EVAL.DFT.MGRID.REL_CUTOFF", "55"),
            ("FORCE_EVAL.DFT.MGRID.NGRIDS", "4"),
            ("FORCE_EVAL.DFT.QS.EPS_DEFAULT", "1.0E-10"),
            ("FORCE_EVAL.DFT.SCF.EPS_SCF", "1.0E-6"),
            ("FORCE_EVAL.DFT.SCF.MAX_SCF", "25"),
            ("FORCE_EVAL.DFT.SCF.MAX_SCF_HISTORY", "0"),
            ("FORCE_EVAL.DFT.SCF.MAX_DIIS", "8"),
            ("FORCE_EVAL.DFT.SCF.OUTER_SCF.EPS_SCF", "1.0E-6"),
            ("FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF", "20"),
            ("MOTION.GEO_OPT.MAX_FORCE", "4.5E-4"),
            ("MOTION.GEO_OPT.RMS_FORCE", "3.0E-4"),
            ("MOTION.GEO_OPT.MAX_DR", "3.0E-3"),
            ("MOTION.GEO_OPT.RMS_DR", "1.5E-3"),
        ),
    ),
    CP2KPrecisionSpec(
        "accurate",
        "Accurate",
        "高精度",
        "Multiwfn high-accuracy (Cell Opt / Freq / publication): CUTOFF 600 Ry, REL_CUTOFF 60 Ry, NGRIDS 5, EPS_SCF 1E-7, OT 30×25.",
        "Multiwfn 高精度（晶胞优化/频率/发表推荐）：CUTOFF 600 Ry，REL_CUTOFF 60 Ry，NGRIDS 5，EPS_SCF 1E-7，OT 循环 30×25。",
        (
            ("FORCE_EVAL.DFT.MGRID.CUTOFF", "600"),
            ("FORCE_EVAL.DFT.MGRID.REL_CUTOFF", "60"),
            ("FORCE_EVAL.DFT.MGRID.NGRIDS", "5"),
            ("FORCE_EVAL.DFT.QS.EPS_DEFAULT", "1.0E-12"),
            ("FORCE_EVAL.DFT.SCF.EPS_SCF", "1.0E-7"),
            ("FORCE_EVAL.DFT.SCF.MAX_SCF", "30"),
            ("FORCE_EVAL.DFT.SCF.MAX_SCF_HISTORY", "0"),
            ("FORCE_EVAL.DFT.SCF.MAX_DIIS", "8"),
            ("FORCE_EVAL.DFT.SCF.OUTER_SCF.EPS_SCF", "1.0E-7"),
            ("FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF", "25"),
            ("MOTION.GEO_OPT.MAX_FORCE", "1.5E-4"),
            ("MOTION.GEO_OPT.RMS_FORCE", "1.0E-4"),
            ("MOTION.GEO_OPT.MAX_DR", "1.5E-3"),
            ("MOTION.GEO_OPT.RMS_DR", "8.0E-4"),
        ),
    ),
    CP2KPrecisionSpec(
        "ultra",
        "Ultra",
        "极高精度",
        "Benchmark-grade precision: CUTOFF 800 Ry, REL_CUTOFF 70 Ry, NGRIDS 5, EPS_DEFAULT 1E-14, EPS_SCF 1E-8, OT 40×30.",
        "基准测试级极高精度：CUTOFF 800 Ry，REL_CUTOFF 70 Ry，NGRIDS 5，EPS_DEFAULT 1E-14，EPS_SCF 1E-8，OT 循环 40×30。",
        (
            ("FORCE_EVAL.DFT.MGRID.CUTOFF", "800"),
            ("FORCE_EVAL.DFT.MGRID.REL_CUTOFF", "70"),
            ("FORCE_EVAL.DFT.MGRID.NGRIDS", "5"),
            ("FORCE_EVAL.DFT.QS.EPS_DEFAULT", "1.0E-14"),
            ("FORCE_EVAL.DFT.SCF.EPS_SCF", "1.0E-8"),
            ("FORCE_EVAL.DFT.SCF.MAX_SCF", "40"),
            ("FORCE_EVAL.DFT.SCF.MAX_SCF_HISTORY", "0"),
            ("FORCE_EVAL.DFT.SCF.MAX_DIIS", "10"),
            ("FORCE_EVAL.DFT.SCF.OUTER_SCF.EPS_SCF", "1.0E-8"),
            ("FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF", "30"),
            ("MOTION.GEO_OPT.MAX_FORCE", "5.0E-5"),
            ("MOTION.GEO_OPT.RMS_FORCE", "3.0E-5"),
            ("MOTION.GEO_OPT.MAX_DR", "5.0E-4"),
            ("MOTION.GEO_OPT.RMS_DR", "3.0E-4"),
        ),
    ),
)

_TEMPLATE_BY_ID: Dict[str, CP2KTemplateSpec] = {t.template_id: t for t in PREDEFINED_TEMPLATES}
_PRECISION_BY_ID: Dict[str, CP2KPrecisionSpec] = {p.precision_id: p for p in PREDEFINED_PRECISIONS}


def list_predefined_templates() -> List[CP2KTemplateSpec]:
    return list(PREDEFINED_TEMPLATES)


def get_predefined_template(template_id: str) -> Optional[CP2KTemplateSpec]:
    return _TEMPLATE_BY_ID.get(template_id)


def list_precision_presets() -> List[CP2KPrecisionSpec]:
    return list(PREDEFINED_PRECISIONS)


def get_precision_preset(precision_id: str) -> Optional[CP2KPrecisionSpec]:
    return _PRECISION_BY_ID.get(precision_id)


# Sections and keywords excluded from the Predefined Parameters view (Structure, Basis Sets, Cell, & Names)
EXCLUDED_PREDEFINED_SECTIONS: frozenset[str] = frozenset(
    {
        "FORCE_EVAL.SUBSYS.CELL",
        "FORCE_EVAL.SUBSYS.COORD",
        "FORCE_EVAL.SUBSYS.TOPOLOGY",
        "FORCE_EVAL.SUBSYS.KIND",
        "FORCE_EVAL.SUBSYS.VELOCITY",
        "FORCE_EVAL.SUBSYS.CORE_COORD",
        "FORCE_EVAL.SUBSYS.SHELL_COORD",
        "FORCE_EVAL.BSSE.FRAGMENT",
        "MOTION.BAND.REPLICA",
    }
)

EXCLUDED_PREDEFINED_KEYWORDS: frozenset[str] = frozenset(
    {
        "GLOBAL.PROJECT",
        "GLOBAL.PROJECT_NAME",
        "FORCE_EVAL.DFT.BASIS_SET_FILE_NAME",
        "FORCE_EVAL.DFT.POTENTIAL_FILE_NAME",
        "FORCE_EVAL.DFT.WFN_RESTART_FILE_NAME",
        "FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL.PARAMETER_FILE_NAME",
        "FORCE_EVAL.DFT.XC.VDW_POTENTIAL.NON_LOCAL.KERNEL_FILE_NAME",
    }
)

# Canonical parameter paths managed exclusively in the Precision Preset tab (zero overlap with Mode tab)
PRECISION_MANAGED_PATHS: frozenset[str] = frozenset(
    {
        "FORCE_EVAL.DFT.MGRID.CUTOFF",
        "FORCE_EVAL.DFT.MGRID.REL_CUTOFF",
        "FORCE_EVAL.DFT.MGRID.NGRIDS",
        "FORCE_EVAL.DFT.QS.EPS_DEFAULT",
        "FORCE_EVAL.DFT.SCF.EPS_SCF",
        "FORCE_EVAL.DFT.SCF.MAX_SCF",
        "FORCE_EVAL.DFT.SCF.MAX_SCF_HISTORY",
        "FORCE_EVAL.DFT.SCF.MAX_DIIS",
        "FORCE_EVAL.DFT.SCF.OUTER_SCF.EPS_SCF",
        "FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF",
        "MOTION.GEO_OPT.MAX_FORCE",
        "MOTION.GEO_OPT.RMS_FORCE",
        "MOTION.GEO_OPT.MAX_DR",
        "MOTION.GEO_OPT.RMS_DR",
        "MOTION.CELL_OPT.MAX_FORCE",
        "MOTION.CELL_OPT.RMS_FORCE",
        "MOTION.CELL_OPT.MAX_DR",
        "MOTION.CELL_OPT.RMS_DR",
        "MOTION.BAND.CONVERGENCE_CONTROL.MAX_FORCE",
        "MOTION.BAND.CONVERGENCE_CONTROL.MAX_DR",
    }
)


def is_excluded_predefined_section(section_path: str) -> bool:
    """Return True if `section_path` belongs to atomic structure, basis sets, unit cell, or file stubs."""
    norm = section_path.strip().upper()
    for excluded in EXCLUDED_PREDEFINED_SECTIONS:
        if norm == excluded or norm.startswith(f"{excluded}."):
            return True
    return False


def is_excluded_predefined_keyword(section_path: str, canonical_key: str) -> bool:
    """Return True if keyword is a project name, filename, or basis/potential library path."""
    kw = canonical_key.strip().upper()
    if kw in ("FILENAME", "PROJECT", "PROJECT_NAME") or kw.endswith("_FILE_NAME"):
        return True
    full = f"{section_path.strip().upper()}.{kw}"
    return full in EXCLUDED_PREDEFINED_KEYWORDS


def is_precision_managed_keyword(section_path: str, canonical_key: str) -> bool:
    """Return True if `section_path.canonical_key` is controlled by the Precision Preset tier."""
    full = f"{section_path.strip().upper()}.{canonical_key.strip().upper()}"
    return full in PRECISION_MANAGED_PATHS


# ----------------------------------------------------------------------
# Persistent User Overrides & Factory Reset
# ----------------------------------------------------------------------
def default_user_templates_path() -> Path:
    """Return the persistent JSON path storing user-customized mode & precision templates."""
    if _USER_TEMPLATES_PATH_OVERRIDE is not None:
        return _USER_TEMPLATES_PATH_OVERRIDE
    return Path.home() / ".cp2k_studio" / "predefined_templates.json"


def set_user_templates_path(path: Optional[Path | str]) -> None:
    """Override the persistent template store path (useful for tests or portable setups)."""
    global _USER_TEMPLATES_PATH_OVERRIDE
    _USER_TEMPLATES_PATH_OVERRIDE = Path(path) if path is not None else None


def load_user_template_overrides() -> Dict[str, Any]:
    """Load saved user template overrides from disk (returns empty dicts if none exist)."""
    path = default_user_templates_path()
    empty: Dict[str, Any] = {"mode_templates": {}, "precision_presets": {}}
    try:
        if not path.is_file():
            return empty
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return empty
        modes = raw.get("mode_templates")
        precs = raw.get("precision_presets")
        return {
            "mode_templates": {
                str(k): str(v) for k, v in modes.items() if isinstance(k, str) and isinstance(v, str)
            }
            if isinstance(modes, dict)
            else {},
            "precision_presets": {
                str(k): {
                    str(pk): str(pv)
                    for pk, pv in v.items()
                    if isinstance(pk, str) and pv is not None
                }
                for k, v in precs.items()
                if isinstance(k, str) and isinstance(v, dict)
            }
            if isinstance(precs, dict)
            else {},
        }
    except Exception:
        return empty


def _write_user_template_overrides(data: Dict[str, Any]) -> Path:
    path = default_user_templates_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": TEMPLATE_STORE_SCHEMA_VERSION,
        "mode_templates": dict(data.get("mode_templates") or {}),
        "precision_presets": dict(data.get("precision_presets") or {}),
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def save_mode_template_override(template_id: str, template_text: str) -> Path:
    """Persistently save customized calculation mode template text, overwriting the active template."""
    if template_id not in _TEMPLATE_BY_ID:
        raise ValueError(f"Unknown CP2K template id: {template_id}")
    data = load_user_template_overrides()
    data["mode_templates"][template_id] = template_text.replace("\r\n", "\n")
    return _write_user_template_overrides(data)


def save_precision_preset_override(precision_id: str, params: Mapping[str, str]) -> Path:
    """Persistently save customized precision preset parameters, overwriting the active tier."""
    if precision_id not in _PRECISION_BY_ID:
        raise ValueError(f"Unknown CP2K precision preset id: {precision_id}")
    data = load_user_template_overrides()
    data["precision_presets"][precision_id] = {str(k): str(v).strip() for k, v in params.items()}
    return _write_user_template_overrides(data)


def get_effective_precision_params(
    precision_id: str,
    *,
    use_factory: bool = False,
) -> Dict[str, str]:
    """Return the active parameter map for `precision_id` (user override merged over factory defaults)."""
    spec = _PRECISION_BY_ID.get(precision_id) or _PRECISION_BY_ID[DEFAULT_PRECISION_ID]
    merged = spec.default_params_dict()
    if not use_factory:
        overrides = load_user_template_overrides()["precision_presets"].get(spec.precision_id)
        if overrides:
            merged.update(overrides)
    return merged


def is_mode_template_customized(template_id: str) -> bool:
    return template_id in load_user_template_overrides()["mode_templates"]


def is_precision_preset_customized(precision_id: str) -> bool:
    return precision_id in load_user_template_overrides()["precision_presets"]


def has_any_custom_templates() -> bool:
    data = load_user_template_overrides()
    return bool(data["mode_templates"] or data["precision_presets"])


def restore_factory_templates() -> bool:
    """Clear all saved custom template & precision overrides, restoring initial factory defaults."""
    path = default_user_templates_path()
    if path.is_file():
        path.unlink()
        return True
    return False


def apply_precision_to_document(
    doc: Document,
    precision_id: str = DEFAULT_PRECISION_ID,
    *,
    params_override: Optional[Mapping[str, str]] = None,
    use_factory: bool = False,
) -> Document:
    """Apply a Precision Preset's grid, SCF, and optimization thresholds onto `doc` in-place."""
    params = (
        dict(params_override)
        if params_override is not None
        else get_effective_precision_params(precision_id, use_factory=use_factory)
    )

    # 1. Core DFT multigrid / QS / inner SCF parameters
    fe = doc.find_section("FORCE_EVAL")
    dft = fe.find_section("DFT") if fe is not None else None
    scf = dft.find_section("SCF") if dft is not None else None
    has_ot = scf is not None and scf.find_section("OT") is not None

    for path in (
        "FORCE_EVAL.DFT.MGRID.CUTOFF",
        "FORCE_EVAL.DFT.MGRID.REL_CUTOFF",
        "FORCE_EVAL.DFT.MGRID.NGRIDS",
        "FORCE_EVAL.DFT.QS.EPS_DEFAULT",
        "FORCE_EVAL.DFT.SCF.EPS_SCF",
    ):
        val = params.get(path)
        if val:
            set_param(doc, path, val, create_missing=True, source="studio")

    # Inner MAX_SCF: OT uses compact inner cycles (25-40) paired with OUTER_SCF preconditioner rebuilds;
    # Diagonalization has no OUTER_SCF, so scale small OT-style counts cleanly (e.g. 25 -> 125)
    raw_max_scf = (params.get("FORCE_EVAL.DFT.SCF.MAX_SCF") or "").strip()
    if raw_max_scf:
        eff_max_scf = raw_max_scf
        if not has_ot:
            try:
                m_int = int(float(raw_max_scf.split()[0]))
                if 0 < m_int < 80:
                    eff_max_scf = str(m_int * 5)
            except (ValueError, IndexError):
                pass
        set_param(doc, "FORCE_EVAL.DFT.SCF.MAX_SCF", eff_max_scf, create_missing=True, source="studio")

    # MAX_DIIS applies only to Diagonalization/Pulay mixing (conflicts with direct &OT)
    if has_ot:
        delete_param(doc, "FORCE_EVAL.DFT.SCF.MAX_DIIS", source="studio")
    else:
        max_diis = params.get("FORCE_EVAL.DFT.SCF.MAX_DIIS")
        if max_diis:
            set_param(doc, "FORCE_EVAL.DFT.SCF.MAX_DIIS", max_diis, create_missing=True, source="studio")

    # MAX_SCF_HISTORY: write when > 0, omit when 0 (CP2K default = use MAX_SCF)
    hist_raw = (params.get("FORCE_EVAL.DFT.SCF.MAX_SCF_HISTORY") or "0").strip()
    try:
        hist_int = int(float(hist_raw.split()[0]))
    except (ValueError, IndexError):
        hist_int = 0
    if hist_int > 0:
        set_param(
            doc,
            "FORCE_EVAL.DFT.SCF.MAX_SCF_HISTORY",
            str(hist_int),
            create_missing=True,
            source="studio",
        )
    else:
        delete_param(doc, "FORCE_EVAL.DFT.SCF.MAX_SCF_HISTORY", source="studio")

    # 2. OUTER_SCF (EPS_SCF & MAX_SCF) only if &OUTER_SCF already exists in &SCF (OT mode)
    outer_scf = scf.find_section("OUTER_SCF") if scf is not None else None
    if outer_scf is not None and has_ot:
        outer_eps = params.get("FORCE_EVAL.DFT.SCF.OUTER_SCF.EPS_SCF")
        if outer_eps:
            set_param(
                doc,
                "FORCE_EVAL.DFT.SCF.OUTER_SCF.EPS_SCF",
                outer_eps,
                create_missing=False,
                source="studio",
            )
        outer_max = params.get("FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF")
        if outer_max:
            set_param(
                doc,
                "FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF",
                outer_max,
                create_missing=True,
                source="studio",
            )

    # 3. Geometry / Cell / CI-NEB convergence thresholds only where those sections exist
    motion = doc.find_section("MOTION")
    if motion is not None:
        opt_keys = (
            ("MAX_FORCE", "MOTION.GEO_OPT.MAX_FORCE"),
            ("RMS_FORCE", "MOTION.GEO_OPT.RMS_FORCE"),
            ("MAX_DR", "MOTION.GEO_OPT.MAX_DR"),
            ("RMS_DR", "MOTION.GEO_OPT.RMS_DR"),
        )
        if motion.find_section("GEO_OPT") is not None:
            for kw, src_key in opt_keys:
                val = params.get(src_key)
                if val:
                    set_param(doc, f"MOTION.GEO_OPT.{kw}", val, create_missing=False, source="studio")
        if motion.find_section("CELL_OPT") is not None:
            for kw, src_key in opt_keys:
                val = params.get(src_key)
                if val:
                    set_param(doc, f"MOTION.CELL_OPT.{kw}", val, create_missing=False, source="studio")
        band = motion.find_section("BAND")
        if band is not None and band.find_section("CONVERGENCE_CONTROL") is not None:
            for kw, src_key in (
                ("MAX_FORCE", "MOTION.GEO_OPT.MAX_FORCE"),
                ("MAX_DR", "MOTION.GEO_OPT.MAX_DR"),
            ):
                val = params.get(src_key)
                if val:
                    set_param(
                        doc,
                        f"MOTION.BAND.CONVERGENCE_CONTROL.{kw}",
                        val,
                        create_missing=False,
                        source="studio",
                    )

    return doc


_D3_COMPATIBLE_FUNCTIONALS: frozenset[str] = frozenset(
    {
        "PBE",
        "REVPBE",
        "PBESOL",
        "BLYP",
        "BP",
        "PBE0",
        "B3LYP",
        "HSE06",
        "OLYP",
        "TPSS",
        "SCAN",
        "HCTH120",
    }
)


def _format_cell_matrix_nodes(cell_mat, periodic_str: str) -> List[KeyValueNode]:
    """Build Multiwfn-style 3x3 Cartesian lattice matrix nodes (`A`, `B`, `C`, `PERIODIC`)."""
    return [
        KeyValueNode(
            key="A",
            raw_key="A",
            value=f"{cell_mat[0, 0]:14.8f} {cell_mat[0, 1]:14.8f} {cell_mat[0, 2]:14.8f}",
            raw_body=f"      A  {cell_mat[0, 0]:14.8f} {cell_mat[0, 1]:14.8f} {cell_mat[0, 2]:14.8f}",
        ),
        KeyValueNode(
            key="B",
            raw_key="B",
            value=f"{cell_mat[1, 0]:14.8f} {cell_mat[1, 1]:14.8f} {cell_mat[1, 2]:14.8f}",
            raw_body=f"      B  {cell_mat[1, 0]:14.8f} {cell_mat[1, 1]:14.8f} {cell_mat[1, 2]:14.8f}",
        ),
        KeyValueNode(
            key="C",
            raw_key="C",
            value=f"{cell_mat[2, 0]:14.8f} {cell_mat[2, 1]:14.8f} {cell_mat[2, 2]:14.8f}",
            raw_body=f"      C  {cell_mat[2, 0]:14.8f} {cell_mat[2, 1]:14.8f} {cell_mat[2, 2]:14.8f}",
        ),
        KeyValueNode(
            key="PERIODIC",
            raw_key="PERIODIC",
            value=periodic_str,
            raw_body=f"      PERIODIC {periodic_str}",
        ),
    ]


def _ensure_subsys_before_dft_in_force_eval(force_eval: SectionNode) -> None:
    """Position `&SUBSYS` (`&CELL`, `&COORD`, `&KIND`) before `&DFT` (Multiwfn convention)."""
    subsys_idx = next(
        (i for i, ch in enumerate(force_eval.children) if isinstance(ch, SectionNode) and ch.canonical_name == "SUBSYS"),
        None,
    )
    dft_idx = next(
        (i for i, ch in enumerate(force_eval.children) if isinstance(ch, SectionNode) and ch.canonical_name == "DFT"),
        None,
    )
    if subsys_idx is not None and dft_idx is not None and subsys_idx > dft_idx:
        node = force_eval.children.pop(subsys_idx)
        force_eval.children.insert(dft_idx, node)


def sanitize_cp2k_template_conflicts(
    doc: Document,
    *,
    structure: Optional[StructureData] = None,
) -> Document:
    """Resolve known CP2K manual & forum parameter conflicts and enforce Multiwfn layout in-place.

    Rules enforced:
    1. Multiwfn layout: `&SUBSYS` (`&CELL` 3x3 matrix + `&COORD` + `&KIND`) placed before `&DFT`.
    2. `&OT` vs `&DIAGONALIZATION` mutual exclusion:
       - Direct `&OT` strips `&DIAGONALIZATION`, `&MIXING`, `&SMEAR`, `ADDED_MOS`, `CHOLESKY`, `MAX_DIIS`.
       - `&OT` with `MINIMIZER DIIS`/`BROYDEN` strips unused `LINESEARCH` (CG/SD only).
       - `&DIAGONALIZATION` (without `&OT`) strips `&OUTER_SCF`.
    3. Spin consistency: `MULTIPLICITY > 1` forces `UKS TRUE` (unless `ROKS TRUE`).
    4. XC / vdW consistency: `POTENTIAL_TYPE NONE` strips `&PAIR_POTENTIAL`/`&NON_LOCAL`; `LDA`/`PADE`
       strip `&VDW_POTENTIAL` (absent from `dftd3.dat`); `STRESS_TENSOR ANALYTICAL` forces
       `CALCULATE_C9_TERM FALSE`.
    5. Periodicity consistency: `&CELL PERIODIC` syncs `&POISSON`; periodic `&MOTION/&BAND` (CI-NEB)
       disables `ROTATE_FRAMES` and `ALIGN_FRAMES`.
    6. Vibrational IR intensities: `&VIBRATIONAL_ANALYSIS / INTENSITIES TRUE` ensures
       `&FORCE_EVAL / &DFT / &PRINT / &MOMENTS` exists with matching `PERIODIC`.
    7. Legacy `&DFT / &PRINT / &MOLDEN` is upgraded to official `&MO_MOLDEN`.
    """
    glob = doc.find_section("GLOBAL")
    run_type = (glob.get_value("RUN_TYPE") or "").strip().upper() if glob is not None else ""

    fe = doc.find_section("FORCE_EVAL")
    if fe is None:
        return doc

    # 1. Multiwfn layout: &SUBSYS before &DFT, and 3x3 matrix &CELL when cell matrix is known
    _ensure_subsys_before_dft_in_force_eval(fe)
    subsys = fe.find_section("SUBSYS")
    cell_sec = subsys.find_section("CELL") if subsys is not None else None
    cell_periodic = "XYZ"
    if cell_sec is not None:
        raw_per = (cell_sec.get_value("PERIODIC") or "XYZ").strip().upper()
        cell_periodic = raw_per or "XYZ"
        if (
            structure is not None
            and structure.has_cell
            and structure.cell is not None
            and cell_sec.get_value("A") is None
        ):
            cell_sec.preserved = True
            cell_sec.children = _format_cell_matrix_nodes(structure.cell, cell_periodic)
    elif structure is not None and structure.has_cell:
        axes = "".join(ax for ax, flag in zip("XYZ", structure.pbc) if flag)
        cell_periodic = axes or "NONE"
    is_non_periodic = cell_periodic == "NONE"

    dft = fe.find_section("DFT")
    if dft is not None:
        # 2. Spin / Multiplicity consistency (MULTIPLICITY > 1 requires UKS TRUE or ROKS TRUE)
        mult_raw = (dft.get_value("MULTIPLICITY") or "").strip()
        try:
            mult_val = int(float(mult_raw.split()[0])) if mult_raw else 1
        except (ValueError, IndexError):
            mult_val = 1
        roks_raw = (dft.get_value("ROKS") or "FALSE").strip().upper()
        if mult_val > 1 and roks_raw not in ("T", "TRUE", ".TRUE.", "YES", "ON", "1"):
            set_param(doc, "FORCE_EVAL.DFT.UKS", "TRUE", create_missing=True, source="studio")

        # 3. SCF OT vs Diagonalization mutual exclusion
        scf = dft.find_section("SCF")
        if scf is not None:
            ot = scf.find_section("OT")
            diag = scf.find_section("DIAGONALIZATION")
            if ot is not None:
                scf.children = [
                    ch
                    for ch in scf.children
                    if not (
                        (isinstance(ch, SectionNode) and ch.canonical_name in ("DIAGONALIZATION", "MIXING", "SMEAR"))
                        or (isinstance(ch, KeyValueNode) and ch.canonical_key in ("ADDED_MOS", "CHOLESKY", "MAX_DIIS"))
                    )
                ]
                ot_min = (ot.get_value("MINIMIZER") or "CG").strip().upper()
                if ot_min in ("DIIS", "BROYDEN"):
                    ot.children = [
                        ch
                        for ch in ot.children
                        if not (isinstance(ch, KeyValueNode) and ch.canonical_key == "LINESEARCH")
                    ]
            elif diag is not None:
                scf.children = [
                    ch
                    for ch in scf.children
                    if not (isinstance(ch, SectionNode) and ch.canonical_name == "OUTER_SCF")
                ]

        # 4. XC Functional / vdW Dispersion / Analytical Stress Tensor conflicts
        stress_val = (fe.get_value("STRESS_TENSOR") or "NONE").strip().upper()
        analytical_stress = stress_val in ("ANALYTICAL", "DIAGONAL_ANALYTICAL")
        xc = dft.find_section("XC")
        if xc is not None:
            xc_func = xc.find_section("XC_FUNCTIONAL")
            xc_name = (xc_func.param or "").strip().upper() if xc_func is not None else ""
            vdw = xc.find_section("VDW_POTENTIAL")
            if vdw is not None:
                pot_type = (vdw.get_value("POTENTIAL_TYPE") or "").strip().upper()
                if xc_name in ("LDA", "PADE"):
                    # LDA/PADE have no entries in dftd3.dat -> CP2K aborts if DFT-D3 is enabled
                    xc.children = [ch for ch in xc.children if ch is not vdw]
                elif pot_type == "NONE":
                    vdw.children = [
                        ch
                        for ch in vdw.children
                        if not (isinstance(ch, SectionNode) and ch.canonical_name in ("PAIR_POTENTIAL", "NON_LOCAL"))
                    ]
                else:
                    pair = vdw.find_section("PAIR_POTENTIAL")
                    if pair is not None:
                        if analytical_stress:
                            c9_raw = (pair.get_value("CALCULATE_C9_TERM") or "").strip().upper()
                            if c9_raw in ("T", "TRUE", ".TRUE.", "YES", "ON", "1"):
                                set_param(
                                    doc,
                                    "FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL.CALCULATE_C9_TERM",
                                    "FALSE",
                                    create_missing=False,
                                    source="studio",
                                )
                        if xc_name in _D3_COMPATIBLE_FUNCTIONALS and pair.get_value("REFERENCE_FUNCTIONAL"):
                            ref_raw = (pair.get_value("REFERENCE_FUNCTIONAL") or "").strip().upper()
                            if ref_raw not in _D3_COMPATIBLE_FUNCTIONALS:
                                set_param(
                                    doc,
                                    "FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL.REFERENCE_FUNCTIONAL",
                                    xc_func.param.strip() if xc_func and xc_func.param else "PBE",
                                    create_missing=False,
                                    source="studio",
                                )

        # 5. Cell periodicity vs Poisson solver & analytical stress tensor
        poisson = dft.find_section("POISSON")
        if is_non_periodic:
            if run_type != "CELL_OPT":
                if poisson is None:
                    set_param(doc, "FORCE_EVAL.DFT.POISSON.PERIODIC", "NONE", create_missing=True, source="studio")
                    set_param(doc, "FORCE_EVAL.DFT.POISSON.POISSON_SOLVER", "MT", create_missing=True, source="studio")
                else:
                    set_param(doc, "FORCE_EVAL.DFT.POISSON.PERIODIC", "NONE", create_missing=True, source="studio")
                    sol = (poisson.get_value("POISSON_SOLVER") or "").strip().upper()
                    if sol in ("", "PERIODIC"):
                        set_param(doc, "FORCE_EVAL.DFT.POISSON.POISSON_SOLVER", "MT", create_missing=True, source="studio")
        else:
            if poisson is not None:
                p_per = (poisson.get_value("PERIODIC") or "").strip().upper()
                p_sol = (poisson.get_value("POISSON_SOLVER") or "").strip().upper()
                if p_per == "NONE" or p_sol in ("MT", "ANALYTIC", "MULTIPOLE"):
                    dft.children = [ch for ch in dft.children if ch is not poisson]

        # 6. Upgrade legacy &DFT/&PRINT/&MOLDEN -> official &MO_MOLDEN
        dft_print = dft.find_section("PRINT")
        if dft_print is not None:
            for ch in dft_print.children:
                if isinstance(ch, SectionNode) and ch.canonical_name == "MOLDEN":
                    ch.name = "MO_MOLDEN"
                    ch.raw_name = "MO_MOLDEN"

    # 7. Vibrational Analysis: INTENSITIES TRUE requires &FORCE_EVAL/&DFT/&PRINT/&MOMENTS
    vib = doc.find_section("VIBRATIONAL_ANALYSIS")
    if vib is not None and dft is not None:
        int_raw = (vib.get_value("INTENSITIES") or "FALSE").strip().upper()
        if int_raw in ("T", "TRUE", ".TRUE.", "YES", "ON", "1"):
            mom_per = "FALSE" if is_non_periodic else "TRUE"
            set_param(
                doc,
                "FORCE_EVAL.DFT.PRINT.MOMENTS.PERIODIC",
                mom_per,
                create_missing=True,
                source="studio",
            )

    # 8. Periodic CI-NEB (&MOTION/&BAND): ROTATE_FRAMES and ALIGN_FRAMES break periodic boundary conditions
    motion = doc.find_section("MOTION")
    band = motion.find_section("BAND") if motion is not None else None
    if band is not None and not is_non_periodic:
        set_param(doc, "MOTION.BAND.ROTATE_FRAMES", "FALSE", create_missing=False, source="studio")
        set_param(doc, "MOTION.BAND.ALIGN_FRAMES", "FALSE", create_missing=False, source="studio")

    # 9. TDDFPT conflicts: RKS_TRIPLETS requires closed-shell RKS (UKS FALSE); &SMEAR conflicts with TDDFPT
    props = fe.find_section("PROPERTIES")
    tddft = props.find_section("TDDFPT") if props is not None else None
    if tddft is not None and dft is not None:
        uks_raw = (dft.get_value("UKS") or "FALSE").strip().upper()
        if uks_raw in ("T", "TRUE", ".TRUE.", "YES", "ON", "1"):
            set_param(doc, "FORCE_EVAL.PROPERTIES.TDDFPT.RKS_TRIPLETS", "FALSE", create_missing=False, source="studio")
        scf = dft.find_section("SCF")
        if scf is not None:
            scf.children = [
                ch for ch in scf.children if not (isinstance(ch, SectionNode) and ch.canonical_name == "SMEAR")
            ]

    return doc


def merge_predefined_document_preserving_system(
    predefined_doc: Document,
    current_doc: Optional[Document],
    current_structure: Optional[StructureData],
) -> Document:
    """Merge a predefined calculation `Document` while keeping Project Name, Structure, Basis Sets, and Cell."""
    merged = copy.deepcopy(predefined_doc)

    # 0. Preserve current GLOBAL.PROJECT / PROJECT_NAME (never managed or overwritten by templates)
    cur_global = current_doc.find_section("GLOBAL") if current_doc is not None else None
    new_global = merged.find_section("GLOBAL")
    if cur_global is not None and new_global is not None:
        cur_proj_kvs = [
            copy.deepcopy(ch)
            for ch in cur_global.children
            if isinstance(ch, KeyValueNode) and ch.canonical_key in ("PROJECT", "PROJECT_NAME")
        ]
        new_global.children = [
            ch
            for ch in new_global.children
            if not (
                isinstance(ch, KeyValueNode) and ch.canonical_key in ("PROJECT", "PROJECT_NAME")
            )
        ]
        if cur_proj_kvs:
            new_global.children = cur_proj_kvs + new_global.children

    cur_fe = current_doc.find_section("FORCE_EVAL") if current_doc is not None else None
    new_fe = merged.find_section("FORCE_EVAL")

    # 1. Preserve current BASIS_SET_FILE_NAME and POTENTIAL_FILE_NAME in &DFT if present
    cur_dft = cur_fe.find_section("DFT") if cur_fe is not None else None
    new_dft = new_fe.find_section("DFT") if new_fe is not None else None
    if cur_dft is not None and new_dft is not None:
        for file_kw in ("BASIS_SET_FILE_NAME", "POTENTIAL_FILE_NAME"):
            cur_kvs = [copy.deepcopy(kv) for kv in cur_dft.iter_keywords(file_kw)]
            if cur_kvs:
                new_dft.children = [
                    ch
                    for ch in new_dft.children
                    if not (isinstance(ch, KeyValueNode) and ch.canonical_key == file_kw)
                ]
                new_dft.children = cur_kvs + new_dft.children

    # 2. Preserve current &SUBSYS (&CELL 3x3 matrix, &COORD, &TOPOLOGY, &KIND basis/potentials) above &DFT
    cur_subsys = cur_fe.find_section("SUBSYS") if cur_fe is not None else None
    if new_fe is not None:
        if cur_subsys is not None:
            subsys_copy = copy.deepcopy(cur_subsys)
            replaced = False
            updated_children = []
            for ch in new_fe.children:
                if isinstance(ch, SectionNode) and ch.canonical_name == "SUBSYS":
                    if not replaced:
                        updated_children.append(subsys_copy)
                        replaced = True
                else:
                    updated_children.append(ch)
            if not replaced:
                updated_children.append(subsys_copy)
            new_fe.children = updated_children
        elif current_structure is not None and current_structure.natoms > 0:
            subsys = new_fe.find_section("SUBSYS")
            if subsys is not None:
                subsys.children = [
                    ch
                    for ch in subsys.children
                    if not (isinstance(ch, SectionNode) and ch.canonical_name == "KIND")
                ]
            apply_structure_to_document(merged, current_structure)

    # 3. Preserve active fixed-atom constraints (&MOTION/&CONSTRAINT/&FIXED_ATOMS)
    if current_structure is not None and current_structure.fixed_indices:
        comp = "XYZ"
        if current_doc is not None:
            cur_motion = current_doc.find_section("MOTION")
            cur_const = cur_motion.find_section("CONSTRAINT") if cur_motion is not None else None
            cur_fa = cur_const.find_section("FIXED_ATOMS") if cur_const is not None else None
            if cur_fa is not None:
                raw_comp = cur_fa.get_value("COMPONENTS_TO_FIX")
                if raw_comp and raw_comp.strip():
                    comp = raw_comp.strip().upper()
        apply_fixed_atoms_to_document(merged, sorted(current_structure.fixed_indices), components=comp)

    return sanitize_cp2k_template_conflicts(merged, structure=current_structure)


_DEFAULT_WATER_SUBSYS = """  &SUBSYS
    &CELL
      A     12.00000000      0.00000000      0.00000000
      B      0.00000000     12.00000000      0.00000000
      C      0.00000000      0.00000000     12.00000000
      PERIODIC XYZ
    &END CELL
    &COORD
      O      6.00000000      6.00000000      6.00000000
      H      6.75700000      6.58600000      6.00000000
      H      5.24300000      6.58600000      6.00000000
    &END COORD
    &KIND O
      BASIS_SET DZVP-MOLOPT-SR-GTH-q6
      POTENTIAL GTH-PBE-q6
    &END KIND
    &KIND H
      BASIS_SET DZVP-MOLOPT-SR-GTH-q1
      POTENTIAL GTH-PBE-q1
    &END KIND
  &END SUBSYS"""

_DEFAULT_DIMER_SUBSYS = """  &SUBSYS
    &CELL
      A     14.00000000      0.00000000      0.00000000
      B      0.00000000     14.00000000      0.00000000
      C      0.00000000      0.00000000     14.00000000
      PERIODIC NONE
    &END CELL
    &COORD
      O      5.00000000      7.00000000      7.00000000
      H      5.75700000      7.58600000      7.00000000
      H      4.24300000      7.58600000      7.00000000
      O      8.20000000      7.00000000      7.00000000
      H      8.95700000      7.58600000      7.00000000
      H      7.44300000      7.58600000      7.00000000
    &END COORD
    &KIND O
      BASIS_SET DZVP-MOLOPT-SR-GTH-q6
      POTENTIAL GTH-PBE-q6
    &END KIND
    &KIND H
      BASIS_SET DZVP-MOLOPT-SR-GTH-q1
      POTENTIAL GTH-PBE-q1
    &END KIND
  &END SUBSYS"""


def _dft_block(
    *,
    eps_scf: str = "1.0E-6",
    max_scf: int = 25,
    use_diag: bool = False,
    use_smear: bool = True,
    poisson_none: bool = False,
    print_analysis: bool = False,
    print_molden_only: bool = False,
    print_moments: bool = False,
    include_c9_option: bool = True,
    extrapolation_order: Optional[int] = None,
) -> str:
    poisson_part = ""
    if poisson_none:
        poisson_part = """    &POISSON
      PERIODIC NONE
      POISSON_SOLVER MT
    &END POISSON
"""
    if use_diag:
        smear_part = (
            """      &SMEAR ON
        METHOD FERMI_DIRAC
        ELECTRONIC_TEMPERATURE 300.0
      &END SMEAR
"""
            if use_smear
            else ""
        )
        scf_part = f"""    &SCF
      SCF_GUESS ATOMIC
      EPS_SCF {eps_scf}
      MAX_SCF {max_scf}
      MAX_DIIS 8
      ADDED_MOS 20
      CHOLESKY RESTORE
      &DIAGONALIZATION
        ALGORITHM STANDARD
      &END DIAGONALIZATION
{smear_part}      &MIXING
        METHOD BROYDEN_MIXING
        ALPHA 0.4
        BETA 1.5
        NBUFFER 8
      &END MIXING
    &END SCF"""
    else:
        # Multiwfn OT paradigm: compact inner MAX_SCF (25) + OUTER_SCF (20) preconditioner refresh,
        # ENERGY_GAP 0.01 Ha for preconditioner stability; omits MAX_DIIS & DIIS-unused LINESEARCH
        scf_part = f"""    &SCF
      SCF_GUESS ATOMIC
      EPS_SCF {eps_scf}
      MAX_SCF {max_scf}
      &OT
        MINIMIZER DIIS
        PRECONDITIONER FULL_SINGLE_INVERSE
        ENERGY_GAP 0.010
        ALGORITHM STRICT
      &END OT
      &OUTER_SCF
        EPS_SCF {eps_scf}
        MAX_SCF 20
        OPTIMIZER NONE
      &END OUTER_SCF
    &END SCF"""

    print_sections: List[str] = []
    if print_analysis:
        print_sections.append(
            """      &PDOS
        NLUMO -1
        COMPONENTS TRUE
      &END PDOS
      &MO_CUBES
        WRITE_CUBE FALSE
        NHOMO 2
        NLUMO 2
      &END MO_CUBES
      &MO_MOLDEN
        NDIGITS 6
        GTO_KIND SPHERICAL
      &END MO_MOLDEN"""
        )
    elif print_molden_only:
        print_sections.append(
            """      &MO_MOLDEN
        NDIGITS 6
        GTO_KIND SPHERICAL
      &END MO_MOLDEN"""
        )
    if print_moments:
        mom_per = "FALSE" if poisson_none else "TRUE"
        print_sections.append(
            f"""      &MOMENTS
        PERIODIC {mom_per}
      &END MOMENTS"""
        )
    print_part = (
        "    &PRINT\n" + "\n".join(print_sections) + "\n    &END PRINT\n"
        if print_sections
        else ""
    )

    c9_line = "\n          CALCULATE_C9_TERM FALSE" if include_c9_option else ""
    extrap_order_line = (
        f"\n      EXTRAPOLATION_ORDER {extrapolation_order}"
        if extrapolation_order is not None
        else ""
    )

    return f"""  &DFT
    BASIS_SET_FILE_NAME BASIS_MOLOPT
    POTENTIAL_FILE_NAME GTH_POTENTIALS
    CHARGE 0
    MULTIPLICITY 1
    UKS FALSE
    &MGRID
      CUTOFF 400
      REL_CUTOFF 55
      NGRIDS 4
    &END MGRID
    &QS
      METHOD GPW
      EPS_DEFAULT 1.0E-10
      EXTRAPOLATION ASPC{extrap_order_line}
    &END QS
{poisson_part}{scf_part}
    &XC
      &XC_FUNCTIONAL PBE
      &END XC_FUNCTIONAL
      &VDW_POTENTIAL
        POTENTIAL_TYPE PAIR_POTENTIAL
        &PAIR_POTENTIAL
          TYPE DFTD3(BJ)
          PARAMETER_FILE_NAME dftd3.dat
          REFERENCE_FUNCTIONAL PBE
          R_CUTOFF 16.00{c9_line}
        &END PAIR_POTENTIAL
      &END VDW_POTENTIAL
    &END XC
{print_part}  &END DFT"""


def _detect_bsse_fragments(structure: Optional[StructureData]) -> Tuple[str, str]:
    """Partition a multi-molecule structure into two fragment 1-based LIST strings for &BSSE."""
    if structure is None or structure.natoms < 2:
        return ("1..3", "4..6")
    n = structure.natoms
    bonds = (
        compute_periodic_bonds(structure)
        if (structure.has_cell and any(structure.pbc))
        else compute_bonds(structure)
    )
    comp0 = find_molecule_component(n, 0, bonds)
    if 0 < len(comp0) < n:
        comp0_set = set(comp0)
        rest = [i for i in range(n) if i not in comp0_set]
        return (format_fixed_atoms_list(comp0), format_fixed_atoms_list(rest))
    half = max(1, n // 2)
    return (
        format_fixed_atoms_list(range(0, half)),
        format_fixed_atoms_list(range(half, n)),
    )


def build_factory_mode_text(
    template_id: str,
    *,
    current_structure: Optional[StructureData] = None,
    project_name: Optional[str] = None,
    preserve_structure: bool = True,
) -> str:
    """Build the built-in factory CP2K text for calculation mode `template_id`."""
    if template_id not in _TEMPLATE_BY_ID:
        raise ValueError(f"Unknown CP2K template id: {template_id}")

    has_live_struct = preserve_structure and current_structure is not None and current_structure.natoms > 0
    non_periodic = bool(
        has_live_struct
        and current_structure is not None
        and current_structure.has_cell
        and not any(current_structure.pbc)
    )
    proj = (project_name or "").strip() or f"cp2k_{template_id}"

    if template_id == "energy":
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE ENERGY
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_none=non_periodic)}
&END FORCE_EVAL
"""
    if template_id == "geo_opt":
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE GEO_OPT
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_none=non_periodic, extrapolation_order=3)}
&END FORCE_EVAL

&MOTION
  &GEO_OPT
    TYPE MINIMIZATION
    OPTIMIZER BFGS
    MAX_ITER 200
    MAX_DR 3.0E-3
    RMS_DR 1.5E-3
    MAX_FORCE 4.5E-4
    RMS_FORCE 3.0E-4
  &END GEO_OPT
  &PRINT
    &TRAJECTORY
      FORMAT XYZ
    &END TRAJECTORY
  &END PRINT
&END MOTION
"""
    if template_id == "cell_opt":
        # Note: STRESS_TENSOR ANALYTICAL conflicts with DFT-D3 CALCULATE_C9_TERM TRUE -> omit C9 option
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE CELL_OPT
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
  STRESS_TENSOR ANALYTICAL
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_none=False, include_c9_option=False, extrapolation_order=3)}
  &PRINT
    &STRESS_TENSOR ON
    &END STRESS_TENSOR
  &END PRINT
&END FORCE_EVAL

&MOTION
  &CELL_OPT
    TYPE DIRECT_CELL_OPT
    OPTIMIZER BFGS
    MAX_ITER 200
    EXTERNAL_PRESSURE 0.0
    PRESSURE_TOLERANCE 100.0
    KEEP_ANGLES FALSE
    KEEP_SYMMETRY FALSE
    MAX_DR 3.0E-3
    RMS_DR 1.5E-3
    MAX_FORCE 4.5E-4
    RMS_FORCE 3.0E-4
  &END CELL_OPT
  &PRINT
    &TRAJECTORY
      FORMAT XYZ
    &END TRAJECTORY
  &END PRINT
&END MOTION
"""
    if template_id == "tddft":
        # Multiwfn TDDFPT workflow: Diagonalization + ADDED_MOS without &SMEAR (CP2K TDDFPT incompatible with SMEAR)
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE ENERGY
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=128, use_diag=True, use_smear=False, poisson_none=non_periodic, print_molden_only=True)}
  &PROPERTIES
    &TDDFPT
      KERNEL FULL
      NSTATES 10
      MAX_ITER 50
      CONVERGENCE 1.0E-5
      RKS_TRIPLETS FALSE
    &END TDDFPT
  &END PROPERTIES
&END FORCE_EVAL
"""
    if template_id == "ci_neb":
        # CP2K manual: ROTATE_FRAMES & ALIGN_FRAMES must be FALSE for periodic systems
        frame_flag = "TRUE" if non_periodic else "FALSE"
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE BAND
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_none=non_periodic, extrapolation_order=3)}
&END FORCE_EVAL

&MOTION
  &BAND
    BAND_TYPE CI-NEB
    NUMBER_OF_REPLICA 7
    NPROC_REP 1
    K_SPRING 0.05
    ROTATE_FRAMES {frame_flag}
    ALIGN_FRAMES {frame_flag}
    &CI_NEB
      NSTEPS_IT 5
    &END CI_NEB
    &OPTIMIZE_BAND
      OPT_TYPE DIIS
      OPTIMIZE_END_POINTS FALSE
    &END OPTIMIZE_BAND
    &CONVERGENCE_CONTROL
      MAX_DR 3.0E-3
      MAX_FORCE 1.0E-3
    &END CONVERGENCE_CONTROL
    &REPLICA
      COORD_FILE_NAME init.xyz
    &END REPLICA
    &REPLICA
      COORD_FILE_NAME final.xyz
    &END REPLICA
  &END BAND
&END MOTION
"""
    if template_id == "bsse":
        frag1, frag2 = _detect_bsse_fragments(current_structure if has_live_struct else None)
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE BSSE
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
  &BSSE
    &FRAGMENT
      LIST {frag1}
    &END FRAGMENT
    &FRAGMENT
      LIST {frag2}
    &END FRAGMENT
  &END BSSE
{_DEFAULT_DIMER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_none=(non_periodic or not has_live_struct))}
&END FORCE_EVAL
"""
    if template_id == "md_nvt":
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE MD
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_none=non_periodic, extrapolation_order=3)}
&END FORCE_EVAL

&MOTION
  &MD
    ENSEMBLE NVT
    STEPS 2000
    TIMESTEP 0.5
    TEMPERATURE 298.15
    &THERMOSTAT
      TYPE CSVR
      &CSVR
        TIMECON 50.0
      &END CSVR
    &END THERMOSTAT
  &END MD
  &PRINT
    &TRAJECTORY
      FORMAT XYZ
    &END TRAJECTORY
  &END PRINT
&END MOTION
"""
    if template_id == "freq_vib":
        fully_per = "FALSE" if non_periodic else "TRUE"
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE VIBRATIONAL_ANALYSIS
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-7", max_scf=30, poisson_none=non_periodic, print_moments=True)}
&END FORCE_EVAL

&VIBRATIONAL_ANALYSIS
  DX 0.01
  NPROC_REP 1
  FULLY_PERIODIC {fully_per}
  INTENSITIES TRUE
  THERMOCHEMISTRY TRUE
  TC_TEMPERATURE 298.15
  TC_PRESSURE 101325.0
  &PRINT
    &MOLDEN_VIB
      FILENAME vib_modes
    &END MOLDEN_VIB
  &END PRINT
&END VIBRATIONAL_ANALYSIS
"""
    # pdos_multiwfn
    return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE ENERGY
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=128, use_diag=True, use_smear=True, poisson_none=non_periodic, print_analysis=True)}
&END FORCE_EVAL
"""


def get_effective_mode_text(
    template_id: str,
    *,
    current_structure: Optional[StructureData] = None,
    project_name: Optional[str] = None,
    preserve_structure: bool = True,
    use_factory: bool = False,
) -> str:
    """Return the active mode template text (user-saved override if present, else factory default)."""
    if not use_factory:
        saved = load_user_template_overrides()["mode_templates"].get(template_id)
        if saved:
            return saved
    return build_factory_mode_text(
        template_id,
        current_structure=current_structure,
        project_name=project_name,
        preserve_structure=preserve_structure,
    )


def build_template_document_text(
    template_id: str,
    *,
    precision_id: Optional[str] = None,
    current_structure: Optional[StructureData] = None,
    current_doc: Optional[Document] = None,
    project_name: Optional[str] = None,
    preserve_structure: bool = True,
    use_factory: bool = False,
) -> str:
    """Generate a valid CP2K input text combining Calculation Mode `template_id` and `precision_id`.

    When `preserve_structure=True`, preserves the active project's `&CELL`, `&COORD`, `&TOPOLOGY`,
    `&KIND` basis/potential settings, `BASIS_SET_FILE_NAME`, `POTENTIAL_FILE_NAME`, and `&FIXED_ATOMS`.
    """
    if template_id not in _TEMPLATE_BY_ID:
        raise ValueError(f"Unknown CP2K template id: {template_id}")

    base_text = get_effective_mode_text(
        template_id,
        current_structure=current_structure,
        project_name=project_name,
        preserve_structure=preserve_structure,
        use_factory=use_factory,
    )

    plugin = CP2KPlugin(no_default_discovery=True)
    doc = plugin.parse(text=base_text)

    # Apply Precision Preset overlay when specified (or when user saved precision overrides)
    if precision_id is not None:
        apply_precision_to_document(doc, precision_id, use_factory=use_factory)

    # Keep current project name if provided and mode came from a saved override
    if project_name and project_name.strip():
        set_param(doc, "GLOBAL.PROJECT", project_name.strip(), create_missing=False, source="studio")

    if preserve_structure:
        has_live_doc = current_doc is not None and current_doc.find_section("FORCE_EVAL") is not None
        has_live_struct = current_structure is not None and current_structure.natoms > 0
        if has_live_doc:
            doc = merge_predefined_document_preserving_system(doc, current_doc, current_structure)
        elif has_live_struct and current_structure is not None:
            fe = doc.find_section("FORCE_EVAL")
            subsys = fe.find_section("SUBSYS") if fe is not None else None
            if subsys is not None:
                subsys.children = [
                    ch
                    for ch in subsys.children
                    if not (isinstance(ch, SectionNode) and ch.canonical_name == "KIND")
                ]
            apply_structure_to_document(doc, current_structure)
            if current_structure.fixed_indices:
                apply_fixed_atoms_to_document(doc, sorted(current_structure.fixed_indices))
            sanitize_cp2k_template_conflicts(doc, structure=current_structure)
    else:
        sanitize_cp2k_template_conflicts(doc, structure=None)

    return format_document(doc)
