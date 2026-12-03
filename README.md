# CP2K Studio

A modern, cross-platform, **Structure-First** graphical desktop workbench for **CP2K** input preparation, hardware-accelerated 3D molecular/crystal & volumetric orbital visualization, and lossless `.inp` generation.

Built with **PySide6 (Qt 6)**, **OpenGL 3.3+**, **VTK**, **ASE**, **NumPy**, and a built-in lossless **CP2K AST** engine (`cp2k_studio.core.inp`).

---

## Highlights

- **Hardware-Accelerated 3D Structure & Volumetric Viewport**
  - Matte ceramic ball-and-stick, space-filling (CPK), stick, and wireframe rendering with automatic GPU detection (Intel / AMD / NVIDIA) and CPU software raster fallback.
  - Native **MOLDEN** wavefunction orbital evaluation (4 grid tiers with cubic smooth interpolation + GPU per-pixel Phong translucent dual-lobe rendering) and **Gaussian / CP2K CUBE** isosurface visualization.
  - Periodic boundary bond completion, supercell display ($1\times 1\times 1$ to $3\times 3\times 3$), interactive bond/angle/dihedral measurement, one-click `&FIXED_ATOMS` constraints, and high-DPI image export (`PNG / JPG / BMP / PDF` with white-margin framing and transparent background support).
  - Imports and exports `XYZ / EXTXYZ / PDB / GJF / CIF / SDF / MOL2 / VASP POSCAR / XSF / CUBE / MOLDEN / CP2K .inp`.
- **Multiwfn-Inspired Predefined Templates & Precision Presets**
  - **9 Calculation Modes**: Single-Point Energy, Geometry Optimization (`GEO_OPT`), Cell Optimization (`CELL_OPT`), Excited States (`TDDFPT`), Transition State Search (`CI-NEB`), Counterpoise (`BSSE`), Ab Initio Molecular Dynamics (`AIMD NVT/CSVR`), Vibrational Frequency (`VIBRATIONAL_ANALYSIS`), and Electronic Structure (`PDOS / MO_CUBES / MO_MOLDEN`).
  - **4 Precision Tiers**: `Fast`, `Standard`, `Accurate`, and `Ultra` controlling multigrid cutoffs (`CUTOFF`, `REL_CUTOFF`, `NGRIDS`), `EPS_DEFAULT`, inner/outer/history SCF loop counts, and optimization convergence thresholds.
  - Customizable **Predefined** details dialog with persistent save-overwrite (`~/.cp2k_studio/predefined_templates.json`) and one-click **Restore Factory Defaults**.
  - **Multiwfn-style `.inp` layout**: `&SUBSYS` (`&CELL` as 3×3 lattice vector matrix `A/B/C`, `&COORD`, `&KIND`) cleanly placed above `&DFT`, automatically preserving existing Project Name, Structure, Basis Sets, Cell, and Fixed Atoms.
  - **Built-in CP2K Conflict Shield**: automatically resolves known CP2K incompatibilities (`&OT` vs `&DIAGONALIZATION`/`&SMEAR`/`&MIXING`/`MAX_DIIS`/`LINESEARCH`, `&TDDFPT` vs `&SMEAR`/`RKS_TRIPLETS`, periodic `CI-NEB` frame rotation, `VIBRATIONAL_ANALYSIS` `INTENSITIES` → `&MOMENTS`, analytical stress tensor vs `CALCULATE_C9_TERM`, `LDA/PADE` vs DFT-D3, and `MULTIPLICITY` → `UKS`).
- **Visual Calculation Setup & Official CP2K Parameter Tree**
  - Curated tabs for **Task & DFT**, **Grid & SCF**, **Motion & Fix**, **Basis & Potential**, **Advanced AST Inspector**, and **All Parameters (CP2K)** with default-omission semantics (default values stay out of `.inp`; non-default edits sync losslessly).
  - Live syntax highlighting, real-time CP2K 2026 diagnostics, automatic CP2K keyword abbreviations, and full `Ctrl+Z` / `Ctrl+Y` undo/redo.
