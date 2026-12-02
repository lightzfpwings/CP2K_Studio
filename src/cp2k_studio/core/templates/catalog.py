"""Predefined CP2K calculation mode & precision preset metadata catalog."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from cp2k_studio.core.i18n import get_language_manager

TEMPLATE_STORE_SCHEMA_VERSION = 1
DEFAULT_PRECISION_ID = "standard"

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
