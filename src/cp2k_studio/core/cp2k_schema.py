"""CP2K 2026 official manual parameter registry, enums, defaults, and basis/potential presets.

Provides a pure-Python schema catalog aligned with `manual.cp2k.org` so both:
1. Curated Calculation Setup tabs (Tabs 1–4) expose selectable enum dropdowns, numeric-only
   inputs, and official CP2K manual default tooltips.
2. The Advanced AST Inspector (Tab 5) renders type-appropriate widgets (non-editable dropdowns
   for enums/booleans, spinboxes for integers/floats, numeric preset combos for tolerances) and
   live CP2K default-value hints.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, List, Literal, Optional, Tuple

from cp2k_studio.core.i18n import get_language_manager
from cp2k_studio.core.structure_bridge import _DEFAULT_GTH_Q

ParamKind = Literal["enum", "bool", "int", "float", "sci", "string"]


@dataclass(frozen=True)
class ParamSpec:
    """Metadata for a single CP2K input keyword aligned with the official CP2K manual."""

    section_path: str  # Canonical normalized section path, e.g. "FORCE_EVAL.DFT.SCF.OT"
    keyword: str  # Uppercase CP2K keyword name, e.g. "PRECONDITIONER"
    kind: ParamKind
    default: str  # Official CP2K manual default value (human-readable, with unit if applicable)
    options: Tuple[str, ...] = ()
    unit: str = ""
    min_val: Optional[float] = None
    max_val: Optional[float] = None
    step: float = 1.0
    decimals: int = 2
    desc_en: str = ""
    desc_zh: str = ""

    @property
    def full_path(self) -> str:
        return f"{self.section_path}.{self.keyword}"

    def description(self, *, is_cjk: Optional[bool] = None) -> str:
        cjk = get_language_manager().is_cjk if is_cjk is None else is_cjk
        return self.desc_zh if (cjk and self.desc_zh) else self.desc_en

    def default_value_token(self) -> str:
        """Return the bare value token (without trailing unit note) suitable for pre-filling controls."""
        raw = self.default.strip()
        if not raw or raw.lower().startswith("none"):
            return ""
        return raw.split()[0]

    def format_tooltip(self, *, is_cjk: Optional[bool] = None) -> str:
        cjk = get_language_manager().is_cjk if is_cjk is None else is_cjk
        desc = self.description(is_cjk=cjk)
        if cjk:
            lines = [f"CP2K 参数: {self.full_path}", f"CP2K 默认值: {self.default}"]
        else:
            lines = [f"CP2K Keyword: {self.full_path}", f"CP2K Default: {self.default}"]
        if desc:
            lines.append(desc)
        return "\n".join(lines)


# Standard CP2K library filenames (selectable in Basis & Potential tab & Advanced Inspector)
BASIS_SET_FILE_OPTIONS: Tuple[str, ...] = (
    "BASIS_MOLOPT",
    "BASIS_MOLOPT_UCL",
    "BASIS_MOLOPT_UZH",
    "GTH_BASIS_SETS",
    "ALL_BASIS_SETS",
    "EMSL_BASIS_SETS",
    "BASIS_SET",
)

POTENTIAL_FILE_OPTIONS: Tuple[str, ...] = (
    "GTH_POTENTIALS",
    "POTENTIAL_UZH",
    "ALL_POTENTIALS",
    "POTENTIAL",
)

# Canonical curated lists aligned with manual.cp2k.org (CP2K 2026.x)
CP2K_PARAM_SPECS: Tuple[ParamSpec, ...] = (
    # ---------------- GLOBAL ----------------
    ParamSpec(
        "GLOBAL",
        "PROJECT",
        "string",
        "PROJECT",
        desc_en="Project name used as the filename prefix for CP2K output and restart files.",
        desc_zh="项目名称，用作 CP2K 输出与重启文件的前缀。",
    ),
    ParamSpec(
        "GLOBAL",
        "RUN_TYPE",
        "enum",
        "ENERGY_FORCE",
        options=(
            "ENERGY",
            "ENERGY_FORCE",
            "GEO_OPT",
            "CELL_OPT",
            "MD",
            "VIBRATIONAL_ANALYSIS",
            "BAND",
            "MONTECARLO",
            "RT_PROPAGATION",
            "EHRENFEST_DYN",
            "LINEAR_RESPONSE",
            "SPECTRA",
            "WFN_OPT",
            "DEBUG",
        ),
        desc_en="Type of calculation to perform (single-point, optimization, MD, spectra, etc.).",
        desc_zh="指定计算任务类型（单点能、受力、几何/晶胞优化、分子动力学、振动分析等）。",
    ),
    ParamSpec(
        "GLOBAL",
        "PRINT_LEVEL",
        "enum",
        "MEDIUM",
        options=("SILENT", "LOW", "MEDIUM", "HIGH", "DEBUG"),
        desc_en="Global verbosity level controlling how much detail is written to the output.",
        desc_zh="全局输出详略级别，控制日志输出信息量。",
    ),
    ParamSpec(
        "GLOBAL",
        "PREFERRED_DIAG_LIBRARY",
        "enum",
        "ELPA",
        options=("ELPA", "SL", "SCALAPACK", "CUSOLVER", "DLAF"),
        desc_en="Preferred parallel eigensolver library for matrix diagonalization.",
        desc_zh="矩阵对角化优先使用的并行本征值求解库。",
    ),
    ParamSpec(
        "GLOBAL",
        "PREFERRED_FFT_LIBRARY",
        "enum",
        "FFTW3",
        options=("FFTW3", "FFTSG", "FFTMKL"),
        desc_en="Preferred Fast Fourier Transform library for plane-wave grids.",
        desc_zh="平面波网格优先使用的快速傅里叶变换库。",
    ),
    ParamSpec(
        "GLOBAL",
        "EXTENDED_FFT_LENGTHS",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Use extended FFT lengths to improve FFTW3 performance on arbitrary cell sizes.",
        desc_zh="允许使用扩展 FFT 网格长度，以提升 FFTW3 对任意晶胞尺寸的效率。",
    ),
    ParamSpec(
        "GLOBAL",
        "WALLTIME",
        "string",
        "None",
        desc_en="Maximum wall-clock runtime (seconds or HH:MM:SS) before clean shutdown.",
        desc_zh="作业最长运行挂钟时间（秒或 HH:MM:SS），超时前优雅退出并保存重启文件。",
    ),
    # ---------------- FORCE_EVAL ----------------
    ParamSpec(
        "FORCE_EVAL",
        "METHOD",
        "enum",
        "QUICKSTEP",
        options=("QUICKSTEP", "FIST", "QMMM", "EIP", "MIXED", "EMBED", "NNP"),
        desc_en="Force evaluation method (QUICKSTEP/QS for DFT, FIST for classical force fields).",
        desc_zh="能量与受力计算引擎（QUICKSTEP 用于 DFT，FIST 用于经典力场，QMMM 用于混合计算）。",
    ),
    ParamSpec(
        "FORCE_EVAL",
        "STRESS_TENSOR",
        "enum",
        "NONE",
        options=("NONE", "ANALYTICAL", "NUMERICAL", "DIAGONAL_ANALYTICAL", "DIAGONAL_NUMERICAL"),
        desc_en="Method for computing the stress tensor (required for CELL_OPT and NPT MD).",
        desc_zh="应力张量计算方式（晶胞优化 CELL_OPT 与 NPT 动力学必须开启，推荐 ANALYTICAL）。",
    ),
    # ---------------- FORCE_EVAL.DFT ----------------
    ParamSpec(
        "FORCE_EVAL.DFT",
        "CHARGE",
        "int",
        "0",
        min_val=-30,
        max_val=30,
        step=1,
        desc_en="Total net electric charge of the system in elementary charge units.",
        desc_zh="体系总净电荷（单位：元电荷 e）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT",
        "MULTIPLICITY",
        "int",
        "1 (0=auto)",
        min_val=1,
        max_val=21,
        step=1,
        desc_en="Spin multiplicity 2S+1 (1 = singlet, 2 = doublet, 3 = triplet; 0 = automatic).",
        desc_zh="自旋多重度 2S+1（1 为单重态，2 为二重态，3 为三重态；CP2K 缺省 0 表示自动判定）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT",
        "UKS",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Enable Unrestricted Kohn-Sham (spin-polarized / LSD) calculation.",
        desc_zh="启用非限制性 Kohn-Sham 自旋极化计算（与 LSD 等价）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT",
        "ROKS",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Enable Restricted Open-Shell Kohn-Sham calculation.",
        desc_zh="启用限制性开壳层 Kohn-Sham（ROKS）计算。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT",
        "BASIS_SET_FILE_NAME",
        "enum",
        "BASIS_SET",
        options=BASIS_SET_FILE_OPTIONS,
        desc_en="Basis set library filename (BASIS_MOLOPT recommended for GPW calculations).",
        desc_zh="基组库文件名（CP2K 手册默认 BASIS_SET，GPW 常用 BASIS_MOLOPT）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT",
        "POTENTIAL_FILE_NAME",
        "enum",
        "POTENTIAL",
        options=POTENTIAL_FILE_OPTIONS,
        desc_en="Pseudopotential library filename (GTH_POTENTIALS recommended for GPW).",
        desc_zh="赝势库文件名（CP2K 手册默认 POTENTIAL，GPW 常用 GTH_POTENTIALS）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT",
        "WFN_RESTART_FILE_NAME",
        "string",
        "None",
        desc_en="Optional path to a .wfn restart file used when SCF_GUESS is RESTART.",
        desc_zh="当 SCF_GUESS 为 RESTART 时读取的波函数重启文件路径。",
    ),
    # ---------------- FORCE_EVAL.DFT.QS ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.QS",
        "METHOD",
        "enum",
        "GPW",
        options=("GPW", "GAPW", "GAPW_XC", "LRIGPW", "RIGPW", "OFGPW", "DFTB", "XTB", "PM6", "PM6-FM"),
        desc_en="Electronic structure method inside Quickstep (GPW = Gaussian and Plane Waves).",
        desc_zh="Quickstep 电子结构方法（默认 GPW 混合高斯-平面波，全电子用 GAPW，半经验用 XTB/DFTB）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.QS",
        "EPS_DEFAULT",
        "sci",
        "1.0E-10",
        options=("1.0E-8", "1.0E-10", "1.0E-12", "1.0E-14"),
        desc_en="Master accuracy threshold setting default tolerances for integral and density screening.",
        desc_zh="Quickstep 全局默认精度阈值，自动联动设定多项积分与密度筛选容差。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.QS",
        "EPS_PGF_ORB",
        "sci",
        "sqrt(EPS_DEFAULT)",
        options=("1.0E-5", "1.0E-6", "1.0E-7", "1.0E-8"),
        desc_en="Threshold for screening primitive Gaussian orbital products.",
        desc_zh="原高斯轨道乘积筛选阈值（默认由 EPS_DEFAULT 开平方推导）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.QS",
        "EXTRAPOLATION",
        "enum",
        "ASPC",
        options=("ASPC", "PS", "USE_PREV_P", "USE_PREV_WF", "USE_GUESS", "LINEAR_P", "LINEAR_PS"),
        desc_en="Wavefunction/density extrapolation strategy across optimization or MD steps.",
        desc_zh="优化或分子动力学步间波函数/密度矩阵外推策略（默认 ASPC 稳定预测校正）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.QS",
        "EXTRAPOLATION_ORDER",
        "int",
        "3",
        min_val=0,
        max_val=10,
        step=1,
        desc_en="Order of the ASPC/PS wavefunction extrapolation polynomial.",
        desc_zh="ASPC/PS 波函数外推阶数。",
    ),
    # ---------------- FORCE_EVAL.DFT.MGRID ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.MGRID",
        "CUTOFF",
        "int",
        "280 Ry",
        unit="Ry",
        min_val=50,
        max_val=2500,
        step=50,
        desc_en="Finest real-space multigrid plane-wave cutoff in Ry (400–600 Ry typical for GPW).",
        desc_zh="最细实空间网格的平面波截断能（单位 Ry；手册默认 280 Ry，生产计算常用 400–600 Ry）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.MGRID",
        "REL_CUTOFF",
        "int",
        "40 Ry",
        unit="Ry",
        min_val=10,
        max_val=400,
        step=10,
        desc_en="Relative cutoff governing Gaussian-to-grid level distribution (50–60 Ry typical).",
        desc_zh="相对截断能，控制高斯函数向各级多重网格的分配（手册默认 40 Ry，常用 50–60 Ry）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.MGRID",
        "NGRIDS",
        "int",
        "4",
        min_val=1,
        max_val=10,
        step=1,
        desc_en="Number of multigrid levels used for real-space collocation.",
        desc_zh="实空间多重网格层数（默认 4 层，体系含硬基组时可增至 5）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.MGRID",
        "PROGRESSION_FACTOR",
        "float",
        "3.0",
        min_val=1.5,
        max_val=10.0,
        step=0.5,
        decimals=1,
        desc_en="Ratio between cutoffs of consecutive multigrid levels.",
        desc_zh="相邻两级多重网格截断能之比。",
    ),
    # ---------------- FORCE_EVAL.DFT.POISSON ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.POISSON",
        "POISSON_SOLVER",
        "enum",
        "PERIODIC",
        options=("PERIODIC", "ANALYTIC", "MT", "MULTIPOLE", "WAVELET", "IMPLICIT", "XZ"),
        desc_en="Electrostatic Poisson solver (PERIODIC for 3D crystals; MT/WAVELET/ANALYTIC for 0D/2D).",
        desc_zh="静电泊松方程求解器（三维周期体系用 PERIODIC，孤立分子或二维层状可用 MT/WAVELET/ANALYTIC）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.POISSON",
        "PERIODIC",
        "enum",
        "XYZ",
        options=("XYZ", "XY", "XZ", "YZ", "X", "Y", "Z", "NONE"),
        desc_en="Electrostatic periodicity directions (should match &CELL PERIODIC).",
        desc_zh="静电相互作用周期性方向（通常应与 &CELL 的 PERIODIC 保持一致）。",
    ),
    # ---------------- FORCE_EVAL.DFT.XC ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.XC.XC_FUNCTIONAL",
        "@PARAM",
        "enum",
        "NO_SHORTCUT",
        options=(
            "PBE",
            "revPBE",
            "PBEsol",
            "BLYP",
            "BP",
            "LDA",
            "PADE",
            "PBE0",
            "B3LYP",
            "HSE06",
            "OLYP",
            "TPSS",
            "SCAN",
            "HCTH120",
        ),
        desc_en="Exchange-correlation functional shortcut (PBE, revPBE, BLYP, PBE0, B3LYP, SCAN, etc.).",
        desc_zh="交换关联泛函预设（如 PBE、revPBE、BLYP、PBE0、B3LYP、HSE06、SCAN 等）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.XC.VDW_POTENTIAL",
        "POTENTIAL_TYPE",
        "enum",
        "NONE",
        options=("NONE", "PAIR_POTENTIAL", "NON_LOCAL"),
        desc_en="Van der Waals dispersion correction family.",
        desc_zh="范德华色散校正类型（PAIR_POTENTIAL 用于 DFT-D 系列，NON_LOCAL 用于 rVV10 等）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL",
        "TYPE",
        "enum",
        "DFTD3",
        options=("DFTD2", "DFTD3", "DFTD3(BJ)", "DFTD4"),
        desc_en="Empirical dispersion pair-potential scheme (Grimme D2 / D3 / D3(BJ) / D4).",
        desc_zh="经验色散校正方案（推荐 DFTD3(BJ) 或 DFTD3 / DFTD4）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL",
        "REFERENCE_FUNCTIONAL",
        "enum",
        "PBE",
        options=(
            "PBE",
            "revPBE",
            "PBEsol",
            "BLYP",
            "BP",
            "PBE0",
            "B3LYP",
            "HSE06",
            "OLYP",
            "TPSS",
            "SCAN",
            "HCTH120",
        ),
        desc_en="Reference exchange-correlation functional for DFT-D3/D4 damping parameters.",
        desc_zh="用于匹配 DFT-D3/D4 阻尼参数的参考交换关联泛函（通常与 &XC_FUNCTIONAL 一致）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL",
        "R_CUTOFF",
        "float",
        "10.058 Å",
        unit="Å",
        min_val=4.0,
        max_val=40.0,
        step=1.0,
        decimals=2,
        desc_en="Cutoff radius for evaluating pairwise dispersion interactions.",
        desc_zh="色散对势截断半径（单位 Å，手册默认 10.058 Å，常用 12–16 Å）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL",
        "CALCULATE_C9_TERM",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Include three-body Axilrod-Teller-Muto C9 dispersion term in DFT-D3.",
        desc_zh="是否在 DFT-D3 中计入三体 C9 色散项。",
    ),
    # ---------------- FORCE_EVAL.DFT.SCF ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.SCF",
        "EPS_SCF",
        "sci",
        "1.0E-5",
        options=("1.0E-5", "1.0E-6", "1.0E-7", "1.0E-8"),
        desc_en="Target SCF convergence threshold (1.0E-6 typical for GEO_OPT/MD, 1.0E-7 for tight forces).",
        desc_zh="SCF 自洽场收敛阈值（手册默认 1.0E-5，结构优化与受力常用 1.0E-6 或 1.0E-7）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF",
        "MAX_SCF",
        "int",
        "50",
        min_val=1,
        max_val=2000,
        step=10,
        desc_en="Maximum number of inner SCF iterations per outer loop.",
        desc_zh="内层 SCF 最大循环迭代次数。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF",
        "MAX_SCF_HISTORY",
        "int",
        "0 (use MAX_SCF)",
        min_val=0,
        max_val=2000,
        step=5,
        desc_en="Maximum inner SCF iterations when using wavefunction extrapolation history (0 = use MAX_SCF).",
        desc_zh="启用历史波函数外推步时的内层 SCF 最大循环次数（0 表示沿用 MAX_SCF）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF",
        "MAX_DIIS",
        "int",
        "4",
        min_val=1,
        max_val=30,
        step=1,
        desc_en="Maximum number of DIIS error vectors stored during SCF acceleration.",
        desc_zh="SCF 加速时保留的 DIIS 历史子空间最大向量数（默认 4，大体系可设 6–8）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF",
        "SCF_GUESS",
        "enum",
        "ATOMIC",
        options=("ATOMIC", "RESTART", "CORE", "MOPAC", "RANDOM", "SPARSE", "HISTORY_RESTART", "NONE"),
        desc_en="Initial wavefunction/density guess for starting the SCF cycle.",
        desc_zh="SCF 初始波函数/电子密度猜测策略（常用 ATOMIC 或 RESTART）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF",
        "ADDED_MOS",
        "int",
        "0",
        min_val=0,
        max_val=2000,
        step=10,
        desc_en="Additional unoccupied molecular orbitals for diagonalization / smearing.",
        desc_zh="对角化求解额外计算的未占据轨道数（金属/展宽体系必填）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF",
        "CHOLESKY",
        "enum",
        "RESTORE",
        options=("RESTORE", "INVERSE", "INVERSE_DBCSR", "REDUCE", "OFF"),
        desc_en="Cholesky decomposition strategy for the overlap matrix in diagonalization.",
        desc_zh="对角化时重叠矩阵的 Cholesky 分解策略。",
    ),
    # ---------------- FORCE_EVAL.DFT.SCF.OT ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.OT",
        "MINIMIZER",
        "enum",
        "CG",
        options=("CG", "DIIS", "SD", "BROYDEN", "IRAC"),
        desc_en="Orbital Transformation minimizer (DIIS is fast; CG is most robust).",
        desc_zh="OT 轨道变换极小化算法（手册默认 CG 最稳健；常规绝缘体常用 DIIS 更快）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.OT",
        "PRECONDITIONER",
        "enum",
        "FULL_KINETIC",
        options=(
            "FULL_SINGLE_INVERSE",
            "FULL_ALL",
            "FULL_SINGLE",
            "FULL_KINETIC",
            "FULL_S_INVERSE",
            "NONE",
        ),
        desc_en="Preconditioner for OT gradient (FULL_SINGLE_INVERSE / FULL_ALL recommended).",
        desc_zh="OT 梯度预处理子（手册默认 FULL_KINETIC；实用推荐 FULL_SINGLE_INVERSE 或 FULL_ALL）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.OT",
        "LINESEARCH",
        "enum",
        "2PNT",
        options=("2PNT", "3PNT", "GOLD", "ADAPT", "NONE"),
        desc_en="Line-search algorithm used by CG/SD minimizers in OT.",
        desc_zh="OT 中 CG/SD 算法使用的线搜索方式（2PNT 高效，3PNT/GOLD 更稳健）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.OT",
        "ALGORITHM",
        "enum",
        "STRICT",
        options=("STRICT", "IRAC"),
        desc_en="Orthogonality constraint algorithm for OT.",
        desc_zh="OT 轨道正交性约束算法。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.OT",
        "ENERGY_GAP",
        "float",
        "0.2 Ha",
        unit="Ha",
        min_val=0.001,
        max_val=2.0,
        step=0.01,
        decimals=3,
        desc_en="Estimated HOMO-LUMO gap estimate for FULL_ALL / FULL_SINGLE_INVERSE preconditioners.",
        desc_zh="供 FULL_ALL / FULL_SINGLE_INVERSE 预处理子使用的带隙估计值（单位 Hartree，小带隙可调小至 0.001–0.05）。",
    ),
    # ---------------- FORCE_EVAL.DFT.SCF.OUTER_SCF ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.OUTER_SCF",
        "MAX_SCF",
        "int",
        "50",
        min_val=0,
        max_val=500,
        step=5,
        desc_en="Maximum number of outer SCF preconditioner-rebuild loops (0 disables OUTER_SCF in GUI).",
        desc_zh="外层 SCF 最大循环次数（设为 0 表示关闭 &OUTER_SCF；OT 下常设 10–20）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.OUTER_SCF",
        "EPS_SCF",
        "sci",
        "1.0E-5",
        options=("1.0E-5", "1.0E-6", "1.0E-7", "1.0E-8"),
        desc_en="Convergence target of outer SCF loop (typically matches inner EPS_SCF).",
        desc_zh="外层 SCF 收敛阈值（通常与内层 EPS_SCF 保持一致）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.OUTER_SCF",
        "OPTIMIZER",
        "enum",
        "NONE",
        options=("NONE", "DIIS", "SD", "BISECT"),
        desc_en="Outer SCF optimizer (NONE for standard OT preconditioner refresh).",
        desc_zh="外层 SCF 优化器（常规 OT 预处理子刷新选 NONE）。",
    ),
    # ---------------- FORCE_EVAL.DFT.SCF.DIAGONALIZATION ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.DIAGONALIZATION",
        "ALGORITHM",
        "enum",
        "STANDARD",
        options=("STANDARD", "OT", "LANCZOS", "DAVIDSON", "FILTER_MATRIX"),
        desc_en="Eigenvalue diagonalization algorithm.",
        desc_zh="矩阵对角化求解算法（默认 STANDARD）。",
    ),
    # ---------------- FORCE_EVAL.DFT.SCF.SMEAR ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.SMEAR",
        "METHOD",
        "enum",
        "ENERGY_WINDOW",
        options=("FERMI_DIRAC", "ENERGY_WINDOW", "LIST"),
        desc_en="Orbital occupation smearing scheme (FERMI_DIRAC recommended for metals).",
        desc_zh="轨道占据数展宽方法（手册默认 ENERGY_WINDOW，金属体系推荐 FERMI_DIRAC）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.SMEAR",
        "ELECTRONIC_TEMPERATURE",
        "float",
        "300.0 K",
        unit="K",
        min_val=10.0,
        max_val=5000.0,
        step=50.0,
        decimals=1,
        desc_en="Electronic temperature for Fermi-Dirac smearing in Kelvin.",
        desc_zh="Fermi-Dirac 展宽电子温度（单位 K，默认 300 K）。",
    ),
    # ---------------- FORCE_EVAL.DFT.SCF.MIXING ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.MIXING",
        "METHOD",
        "enum",
        "DIRECT_P_MIXING",
        options=(
            "DIRECT_P_MIXING",
            "BROYDEN_MIXING",
            "MODIFIED_BROYDEN_MIXING",
            "PULAY_MIXING",
            "NEW_PULAY_MIXING",
            "KERKER_MIXING",
            "MULTISECANT_MIXING",
            "NONE",
        ),
        desc_en="Charge/density mixing algorithm for diagonalization SCF (BROYDEN_MIXING widely used).",
        desc_zh="对角化 SCF 密度混合算法（手册默认 DIRECT_P_MIXING，金属/大体系常用 BROYDEN_MIXING）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.MIXING",
        "ALPHA",
        "float",
        "0.4",
        min_val=0.01,
        max_val=1.0,
        step=0.05,
        decimals=2,
        desc_en="Fraction of new density mixed into the previous iteration (lower = more stable).",
        desc_zh="新旧电子密度混合比例系数 α（默认 0.4；收敛振荡时可降至 0.1–0.2）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.MIXING",
        "BETA",
        "float",
        "0.5 bohr⁻¹",
        unit="bohr⁻¹",
        min_val=0.0,
        max_val=5.0,
        step=0.1,
        decimals=2,
        desc_en="Kerker damping wavevector for suppressing long-wavelength charge sloshing.",
        desc_zh="Kerker 阻尼参数 β（抑制长波电荷振荡，默认 0.5 bohr⁻¹）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.SCF.MIXING",
        "NBUFFER",
        "int",
        "4",
        min_val=1,
        max_val=30,
        step=1,
        desc_en="Number of previous SCF iterations retained in Broyden/Pulay history buffer.",
        desc_zh="Broyden/Pulay 历史缓存步数（默认 4，常用 4–8）。",
    ),
    # ---------------- FORCE_EVAL.DFT.KPOINTS ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.KPOINTS",
        "SCHEME",
        "enum",
        "NONE (Gamma-only)",
        options=("NONE", "MONKHORST-PACK", "GAMMA", "MACDONALD", "GENERAL"),
        desc_en="Brillouin-zone k-point sampling scheme (omit section for Gamma-only).",
        desc_zh="布里渊区 k 点采样方案（默认不启用即仅 Gamma 点；周期小晶胞常用 MONKHORST-PACK）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.KPOINTS",
        "SYMMETRY",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Reduce k-points using crystal space-group symmetry.",
        desc_zh="是否利用晶体对称性约化 k 点。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.KPOINTS",
        "FULL_GRID",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Use the full unreduced k-point grid instead of time-reversal symmetry reduction.",
        desc_zh="是否使用完整未约化 k 点网格。",
    ),
    # ---------------- MOTION.GEO_OPT ----------------
    ParamSpec(
        "MOTION.GEO_OPT",
        "TYPE",
        "enum",
        "MINIMIZATION",
        options=("MINIMIZATION", "TRANSITION_STATE"),
        desc_en="Geometry optimization objective (local minimum vs transition state search).",
        desc_zh="几何优化目标类型（极小值优化 MINIMIZATION 或过渡态搜索 TRANSITION_STATE）。",
    ),
    ParamSpec(
        "MOTION.GEO_OPT",
        "OPTIMIZER",
        "enum",
        "BFGS",
        options=("BFGS", "LBFGS", "CG"),
        desc_en="Optimization algorithm (BFGS for <= few hundred atoms; LBFGS for large systems; CG for rough starts).",
        desc_zh="几何优化算法（默认 BFGS；大体系推荐 LBFGS；初始构型较差时用 CG）。",
    ),
    ParamSpec(
        "MOTION.GEO_OPT",
        "MAX_ITER",
        "int",
        "200",
        min_val=1,
        max_val=10000,
        step=50,
        desc_en="Maximum number of geometry optimization steps.",
        desc_zh="几何优化最大步数。",
    ),
    ParamSpec(
        "MOTION.GEO_OPT",
        "MAX_FORCE",
        "sci",
        "4.5E-4 Ha/bohr",
        options=("1.0E-3", "4.5E-4", "3.0E-4", "1.0E-4", "5.0E-5"),
        unit="Ha/bohr",
        desc_en="Convergence criterion for the maximum atomic force component.",
        desc_zh="最大原子受力收敛阈值（单位 Hartree/bohr，手册默认 4.5E-4）。",
    ),
    ParamSpec(
        "MOTION.GEO_OPT",
        "RMS_FORCE",
        "sci",
        "3.0E-4 Ha/bohr",
        options=("5.0E-4", "3.0E-4", "1.0E-4", "5.0E-5"),
        unit="Ha/bohr",
        desc_en="Convergence criterion for the RMS atomic force.",
        desc_zh="均方根原子受力收敛阈值（手册默认 3.0E-4 Ha/bohr）。",
    ),
    ParamSpec(
        "MOTION.GEO_OPT",
        "MAX_DR",
        "sci",
        "3.0E-3 bohr",
        options=("5.0E-3", "3.0E-3", "1.0E-3", "5.0E-4"),
        unit="bohr",
        desc_en="Convergence criterion for the maximum atomic displacement.",
        desc_zh="最大原子位移收敛阈值（手册默认 3.0E-3 bohr）。",
    ),
    ParamSpec(
        "MOTION.GEO_OPT",
        "RMS_DR",
        "sci",
        "1.5E-3 bohr",
        options=("3.0E-3", "1.5E-3", "5.0E-4", "2.0E-4"),
        unit="bohr",
        desc_en="Convergence criterion for the RMS atomic displacement.",
        desc_zh="均方根原子位移收敛阈值（手册默认 1.5E-3 bohr）。",
    ),
    # ---------------- MOTION.CELL_OPT ----------------
    ParamSpec(
        "MOTION.CELL_OPT",
        "TYPE",
        "enum",
        "DIRECT_CELL_OPT",
        options=("DIRECT_CELL_OPT", "GEO_OPT", "MD"),
        desc_en="Cell optimization coupling scheme (DIRECT_CELL_OPT optimizes atoms & cell simultaneously).",
        desc_zh="晶胞优化策略（默认 DIRECT_CELL_OPT 同时优化原子与晶胞，GEO_OPT 为内外嵌套优化）。",
    ),
    ParamSpec(
        "MOTION.CELL_OPT",
        "OPTIMIZER",
        "enum",
        "BFGS",
        options=("BFGS", "LBFGS", "CG"),
        desc_en="Optimizer algorithm for variable-cell relaxation.",
        desc_zh="晶胞优化算法（默认 BFGS）。",
    ),
    ParamSpec(
        "MOTION.CELL_OPT",
        "MAX_ITER",
        "int",
        "200",
        min_val=1,
        max_val=10000,
        step=50,
        desc_en="Maximum number of cell optimization steps.",
        desc_zh="晶胞优化最大步数。",
    ),
    ParamSpec(
        "MOTION.CELL_OPT",
        "MAX_FORCE",
        "sci",
        "4.5E-4 Ha/bohr",
        options=("1.0E-3", "4.5E-4", "3.0E-4", "1.0E-4", "5.0E-5"),
        unit="Ha/bohr",
        desc_en="Convergence criterion for the maximum force during cell optimization.",
        desc_zh="晶胞优化最大受力收敛阈值（手册默认 4.5E-4 Ha/bohr）。",
    ),
    ParamSpec(
        "MOTION.CELL_OPT",
        "PRESSURE_TOLERANCE",
        "float",
        "100.0 bar",
        unit="bar",
        min_val=1.0,
        max_val=5000.0,
        step=10.0,
        decimals=1,
        desc_en="Pressure convergence tolerance for cell optimization in bar.",
        desc_zh="晶胞优化压强收敛容差（单位 bar，默认 100.0 bar）。",
    ),
    ParamSpec(
        "MOTION.CELL_OPT",
        "EXTERNAL_PRESSURE",
        "float",
        "0.0 bar",
        unit="bar",
        min_val=-100000.0,
        max_val=1000000.0,
        step=100.0,
        decimals=1,
        desc_en="Target external isotropic pressure in bar.",
        desc_zh="目标外加各向同性压强（单位 bar，默认 0.0 bar）。",
    ),
    ParamSpec(
        "MOTION.CELL_OPT",
        "KEEP_ANGLES",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Keep unit-cell interaxial angles (alpha, beta, gamma) fixed during CELL_OPT.",
        desc_zh="晶胞优化时保持晶胞夹角（α, β, γ）不变。",
    ),
    ParamSpec(
        "MOTION.CELL_OPT",
        "KEEP_SYMMETRY",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Preserve the initial Bravais lattice symmetry during CELL_OPT.",
        desc_zh="晶胞优化时保持初始晶系对称性。",
    ),
    ParamSpec(
        "MOTION.CELL_OPT",
        "KEEP_SPACE_GROUP",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Preserve the crystal space group symmetry during CELL_OPT.",
        desc_zh="晶胞优化时保持空间群对称性。",
    ),
    # ---------------- MOTION.MD ----------------
    ParamSpec(
        "MOTION.MD",
        "ENSEMBLE",
        "enum",
        "NVE",
        options=(
            "NVE",
            "NVT",
            "NPT_I",
            "NPT_F",
            "NPT_IA",
            "NPE_F",
            "NPE_I",
            "LANGEVIN",
            "REFTRAJ",
            "MSST",
            "MSST_DAMPED",
        ),
        desc_en="Thermodynamic ensemble for molecular dynamics (NVE, NVT, NPT_I, NPT_F, etc.).",
        desc_zh="分子动力学统计系综（手册默认 NVE；恒温选 NVT，恒温恒压选 NPT_I/NPT_F）。",
    ),
    ParamSpec(
        "MOTION.MD",
        "STEPS",
        "int",
        "3",
        min_val=1,
        max_val=10000000,
        step=100,
        desc_en="Total number of MD integration steps.",
        desc_zh="分子动力学总积分步数（手册默认 3 步，生产运行常设 1000–100000）。",
    ),
    ParamSpec(
        "MOTION.MD",
        "TIMESTEP",
        "float",
        "0.5 fs",
        unit="fs",
        min_val=0.05,
        max_val=10.0,
        step=0.1,
        decimals=2,
        desc_en="Nuclear equations-of-motion integration timestep in femtoseconds.",
        desc_zh="分子动力学时间步长（单位 fs，含氢体系通常用 0.5 fs）。",
    ),
    ParamSpec(
        "MOTION.MD",
        "TEMPERATURE",
        "float",
        "300.0 K",
        unit="K",
        min_val=1.0,
        max_val=10000.0,
        step=10.0,
        decimals=1,
        desc_en="Target simulation temperature in Kelvin.",
        desc_zh="分子动力学目标温度（单位 K，默认 300.0 K）。",
    ),
    ParamSpec(
        "MOTION.MD.THERMOSTAT",
        "TYPE",
        "enum",
        "NOSE",
        options=("NOSE", "CSVR", "GLE", "AD_LANGEVIN"),
        desc_en="Thermostat algorithm for NVT/NPT dynamics (CSVR or NOSE recommended).",
        desc_zh="恒温热浴算法（手册默认 NOSE；平衡与控温常用 CSVR 或 NOSE）。",
    ),
    ParamSpec(
        "MOTION.MD.THERMOSTAT",
        "REGION",
        "enum",
        "GLOBAL",
        options=("GLOBAL", "MOLECULE", "MASSIVE", "DEFINED", "THERMAL", "NONE"),
        desc_en="Coupling region of the thermostat (GLOBAL couples entire system; MASSIVE per-DOF).",
        desc_zh="热浴耦合范围（默认 GLOBAL 全局控温，MASSIVE 为逐自由度强控温）。",
    ),
    ParamSpec(
        "MOTION.MD.BAROSTAT",
        "PRESSURE",
        "float",
        "0.0 bar",
        unit="bar",
        min_val=-100000.0,
        max_val=1000000.0,
        step=1.0,
        decimals=2,
        desc_en="Target barostat pressure for NPT ensembles in bar.",
        desc_zh="NPT 恒压器目标压强（单位 bar，默认 0.0 bar）。",
    ),
    ParamSpec(
        "MOTION.MD.BAROSTAT",
        "TIMECON",
        "float",
        "1000.0 fs",
        unit="fs",
        min_val=10.0,
        max_val=100000.0,
        step=50.0,
        decimals=1,
        desc_en="Barostat relaxation time constant in femtoseconds.",
        desc_zh="恒压器弛豫时间常数（单位 fs，默认 1000.0 fs）。",
    ),
    # ---------------- MOTION.CONSTRAINT.FIXED_ATOMS ----------------
    ParamSpec(
        "MOTION.CONSTRAINT.FIXED_ATOMS",
        "COMPONENTS_TO_FIX",
        "enum",
        "XYZ",
        options=("XYZ", "XY", "XZ", "YZ", "X", "Y", "Z"),
        desc_en="Cartesian coordinate components constrained for the fixed atom indices.",
        desc_zh="固定原子的笛卡尔约束方向分量（默认 XYZ 全固定）。",
    ),
    # ---------------- FORCE_EVAL.SUBSYS.CELL ----------------
    ParamSpec(
        "FORCE_EVAL.SUBSYS.CELL",
        "PERIODIC",
        "enum",
        "XYZ",
        options=("XYZ", "XY", "XZ", "YZ", "X", "Y", "Z", "NONE"),
        desc_en="Periodic boundary condition directions for the simulation cell.",
        desc_zh="模拟晶胞周期性边界条件方向（默认 XYZ）。",
    ),
    ParamSpec(
        "FORCE_EVAL.SUBSYS.CELL",
        "SYMMETRY",
        "enum",
        "NONE",
        options=(
            "NONE",
            "CUBIC",
            "HEXAGONAL_GAMMA_120",
            "HEXAGONAL_GAMMA_60",
            "MONOCLINIC",
            "ORTHORHOMBIC",
            "RHOMBOHEDRAL",
            "TETRAGONAL",
            "TRICLINIC",
        ),
        desc_en="Crystal symmetry constraint for the unit cell.",
        desc_zh="晶胞对称性约束类型（默认 NONE）。",
    ),
    # ---------------- FORCE_EVAL.SUBSYS.KIND ----------------
    ParamSpec(
        "FORCE_EVAL.SUBSYS.KIND",
        "BASIS_SET",
        "string",
        "None (required)",
        desc_en="Gaussian basis set name defined in BASIS_SET_FILE_NAME (e.g. DZVP-MOLOPT-SR-GTH-q6).",
        desc_zh="该元素使用的基组名称（需存在于基组库中，如 DZVP-MOLOPT-SR-GTH-q6）。",
    ),
    ParamSpec(
        "FORCE_EVAL.SUBSYS.KIND",
        "POTENTIAL",
        "string",
        "None (required)",
        desc_en="Pseudopotential or ALL-electron potential name (e.g. GTH-PBE-q6).",
        desc_zh="该元素使用的赝势名称（如 GTH-PBE-q6 或 ALL）。",
    ),
    ParamSpec(
        "FORCE_EVAL.SUBSYS.KIND",
        "MAGNETIZATION",
        "float",
        "0.0",
        min_val=-10.0,
        max_val=10.0,
        step=0.5,
        decimals=2,
        desc_en="Initial atomic spin magnetization (unpaired electrons) for UKS calculations.",
        desc_zh="UKS 自旋极化计算中该物种的初始磁矩（未成对电子数，默认 0.0）。",
    ),
    ParamSpec(
        "FORCE_EVAL.SUBSYS.KIND",
        "ELEMENT",
        "string",
        "From KIND label",
        desc_en="Chemical element symbol when the KIND label carries a custom suffix (e.g. Fe1 -> Fe).",
        desc_zh="当 KIND 标签带自定义编号（如 Fe1）时显式指定化学元素符号。",
    ),
    ParamSpec(
        "FORCE_EVAL.SUBSYS.KIND",
        "GHOST",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Treat this kind as a ghost atom (basis functions only, no nuclear charge/core, used in BSSE).",
        desc_zh="将该物种设为鬼原子（仅保留基函数，用于 BSSE 计算，默认 FALSE）。",
    ),
    ParamSpec(
        "FORCE_EVAL.SUBSYS.COORD",
        "SCALED",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Interpret atomic coordinates as fractional/scaled coordinates in units of the cell vectors.",
        desc_zh="按晶胞分数坐标解析 &COORD（默认 FALSE，即笛卡尔坐标）。",
    ),
    ParamSpec(
        "FORCE_EVAL.SUBSYS.COORD",
        "UNIT",
        "enum",
        "angstrom",
        options=("angstrom", "bohr", "nm", "pm"),
        desc_en="Length unit for Cartesian atomic coordinates in &COORD.",
        desc_zh="&COORD 中笛卡尔坐标的长度单位（默认 angstrom）。",
    ),
    # ---------------- FORCE_EVAL.DFT.PRINT (Multiwfn / Electronic Analysis) ----------------
    ParamSpec(
        "FORCE_EVAL.DFT.PRINT.PDOS",
        "NLUMO",
        "int",
        "-1",
        min_val=-1,
        max_val=5000,
        step=5,
        desc_en="Number of unoccupied MOs included in PDOS (-1 includes all available LUMOs).",
        desc_zh="PDOS 输出包含的未占轨道数（-1 表示全部，默认 -1）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.PRINT.PDOS",
        "COMPONENTS",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Resolve PDOS into individual angular-momentum components (px, py, pz, dxy, ...).",
        desc_zh="将 PDOS 进一步分解到各角动量分量（px/py/pz/d 轨道，默认 FALSE）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.PRINT.MO_CUBES",
        "WRITE_CUBE",
        "bool",
        "TRUE",
        options=("TRUE", "FALSE"),
        desc_en="Write 3D Gaussian cube files for selected molecular orbitals (set FALSE to print eigenvalues only).",
        desc_zh="是否输出分子轨道三维 cube 文件（设为 FALSE 仅输出能级，默认 TRUE）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.PRINT.MO_CUBES",
        "NHOMO",
        "int",
        "1",
        min_val=-1,
        max_val=200,
        step=1,
        desc_en="Number of highest occupied MOs (HOMOs) to print.",
        desc_zh="输出的最高占据分子轨道（HOMO）数量（默认 1）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.PRINT.MO_CUBES",
        "NLUMO",
        "int",
        "1",
        min_val=-1,
        max_val=200,
        step=1,
        desc_en="Number of lowest unoccupied MOs (LUMOs) to print.",
        desc_zh="输出的最低未占分子轨道（LUMO）数量（默认 1）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.PRINT.E_DENSITY_CUBE",
        "STRIDE",
        "string",
        "2 2 2",
        desc_en="Grid stride (nx ny nz) for electron density cube output (1 1 1 for full grid resolution).",
        desc_zh="电子密度 cube 输出网格步长（如 1 1 1 为全精度，默认 2 2 2）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.PRINT.MO_MOLDEN",
        "NDIGITS",
        "int",
        "6",
        min_val=3,
        max_val=12,
        step=1,
        desc_en="Number of decimal digits written to the Molden wavefunction file (for Multiwfn analysis).",
        desc_zh="输出 Molden 波函数文件的有效位数（用于 Multiwfn 分析，默认 6）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.PRINT.MO_MOLDEN",
        "GTO_KIND",
        "enum",
        "SPHERICAL",
        options=("SPHERICAL", "CARTESIAN"),
        desc_en="Gaussian basis representation written to the Molden file (SPHERICAL recommended for Multiwfn).",
        desc_zh="Molden 波函数文件输出的高斯基函数形式（Multiwfn 推荐 SPHERICAL）。",
    ),
    ParamSpec(
        "FORCE_EVAL.DFT.PRINT.MOMENTS",
        "PERIODIC",
        "bool",
        "TRUE",
        options=("TRUE", "FALSE"),
        desc_en="Use Berry-phase periodic dipole formulation (TRUE for periodic crystals, FALSE for isolated molecules).",
        desc_zh="偶极矩计算是否采用周期性 Berry 相位公式（周期体系选 TRUE，孤立分子选 FALSE；开启红外强度时必填）。",
    ),
    # ---------------- FORCE_EVAL.BSSE ----------------
    ParamSpec(
        "FORCE_EVAL.BSSE.FRAGMENT",
        "LIST",
        "string",
        "None",
        desc_en="1-based atom indices belonging to this BSSE fragment (e.g. 1..3).",
        desc_zh="属于该 BSSE 片段的 1-based 原子序号列表（如 1..3）。",
    ),
    # ---------------- FORCE_EVAL.PROPERTIES.TDDFPT ----------------
    ParamSpec(
        "FORCE_EVAL.PROPERTIES.TDDFPT",
        "KERNEL",
        "enum",
        "FULL",
        options=("FULL", "STDA", "NONE"),
        desc_en="TDDFPT response kernel (FULL for standard TDDFT, STDA for simplified TDA).",
        desc_zh="TDDFPT 响应核类型（标准 TDDFT 选 FULL，快速近似选 STDA）。",
    ),
    ParamSpec(
        "FORCE_EVAL.PROPERTIES.TDDFPT",
        "NSTATES",
        "int",
        "1",
        min_val=1,
        max_val=500,
        step=5,
        desc_en="Number of lowest electronic excited states to compute.",
        desc_zh="需要计算的最低电子激发态数目（Multiwfn 常用 10–50）。",
    ),
    ParamSpec(
        "FORCE_EVAL.PROPERTIES.TDDFPT",
        "MAX_ITER",
        "int",
        "50",
        min_val=10,
        max_val=500,
        step=10,
        desc_en="Maximum number of Davidson iterations for TDDFPT excitation convergence.",
        desc_zh="TDDFPT Davidson 迭代求解激发态的最大步数（默认 50）。",
    ),
    ParamSpec(
        "FORCE_EVAL.PROPERTIES.TDDFPT",
        "CONVERGENCE",
        "sci",
        "1.0E-5",
        options=("1.0E-4", "1.0E-5", "1.0E-6", "1.0E-7"),
        desc_en="Convergence threshold for TDDFPT excitation energies (Hartree).",
        desc_zh="TDDFPT 激发能收敛阈值（单位 Hartree，默认 1.0E-5）。",
    ),
    ParamSpec(
        "FORCE_EVAL.PROPERTIES.TDDFPT",
        "RKS_TRIPLETS",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Compute triplet excited states from a closed-shell RKS reference (requires UKS FALSE).",
        desc_zh="基于闭壳层 RKS 参考态计算三重激发态（仅 UKS=FALSE 闭壳层可用）。",
    ),
    # ---------------- MOTION.MD.THERMOSTAT.CSVR / NOSE / BAROSTAT ----------------
    ParamSpec(
        "MOTION.MD.THERMOSTAT.CSVR",
        "TIMECON",
        "float",
        "1000.0 fs",
        unit="fs",
        min_val=1.0,
        max_val=100000.0,
        step=10.0,
        decimals=1,
        desc_en="Time constant of the Canonical Sampling through Velocity Rescaling (CSVR) thermostat.",
        desc_zh="CSVR 恒温热浴时间常数（单位 fs，CP2K 默认 1000.0 fs）。",
    ),
    ParamSpec(
        "MOTION.MD.THERMOSTAT.NOSE",
        "LENGTH",
        "int",
        "3",
        min_val=1,
        max_val=10,
        step=1,
        desc_en="Number of thermostats in the Nosé-Hoover chain.",
        desc_zh="Nosé-Hoover 链式热浴长度（默认 3）。",
    ),
    ParamSpec(
        "MOTION.MD.THERMOSTAT.NOSE",
        "TIMECON",
        "float",
        "1000.0 fs",
        unit="fs",
        min_val=1.0,
        max_val=100000.0,
        step=10.0,
        decimals=1,
        desc_en="Time constant of the Nosé-Hoover thermostat.",
        desc_zh="Nosé-Hoover 热浴时间常数（单位 fs，默认 1000.0 fs）。",
    ),
    ParamSpec(
        "MOTION.MD.BAROSTAT",
        "PRESSURE",
        "float",
        "0.0 bar",
        unit="bar",
        min_val=-100000.0,
        max_val=1000000.0,
        step=1.0,
        decimals=2,
        desc_en="Target external pressure for NPT molecular dynamics (in bar).",
        desc_zh="NPT 动力学目标外压（单位 bar，默认 0.0）。",
    ),
    ParamSpec(
        "MOTION.MD.BAROSTAT",
        "TIMECON",
        "float",
        "1000.0 fs",
        unit="fs",
        min_val=1.0,
        max_val=100000.0,
        step=10.0,
        decimals=1,
        desc_en="Barostat relaxation time constant (in fs).",
        desc_zh="恒压器弛豫时间常数（单位 fs，默认 1000.0 fs）。",
    ),
    # ---------------- MOTION.BAND (NEB / CI-NEB) ----------------
    ParamSpec(
        "MOTION.BAND",
        "BAND_TYPE",
        "enum",
        "IT-NEB",
        options=("IT-NEB", "CI-NEB", "B-NEB", "D-NEB", "EB", "SM"),
        desc_en="Nudged Elastic Band variant (CI-NEB locates the exact transition-state saddle point).",
        desc_zh="NEB 路径搜索算法类型（CI-NEB 为爬坡微动弹性带，默认 IT-NEB）。",
    ),
    ParamSpec(
        "MOTION.BAND",
        "NUMBER_OF_REPLICA",
        "int",
        "0",
        min_val=2,
        max_val=100,
        step=1,
        desc_en="Total number of interpolated images (replicas) along the reaction pathway.",
        desc_zh="沿反应路径插值的结构镜像（Replica）总数（如 7 或 9）。",
    ),
    ParamSpec(
        "MOTION.BAND",
        "NPROC_REP",
        "int",
        "1",
        min_val=1,
        max_val=10000,
        step=1,
        desc_en="Number of MPI processes assigned to evaluate each NEB replica concurrently.",
        desc_zh="分配给每个 NEB 镜像并行计算的 MPI 进程数（默认 1）。",
    ),
    ParamSpec(
        "MOTION.BAND",
        "K_SPRING",
        "float",
        "0.02 a.u.",
        min_val=0.001,
        max_val=5.0,
        step=0.01,
        decimals=3,
        desc_en="Elastic spring constant connecting neighboring NEB replicas (Hartree/Bohr^2).",
        desc_zh="连接相邻 NEB 镜像的弹簧力常数（原子单位，默认 0.02）。",
    ),
    ParamSpec(
        "MOTION.BAND",
        "ROTATE_FRAMES",
        "bool",
        "TRUE",
        options=("TRUE", "FALSE"),
        desc_en="Align neighboring NEB frames by removing overall rigid rotation.",
        desc_zh="对相邻 NEB 帧消除整体刚性旋转（默认 TRUE）。",
    ),
    ParamSpec(
        "MOTION.BAND",
        "ALIGN_FRAMES",
        "bool",
        "TRUE",
        options=("TRUE", "FALSE"),
        desc_en="Align neighboring NEB frames by removing overall center-of-mass translation.",
        desc_zh="对相邻 NEB 帧消除整体质心平移（默认 TRUE）。",
    ),
    ParamSpec(
        "MOTION.BAND.CI_NEB",
        "NSTEPS_IT",
        "int",
        "0",
        min_val=0,
        max_val=500,
        step=1,
        desc_en="Number of initial IT-NEB steps performed before activating the Climbing Image.",
        desc_zh="激活爬坡镜像（Climbing Image）前先执行的 IT-NEB 预优化步数（默认 0）。",
    ),
    ParamSpec(
        "MOTION.BAND.OPTIMIZE_BAND",
        "OPT_TYPE",
        "enum",
        "DIIS",
        options=("DIIS", "MD"),
        desc_en="Band optimization driver (DIIS quasi-Newton or damped MD).",
        desc_zh="NEB 路径优化算法（DIIS 或 MD，默认 DIIS）。",
    ),
    ParamSpec(
        "MOTION.BAND.OPTIMIZE_BAND",
        "OPTIMIZE_END_POINTS",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Allow reactant and product endpoint replicas to relax during NEB optimization.",
        desc_zh="NEB 优化过程中是否允许初态与末态端点同时弛豫（默认 FALSE）。",
    ),
    ParamSpec(
        "MOTION.BAND.CONVERGENCE_CONTROL",
        "MAX_DR",
        "sci",
        "0.0002 bohr",
        options=("1.0E-2", "3.0E-3", "1.0E-3", "2.0E-4"),
        desc_en="Maximum displacement convergence threshold for NEB replicas (bohr).",
        desc_zh="NEB 最大位移收敛阈值（默认 0.0002 bohr）。",
    ),
    ParamSpec(
        "MOTION.BAND.CONVERGENCE_CONTROL",
        "MAX_FORCE",
        "sci",
        "0.00045 Ha/bohr",
        options=("5.0E-3", "2.0E-3", "1.0E-3", "4.5E-4"),
        desc_en="Maximum force convergence threshold for NEB replicas (Ha/bohr).",
        desc_zh="NEB 最大受力收敛阈值（默认 0.00045 Ha/bohr）。",
    ),
    # ---------------- MOTION.PRINT.TRAJECTORY ----------------
    ParamSpec(
        "MOTION.PRINT.TRAJECTORY",
        "FORMAT",
        "enum",
        "XYZ",
        options=("XYZ", "XMOL", "DCD", "DCD_ALIGNED_CELL", "PDB", "ATOMIC"),
        desc_en="Trajectory output format for GEO_OPT, CELL_OPT, and MD runs.",
        desc_zh="优化与分子动力学轨迹输出格式（默认 XYZ）。",
    ),
    # ---------------- VIBRATIONAL_ANALYSIS ----------------
    ParamSpec(
        "VIBRATIONAL_ANALYSIS",
        "DX",
        "float",
        "0.01 bohr",
        unit="bohr",
        min_val=0.001,
        max_val=0.1,
        step=0.005,
        decimals=4,
        desc_en="Finite-difference Cartesian displacement step for numerical Hessian evaluation (bohr).",
        desc_zh="有限差分计算 Hessian 矩阵的位移步长（单位 bohr，默认 0.01）。",
    ),
    ParamSpec(
        "VIBRATIONAL_ANALYSIS",
        "NPROC_REP",
        "int",
        "1",
        min_val=1,
        max_val=10000,
        step=1,
        desc_en="Number of MPI processes per replica for parallel finite-difference displacements.",
        desc_zh="并行计算有限差分位移时每个副本分配的 MPI 进程数（默认 1）。",
    ),
    ParamSpec(
        "VIBRATIONAL_ANALYSIS",
        "FULLY_PERIODIC",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Skip projection of rotational modes (enable for periodic crystals/slabs).",
        desc_zh="完全周期体系模式（跳过转动模式投影，周期性晶体/表面建议设为 TRUE，默认 FALSE）。",
    ),
    ParamSpec(
        "VIBRATIONAL_ANALYSIS",
        "INTENSITIES",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Compute IR vibrational intensities from Berry-phase / molecular dipole derivatives.",
        desc_zh="计算红外振动强度（默认 FALSE）。",
    ),
    ParamSpec(
        "VIBRATIONAL_ANALYSIS",
        "THERMOCHEMISTRY",
        "bool",
        "FALSE",
        options=("TRUE", "FALSE"),
        desc_en="Compute ideal-gas thermochemistry (ZPE, enthalpy, entropy, Gibbs free energy).",
        desc_zh="输出零点能、焓、熵与吉布斯自由能热化学校正（默认 FALSE）。",
    ),
    ParamSpec(
        "VIBRATIONAL_ANALYSIS",
        "TC_TEMPERATURE",
        "float",
        "273.15 K",
        unit="K",
        min_val=1.0,
        max_val=10000.0,
        step=10.0,
        decimals=2,
        desc_en="Temperature (K) used for vibrational thermochemistry.",
        desc_zh="热化学分析参考温度（单位 K，默认 273.15 K）。",
    ),
    ParamSpec(
        "VIBRATIONAL_ANALYSIS",
        "TC_PRESSURE",
        "float",
        "101325.0 Pa",
        unit="Pa",
        min_val=1.0,
        max_val=1e9,
        step=1000.0,
        decimals=1,
        desc_en="Pressure (Pa) used for vibrational thermochemistry (1 atm = 101325 Pa).",
        desc_zh="热化学分析参考压强（单位 Pa，默认 101325 Pa）。",
    ),
    ParamSpec(
        "VIBRATIONAL_ANALYSIS.PRINT.MOLDEN_VIB",
        "FILENAME",
        "string",
        "VIBRATIONS",
        desc_en="Output filename prefix for Molden normal-mode visualization file.",
        desc_zh="Molden 简正振动模式输出文件前缀（可用于 Multiwfn/Molden 可视化）。",
    ),
)

_SPEC_BY_FULL_PATH: Dict[str, ParamSpec] = {}
_SPECS_BY_SECTION: Dict[str, List[ParamSpec]] = {}
for _spec in CP2K_PARAM_SPECS:
    _SPEC_BY_FULL_PATH[_spec.full_path] = _spec
    _SPECS_BY_SECTION.setdefault(_spec.section_path, []).append(_spec)


_SPEC_ALIASES: Dict[str, str] = {
    "GLOBAL.PROJECT_NAME": "GLOBAL.PROJECT",
    "GLOBAL.IOLEVEL": "GLOBAL.PRINT_LEVEL",
    "FORCE_EVAL.DFT.LSD": "FORCE_EVAL.DFT.UKS",
    "FORCE_EVAL.DFT.UNRESTRICTED_KOHN_SHAM": "FORCE_EVAL.DFT.UKS",
    "FORCE_EVAL.DFT.SPIN_POLARIZED": "FORCE_EVAL.DFT.UKS",
    "FORCE_EVAL.DFT.MULTIP": "FORCE_EVAL.DFT.MULTIPLICITY",
    "FORCE_EVAL.DFT.POISSON.PSOLVER": "FORCE_EVAL.DFT.POISSON.POISSON_SOLVER",
    "FORCE_EVAL.DFT.POISSON.POISSON": "FORCE_EVAL.DFT.POISSON.POISSON_SOLVER",
    "FORCE_EVAL.DFT.MGRID.RELATIVE_CUTOFF": "FORCE_EVAL.DFT.MGRID.REL_CUTOFF",
    "FORCE_EVAL.DFT.QS.INTERPOLATION": "FORCE_EVAL.DFT.QS.EXTRAPOLATION",
    "FORCE_EVAL.DFT.QS.WF_INTERPOLATION": "FORCE_EVAL.DFT.QS.EXTRAPOLATION",
    "MOTION.MD.TEMP_TOLERANCE": "MOTION.MD.TEMP_TOL",
    "MOTION.MD.TEMPERATURE_TOLERANCE": "MOTION.MD.TEMP_TOL",
}
_BRACKET_RE = re.compile(r"\[[^\]]*\]")


@lru_cache(maxsize=512)
def normalize_section_path(section_path: str) -> str:
    """Strip section parameters like `KIND[O]` -> `KIND` and uppercase segments."""
    cleaned = _BRACKET_RE.sub("", section_path or "")
    parts = [seg.strip().upper() for seg in cleaned.split(".") if seg.strip()]
    return ".".join(parts)


@lru_cache(maxsize=1024)
def lookup_param_spec(section_path: str, keyword: str) -> Optional[ParamSpec]:
    """Look up an official CP2K manual ParamSpec by section path and keyword."""
    norm_sec = normalize_section_path(section_path)
    kw = (keyword or "").strip().upper()
    if not norm_sec or not kw:
        return None
    full = f"{norm_sec}.{kw}"
    spec = _SPEC_BY_FULL_PATH.get(full)
    if spec is not None:
        return spec
    target = _SPEC_ALIASES.get(full)
    return _SPEC_BY_FULL_PATH.get(target) if target else None


@lru_cache(maxsize=512)
def get_param_spec(full_path: str) -> Optional[ParamSpec]:
    """Look up a ParamSpec by dot-separated full path (e.g. `FORCE_EVAL.DFT.MGRID.CUTOFF`)."""
    if "." not in full_path:
        return None
    sec, _, kw = full_path.rpartition(".")
    return lookup_param_spec(sec, kw)


def list_section_param_specs(section_path: str) -> List[ParamSpec]:
    """Return all official CP2K manual ParamSpecs registered under `section_path`."""
    norm_sec = normalize_section_path(section_path)
    return list(_SPECS_BY_SECTION.get(norm_sec, ()))


def list_all_schema_sections() -> List[str]:
    """Return all canonical CP2K section paths in logical declaration order."""
    return list(_SPECS_BY_SECTION.keys())


def is_equal_to_cp2k_default(spec: ParamSpec, raw_value: str) -> bool:
    """Return True if `raw_value` semantically equals `spec.default` per CP2K conventions."""
    val = (raw_value or "").strip()
    def_tok = spec.default_value_token()
    if not def_tok:
        return not val
    if not val:
        return True

    if spec.kind == "bool":
        def _b(s: str) -> Optional[bool]:
            u = s.strip().upper()
            if u in ("T", "TRUE", ".TRUE.", "YES", "ON", "1"):
                return True
            if u in ("F", "FALSE", ".FALSE.", "NO", "OFF", "0"):
                return False
            return None

        bv, bd = _b(val), _b(def_tok)
        return bv is not None and bd is not None and bv == bd

    if spec.kind in ("int", "float", "sci"):
        try:
            fv = float(val.split()[0].replace("D", "E").replace("d", "e"))
            fd = float(def_tok.replace("D", "E").replace("d", "e"))
            if abs(fd) < 1e-18:
                return abs(fv) < 1e-18
            return abs(fv - fd) <= max(1e-12, abs(fd) * 1e-6)
        except (ValueError, IndexError):
            return val.upper() == def_tok.upper()

    if spec.kind == "enum":
        vu = val.upper()
        du = def_tok.upper()
        if vu == du:
            return True
        from cp2k_studio.core.cp2k_abbreviations import apply_cp2k_abbreviations

        # Handle equivalent enum abbreviations (e.g. CG == CONJUGATE_GRADIENT, MT == MARTYNA_TUCKERMAN)
        pair_map = {
            ("CG", "CONJUGATE_GRADIENT"),
            ("SD", "STEEPEST_DESCENT"),
            ("MT", "MARTYNA_TUCKERMAN"),
            ("GEO_OPT", "GEOMETRY_OPTIMIZATION"),
            ("MD", "MOLECULAR_DYNAMICS"),
            ("MC", "MONTECARLO"),
            ("WFN_OPT", "WAVEFUNCTION_OPTIMIZATION"),
            ("ENERGY_FORCE", "ENERGY_AND_FORCES"),
            ("QS", "QUICKSTEP"),
            ("SL", "SCALAPACK"),
        }
        return (vu, du) in pair_map or (du, vu) in pair_map

    return val.strip().upper() == spec.default.strip().upper()


def _element_from_kind(kind_label: str) -> str:
    raw = re.sub(r"[^A-Za-z].*$", "", (kind_label or "").strip())
    if not raw:
        return ""
    return raw[0].upper() + raw[1:].lower()


def suggest_basis_sets(kind_label: str, current_value: str = "") -> List[str]:
    """Return selectable CP2K MOLOPT / GTH basis set options for a given element/kind."""
    sym = _element_from_kind(kind_label)
    q = _DEFAULT_GTH_Q.get(sym)
    choices: List[str] = []
    if current_value and current_value.strip():
        choices.append(current_value.strip())
    if q is not None:
        candidates = [
            f"DZVP-MOLOPT-SR-GTH-q{q}",
            f"SZV-MOLOPT-SR-GTH-q{q}",
            f"DZVP-MOLOPT-GTH-q{q}",
            f"TZVP-MOLOPT-GTH-q{q}",
            f"TZV2P-MOLOPT-GTH-q{q}",
            f"TZV2PX-MOLOPT-GTH-q{q}",
            f"TZVP-MOLOPT-SR-GTH-q{q}",
        ]
    else:
        candidates = []
    candidates.extend(
        [
            "DZVP-MOLOPT-SR-GTH",
            "SZV-MOLOPT-SR-GTH",
            "DZVP-MOLOPT-GTH",
            "TZVP-MOLOPT-GTH",
            "TZV2P-MOLOPT-GTH",
            "TZV2PX-MOLOPT-GTH",
            "DZVP-GTH-PBE",
            "TZVP-GTH-PBE",
            "6-31G*",
        ]
    )
    for c in candidates:
        if c not in choices:
            choices.append(c)
    return choices


def suggest_potentials(kind_label: str, xc_name: str = "PBE", current_value: str = "") -> List[str]:
    """Return selectable CP2K GTH / ALL pseudopotential options for a given element/kind."""
    sym = _element_from_kind(kind_label)
    q = _DEFAULT_GTH_Q.get(sym)
    xc_family = (xc_name or "PBE").strip().upper()
    if xc_family in ("REVPBE", "PBESOL", "PBE0", "HSE06", "SCAN"):
        xc_family = "PBE"
    elif xc_family in ("B3LYP", "OLYP"):
        xc_family = "BLYP"
    elif xc_family == "LDA":
        xc_family = "PADE"

    families: List[str] = [xc_family]
    for fam in ("PBE", "BLYP", "BP", "PADE", "HCTH120"):
        if fam not in families:
            families.append(fam)

    choices: List[str] = []
    if current_value and current_value.strip():
        choices.append(current_value.strip())
    if q is not None:
        for fam in families:
            cand = f"GTH-{fam}-q{q}"
            if cand not in choices:
                choices.append(cand)
    for fam in families:
        cand = f"GTH-{fam}"
        if cand not in choices:
            choices.append(cand)
    if "ALL" not in choices:
        choices.append("ALL")
    return choices