- **Smooth Antialiased UI & Display Font Scaling**
  - Continuously scales all UI typography, code editor fonts, inspector/schema tables, and 3D viewport HUD/atom labels across **75%–160%** with subpixel antialiasing and optically centered geometric vector toolbar controls (`Ctrl++`, `Ctrl+-`, `Ctrl+0`, or the View menu slider).
- **Complete Headless CLI (`cp2k-studio <cmd>` / `cp2k-studio-cli <cmd>`)**
  - Every CP2K Studio capability is scriptable from the terminal with `--json` output support: `inspect`, `validate`, `format`, `abbreviate`, `expand`, `param`, `ast`, `template`, `schema`, `structure`, `packs`, `volumetric`, and offscreen 3D `render` (`PNG / JPG / BMP / PDF`).
- **Extensible Language & Atom Color Packs**
  - Built-in English UI plus external JSON language packs (includes Simplified Chinese [`language_packs/zh_CN.json`](language_packs/zh_CN.json)) and external atom color packs.
  - Warm Alabaster Light Theme (default) and Warm Obsidian Dark Theme.

---

## Installation

### Download Standalone Binaries (No Python Required)

Pre-built, completely self-contained native desktop executables (with a curated `Examples/` folder of molecules, crystals, surface slabs, CP2K `.inp` files, and MOLDEN orbitals — zero exposed `.py` files and zero system Python dependency) are published automatically on the [Releases](https://github.com/lightzfpwings/CP2K_Studio/releases) page:

- **Windows (x64)**: Download `CP2K_Studio-<version>-windows-x64.zip`, extract, and launch `CP2K_Studio.exe` directly alongside `Examples/`.
- **macOS (Apple Silicon arm64)**: Download `CP2K_Studio-<version>-macos-arm64.dmg`, drag `CP2K Studio.app` to Applications, and explore `Examples/`.
- **Linux (x64)**: Download `CP2K_Studio-<version>-linux-x64.AppImage` (`chmod +x` and run) or extract `CP2K_Studio-<version>-linux-x64.tar.gz` (single `CP2K_Studio` executable + `Examples/`).

### Install from source (Python 3.10+)

```bash
# 1. Create and activate an environment (recommended: Conda or venv)
conda create -n cp2k_studio python=3.11 -y
conda activate cp2k_studio

# 2. Install CP2K Studio
pip install -e ".[dev]"
```

### Build a Local Standalone Bundle

```bash
pip install -e ".[packaging]"
python packaging/build_release.py --version v0.3.0
```

---

## Quick Start

### Desktop GUI

```bash
# Launch CP2K Studio
cp2k-studio

# Open a CP2K input file, crystal/molecular structure, MOLDEN orbital, or CUBE grid directly
cp2k-studio path/to/input.inp
cp2k-studio path/to/structure.cif
cp2k-studio path/to/orbitals.molden
cp2k-studio path/to/density.cube

# Launch with Simplified Chinese language pack, dark theme, or smooth font scaling
cp2k-studio --lang zh_CN --theme dark --font-scale 120%
```

### Headless CLI (Full Feature Parity)

All features are also available headlessly via `cp2k-studio <command>`, `cp2k-studio-cli <command>`, or `python -m cp2k_studio <command>`:

```bash
# Inspect, validate, format, abbreviate, expand, or edit CP2K .inp files losslessly
cp2k-studio inspect input.inp --json
cp2k-studio validate input.inp --strict
cp2k-studio format input.inp --diff
cp2k-studio abbreviate input.inp -o input_abbr.inp
cp2k-studio expand input.inp --var CUTOFF=500 -o expanded.inp
cp2k-studio param set input.inp FORCE_EVAL.DFT.MGRID.CUTOFF 600 -i
cp2k-studio ast input.inp --json

# Generate CP2K 2026 templates & query the official CP2K parameter schema
cp2k-studio template list
cp2k-studio template generate geo_opt --precision accurate --structure mol.xyz --cubic-cell 6.0 -o opt.inp
cp2k-studio schema search cutoff
cp2k-studio schema info FORCE_EVAL.DFT.MGRID.CUTOFF
cp2k-studio schema basis O
cp2k-studio schema potential O --xc PBE

# Convert structures, edit &FIXED_ATOMS, measure geometry, and manage packs
cp2k-studio structure info water.inp
cp2k-studio structure convert crystal.cif crystal.inp --template cell_opt
cp2k-studio structure fix water.inp --atoms 1,2 --components XYZ -i
cp2k-studio structure measure water.inp --atoms 2,1,3
cp2k-studio packs list

# Evaluate MOLDEN orbitals, export CUBE grids, and render 3D PNG/PDF headlessly
cp2k-studio volumetric info orbitals.molden
cp2k-studio volumetric eval orbitals.molden --mo homo --quality fine -o homo.cube
cp2k-studio render orbitals.molden -o homo.png --mo homo --width 1600 --height 1200 --axes --overlay
```

---

## Running Tests

```bash
pytest -v
```

All unit and headless PySide6 GUI integration tests run cleanly in offscreen mode (`QT_QPA_PLATFORM=offscreen`).

---

## Project Structure

```text
CP2K_Studio/
├── src/cp2k_studio/
│   ├── core/               # Pure-Python domain layer (strict acyclic DAG, <= 400 lines/file, zero Qt)
│   │   ├── i18n/           # Localization manager & built-in English defaults
│   │   ├── color_packs/    # Extensible CPK atom color pack manager
│   │   ├── inp/            # Pure-stdlib CP2K AST parser, preprocessor, lossless editor & CP2K 2026 validator
│   │   ├── structure/      # Atomic structure models, format readers, PBC topology & CP2K AST sync
│   │   ├── schema/         # CP2K 2026 parameter registry, basis/potential suggestions & abbreviations
│   │   ├── volumetric/     # Native MOLDEN orbital evaluator, CUBE reader/writer & VTK isosurface extractor
│   │   ├── templates/      # Multiwfn-style predefined modes, precision tiers & conflict shield
│   │   ├── io.py           # Unified file detection & structure/CP2K/volumetric I/O dispatcher
│   │   └── document/       # SSOT ProjectState, CommandStack, CP2KEngine & DocumentController
│   ├── cli/                # Modular headless CLI exposing 100% of CP2K Studio features
│   ├── widgets/            # Independent PySide6 feature packages (all files <= 400 lines)
│   │   ├── themes/         # Unified palettes, QSS tokens/views, antialiased font scaling & vector icons
│   │   ├── editor/         # Code editor, syntax highlighter, AST tree, inspector, diagnostics & diff
│   │   ├── options/        # Curated Calculation Setup tabs & full CP2K Schema Browser
│   │   ├── predefined/     # Predefined template/precision dialog, typed editors & PresetsBar
│   │   ├── structure_panel/# Atomic coordinate table, fixed-atom toggles & structure I/O actions
│   │   ├── export_image/   # High-DPI image export dialog & live framing preview
│   │   ├── viewport/       # Hardware OpenGL GLSL / CPU raster 3D structure & isosurface renderer
│   │   └── main_window/    # Top-level application shell assembling feature panels
│   └── resources/          # Bundled SVG/ICO icons and startup template
├── language_packs/         # External i18n language packs (e.g. zh_CN.json)
├── color_packs/            # External atom color pack documentation & drop-in folder
├── docs/                   # Roadmap and design documentation
└── tests/                  # Automated unit, architecture invariant & headless PySide6 GUI tests
```

---

## License

This project is licensed under the [MIT License](LICENSE).
