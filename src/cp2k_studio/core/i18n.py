"""Internationalization (i18n) and external language-pack extension manager for CP2K Studio.

Design:
- Built-in default language is always English (`en`), with zero non-English text hardcoded in core UI.
- Additional languages are loaded exclusively as external language packs (JSON files or Python
  `cp2k_studio.language_packs` entry-point plugins) from:
    1. Python entry points (`cp2k_studio.language_packs`)
    2. Project / installation-adjacent `language_packs/` directory (and `CP2K_STUDIO_LANG_DIR` env var)
    3. User extension directory (`~/.cp2k_studio/language_packs/`)
    4. Explicit `--lang-pack <file.json>` or in-app "Install Language Pack (.json)..."
- Missing keys or malformed format placeholders in any external pack gracefully fall back to English.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence

BUILTIN_LOCALE = "en"
PACK_SCHEMA_VERSION = 1
ENTRY_POINT_GROUP = "cp2k_studio.language_packs"

# Canonical built-in English UI string table (source of truth & pack template).
DEFAULT_STRINGS: Dict[str, str] = {
    # Menus
    "menu.file": "File",
    "menu.edit": "Edit",
    "menu.view": "View",
    "menu.render_mode": "Render Mode",
    "menu.color_pack": "Atom Colors",
    "menu.language": "Language",
    "menu.help": "Help",
    # Dock titles & clean headers
    "dock.close_tooltip": "Hide this panel (reopen from the View menu)",
    "dock.splitter_tooltip": "Drag to resize · Double-click to reset proportions (1:2:1)",
    "dock.v_splitter_tooltip": "Drag to resize · Double-click to reset height (1/4)",
    "dock.structure.title": "Structure & System",
    "dock.structure.header": "SYSTEM",
    "dock.input.title": "Input Preview & Diagnostics",
    "dock.input.header": "INPUT & DIAGNOSTICS",
    "dock.options.title": "Calculation Setup",
    "dock.options.header": "CALCULATION PARAMETERS",
    # Main tabs
    "tab.input_preview": "Input Preview (.inp)",
    "tab.diagnostics": "Diagnostics",
    "tab.diagnostics_count": "Diagnostics ({errors}E / {warnings}W)",
    "tab.advanced_ast": "Advanced AST",
    "tab.all_parameters": "All Parameters (CP2K)",
    # File actions
    "action.import_structure": "Import Structure (XYZ / PDB / GJF / CIF / SDF / POSCAR / .inp)...",
    "action.export_structure": "Export Structure...",
    "action.export_image": "Export Structure Image (PNG / JPG / BMP / PDF)...",
    "action.open_inp": "Open File (CP2K .inp / Structure)...",
    "action.save_inp": "Save .inp",
    "action.save_inp_as": "Save / Export .inp As...",
    "action.exit": "Exit",
    # Edit actions
    "action.undo": "Undo",
    "action.redo": "Redo",
    "action.format_inp": "Format .inp",
    "action.use_abbreviations": "Auto-Abbreviate CP2K Keywords (# Full Name)",
    "action.preview_expand": "Preview Expanded @SET / @INCLUDE...",
    # View actions
    "action.reset_view": "Reset 3D View",
    "action.toggle_inp": "Show / Hide Input Preview Panel",
    "action.render_auto": "Auto (GPU Accelerated · Intel / AMD / NVIDIA)",
    "action.render_opengl": "GPU OpenGL Hardware (4× MSAA)",
    "action.render_software": "Software Compatibility (CPU Raster)",
    "action.render_active": "Active: {adapter}",
    "action.theme_light": "Warm Alabaster Light Theme (Default)",
    "action.theme_dark": "Warm Obsidian Dark Theme",
    "action.reset_layout": "Reset Window Layout",
    # Language menu actions
    "action.lang_builtin_en": "English (Built-in)",
    "action.lang_install": "Install Language Pack (.json)...",
    "action.lang_export_template": "Export English Pack Template...",
    "action.lang_open_folder": "Open Language Packs Folder",
    "action.lang_reload": "Reload Language Packs",
    "action.lang_none_installed": "No external language packs found",
    # Atom color pack menu actions
    "action.color_builtin_default": "Matte Ceramic (Built-in)",
    "action.color_install": "Install Color Pack (.json)...",
    "action.color_export_template": "Export Color Pack Template...",
    "action.color_open_folder": "Open Color Packs Folder",
    "action.color_reload": "Reload Color Packs",
    "action.color_none_installed": "No external color packs installed (download separately)",
    # Help actions
    "action.about": "About CP2K Studio",
    # Toolbar
    "toolbar.main": "Main Toolbar",
    "toolbar.import": "Import Structure",
    "toolbar.import_tip": "Import XYZ / PDB / GJF / CIF / SDF / POSCAR / CP2K .inp (Ctrl+I)",
    "toolbar.save": "Save / Export .inp",
    "toolbar.save_tip": "Save or export the current CP2K input file (Ctrl+S)",
    "toolbar.reset_view": "Reset View",
    "toolbar.reset_view_tip": "Reset 3D molecular/crystal camera (Ctrl+0)",
    "toolbar.undo": "Undo",
    "toolbar.undo_tip": "Undo last change (Ctrl+Z)",
    "toolbar.redo": "Redo",
    "toolbar.redo_tip": "Redo change (Ctrl+Y)",
    "toolbar.input_preview": "Input Preview",
    "toolbar.input_preview_tip": "Show or hide the right-hand .inp preview panel (Ctrl+`)",
    # Status bar
    "status.ready": "Ready",
    "status.summary": "{name}{dirty}  ·  {natoms} atoms  ·  {errors} errors / {warnings} warnings",
    "status.schema_builtin": "Validation: Built-in CP2K 2026",
    "status.schema_custom": "XML Schema: {filename}",
    # Toasts & Notifications
    "toast.fixed_atoms": "Wrote {count} atom(s) to &FIXED_ATOMS",
    "toast.unfixed_atoms": "Unfixed {removed} atom(s) ({remaining} remaining)",
    "toast.unfixed_all": "Cleared all fixed atoms",
    "toast.imported": "Imported {formula} ({natoms} atoms)",
    "toast.loaded_molden": "Loaded MOLDEN orbitals: {name} ({nmo} MOs)",
    "toast.loaded_cube": "Loaded CUBE isosurface: {name} ({nx}×{ny}×{nz})",
    "toast.saved": "Saved {name}",
    "toast.exported_image": "Exported image {filename} ({w}×{h})",
    "msg.exported_structure": "Exported structure to {filename}",
    "msg.exported_image": "Exported image to {filename} ({w}×{h} px)",
    "msg.saved_to": "Saved to {path}",
    "msg.formatted": "Formatted input cleanly (comments removed, coordinate alignment preserved).",
    "msg.already_formatted": "Input formatting is already clean.",
    "msg.abbreviations_enabled": "Enabled automatic CP2K abbreviations with inline full-name comments.",
    "msg.abbreviations_disabled": "Disabled automatic CP2K abbreviations.",
    "msg.template_applied": "Applied template: {name} (Ctrl+Z to undo).",
    "msg.predefined_applied": "Applied predefined parameters: {name} (Ctrl+Z to undo).",
    "msg.lang_switched": "Switched language to {name} ({code}).",
    "msg.lang_installed": "Installed language pack: {name} ({code}).",
    "msg.lang_reloaded": "Reloaded language packs ({count} external pack(s) available).",
    "msg.lang_template_exported": "Exported language pack template to {filename}.",
    "msg.layout_proportions_reset": "Reset panel proportions to 1:2:1",
    "msg.layout_height_reset": "Reset bottom panel height to default (1/4)",
    "msg.render_mode_switched": "Render mode: {adapter}",
    "msg.color_switched": "Atom color pack switched to {name}.",
    "msg.color_installed": "Installed atom color pack: {name} ({id}).",
    "msg.color_reloaded": "Reloaded atom color packs ({count} external pack(s) available).",
    "msg.color_template_exported": "Exported atom color pack template to {filename}.",
    # Dialog titles & text
    "dialog.param_update_failed": "Parameter Update Failed",
    "dialog.param_delete_failed": "Parameter Delete Failed",
    "dialog.unsaved_title": "Unsaved Changes",
    "dialog.unsaved_body": "\"{name}\" has unsaved changes. Discard them?",
    "dialog.import_structure": "Import Atomic Structure",
    "dialog.filter_structures": (
        "All Supported Structures & Volumetric (*.xyz *.extxyz *.pdb *.ent *.gjf *.com *.cif *.sdf *.mol *.mol2 "
        "*.vasp POSCAR CONTCAR *.xsf *.axsf *.cube *.cub *.molden *.mld *.gro *.gen *.inp *.inc *.restart *.pwi *.pwo *.log *.lmp *.car *.cell);;"
        "Orbitals & Isosurfaces (MOLDEN / CUBE) (*.molden *.molden.input *.mld *.cube *.cub);;"
        "Molecular (XYZ / PDB / GJF / SDF / MOL / MOL2) (*.xyz *.extxyz *.pdb *.ent *.gjf *.com *.sdf *.mol *.mol2);;"
        "Crystal (CIF / POSCAR / XSF / CUBE) (*.cif *.vasp POSCAR CONTCAR *.xsf *.axsf *.cube *.cub *.cell *.car);;"
        "CP2K Input (*.inp *.inc *.restart);;"
        "All Files (*)"
    ),
    "dialog.volumetric_failed": "Failed to Load MOLDEN / CUBE File",
    "dialog.import_failed": "Structure Import Failed",
    "dialog.non_periodic_title": "No Periodic Cell Detected",
    "dialog.non_periodic_body": (
        '"{name}" ({formula}, {natoms} atoms) has no periodic cell information.\n\n'
        "Add a cubic cell of {box:.3f} × {box:.3f} × {box:.3f} Å (max span + 5 Å), "
        "center the molecule inside, and set PBC to NONE?"
    ),
    "dialog.export_structure": "Export Atomic Structure",
    "dialog.filter_export_structures": "CIF (*.cif);;XYZ (*.xyz);;VASP POSCAR (*.vasp);;PDB (*.pdb);;All Files (*)",
    "dialog.export_failed": "Structure Export Failed",
    "dialog.export_image_save_title": "Save Structure Image",
    "dialog.export_image_failed": "Image Export Failed",
    "dialog.open_inp": "Open CP2K Input or Structure File",
    "dialog.filter_open_inp": (
        "All Supported Files (*.inp *.inc *.restart *.xyz *.extxyz *.pdb *.ent *.gjf *.com *.cif *.sdf *.mol *.mol2 "
        "*.vasp POSCAR CONTCAR *.xsf *.cube *.cub *.molden *.mld *.gro *.gen);;"
        "CP2K Input (*.inp *.inc *.restart);;"
        "Orbitals & Isosurfaces (MOLDEN / CUBE) (*.molden *.molden.input *.mld *.cube *.cub);;"
        "Structure Files (*.xyz *.extxyz *.pdb *.ent *.gjf *.com *.cif *.sdf *.mol *.mol2 *.vasp POSCAR CONTCAR *.xsf *.cube *.cub *.gro *.gen);;"
        "All Files (*)"
    ),
    "dialog.open_failed": "Open Failed",
    "dialog.save_inp": "Save CP2K Input File",
    "dialog.filter_save_inp": "CP2K Input (*.inp);;All Files (*)",
    "dialog.save_failed": "Save Failed",
    "dialog.expand_title": "Preview Preprocessor Expansion (@SET / @INCLUDE / @IF)",
    "dialog.expand_summary": "Expanded {vars} variable(s) and {includes} included file(s); {diags} preprocessor diagnostic(s).",
    "dialog.install_lang_title": "Install External Language Pack",
    "dialog.filter_lang_pack": "CP2K Studio Language Pack (*.json);;All Files (*)",
    "dialog.install_lang_failed": "Language Pack Install Failed",
    "dialog.export_lang_title": "Export English Language Pack Template",
    "dialog.install_color_title": "Install External Atom Color Pack",
    "dialog.filter_color_pack": "CP2K Studio Color Pack (*.json);;All Files (*)",
    "dialog.install_color_failed": "Color Pack Install Failed",
    "dialog.export_color_title": "Export Atom Color Pack Template",
    "dialog.about_title": "About CP2K Studio",
    "dialog.about_body": (
        "<p>Structure-first graphical desktop workbench for CP2K: matte 3D molecular and crystal "
        "visualization, visual calculation setup, and lossless input generation.</p>"
        '<p>Built with <span style="font-weight: 600;">PySide6</span>, '
        '<span style="font-weight: 600;">ASE</span>, '
        '<span style="font-weight: 600;">OpenGL / Qt</span>, and the zero-dependency '
        '<span style="font-weight: 600;">cp2k-tools</span> engine.</p>'
    ),
    # Structure Panel
    "structure.import_btn": "Import...",
    "structure.import_tip": "Import CIF / POSCAR / XYZ / EXTXYZ / PDB",
    "structure.export_btn": "Export...",
    "structure.export_tip": "Export current atomic structure via ASE",
    "structure.empty_source": "Empty",
    "structure.atoms_count": "{count} atoms",
    "structure.atoms_count_fixed": "{count} atoms ({fixed} fixed)",
    "structure.row.formula": "Formula",
    "structure.row.atoms": "Atoms",
    "structure.row.pbc": "Periodicity",
    "structure.row.abc": "a, b, c (Å)",
    "structure.row.angles": "α, β, γ (°)",
    "structure.row.volume": "Volume",
    "structure.row.species": "Species",
    "structure.row.source": "Source",
    "structure.list_header": "Atom Coordinates (Å) · click or Ctrl-click to sync",
    "structure.col.index": "No.",
    "structure.col.element": "Elem",
    "structure.col.x": "X",
    "structure.col.y": "Y",
    "structure.col.z": "Z",
    "structure.col.fixed": "Fix?",
    "structure.col.charge": "Charge",
    "structure.fixed_mark": "●",
    "structure.fixed_tooltip": "Fixed in &FIXED_ATOMS",
    # 3D Viewport
    "viewport.empty_canvas": (
        "No atomic structure loaded\n"
        'Click "Import Structure" (CIF / POSCAR / XYZ / PDB) or open a CP2K .inp file'
    ),
    "viewport.model.ball_stick": "Matte Ball & Stick",
    "viewport.model.space_fill": "Space-Filling",
    "viewport.model.stick": "Stick Model",
    "viewport.model.wireframe": "Wireframe",
    "viewport.pill.ball_stick": "Ball-Stick",
    "viewport.pill.space_fill": "CPK",
    "viewport.pill.stick": "Stick",
    "viewport.pill.wireframe": "Wire",
    "viewport.overlay.geometry": "Geometry  /  Å   ·   {model}",
    "viewport.overlay.non_periodic": "Non-periodic system (isolated molecule)",
    "viewport.overlay.selected_names": "Selected  {names}",
    "viewport.overlay.selected_count": "Selected {count} atoms",
    "viewport.check.cell": "Cell",
    "viewport.check.labels": "Labels",
    "viewport.check.whole_bonds": "Complete",
    "viewport.tip.whole_bonds": "Keep molecules, rings, and periodic boundary bonds intact (display only; .inp coordinates stay unchanged)",
    "viewport.label.supercell": "Supercell",
    "viewport.tip.repeat_a": "Repeat display along lattice vector a",
    "viewport.tip.repeat_b": "Repeat display along lattice vector b",
    "viewport.tip.repeat_c": "Repeat display along lattice vector c",
    "viewport.btn.fix_selected": "Fix Selected",
    "viewport.tip.fix_selected": "Write selected atoms to &MOTION/&CONSTRAINT/&FIXED_ATOMS",
    "viewport.btn.unfix_selected": "Unfix",
    "viewport.tip.unfix_selected": "Remove selected atoms from &MOTION/&CONSTRAINT/&FIXED_ATOMS",
    "viewport.btn.clear_sel": "Clear",
    "viewport.btn.export_image": "Export Image",
    "viewport.tip.export_image": "Export current 3D structure view as PNG / JPG / BMP / PDF (Ctrl+Shift+E)",
    "viewport.label.rotate": "Rotate",
    "viewport.tip.rotate_angle": "Rotation step angle in degrees (0.1° – 360°)",
    "viewport.btn.rot_left": "← Left",
    "viewport.tip.rot_left": "Rotate left by the configured angle (around vertical axis)",
    "viewport.btn.rot_right": "→ Right",
    "viewport.tip.rot_right": "Rotate right by the configured angle (around vertical axis)",
    "viewport.btn.rot_up": "↑ Up",
    "viewport.tip.rot_up": "Rotate up by the configured angle (around horizontal axis)",
    "viewport.btn.rot_down": "↓ Down",
    "viewport.tip.rot_down": "Rotate down by the configured angle (around horizontal axis)",
    "viewport.btn.rot_front": "↺ Front",
    "viewport.tip.rot_front": "Rotate front / counter-clockwise by the configured angle (around viewing axis +Z)",
    "viewport.btn.rot_back": "↻ Back",
    "viewport.tip.rot_back": "Rotate back / clockwise by the configured angle (around viewing axis -Z)",
    "viewport.iso.badge_molden": "Orbital · {name}",
    "viewport.iso.badge_cube": "Cube · {name}",
    "viewport.iso.show": "Show",
    "viewport.iso.isovalue": "Iso",
    "viewport.iso.dual": "± Lobes",
    "viewport.iso.dual_tip": "Display both positive (+) and negative (-) isosurface lobes",
    "viewport.iso.style": "Style",
    "viewport.iso.style_translucent": "Translucent",
    "viewport.iso.style_solid": "Solid",
    "viewport.iso.style_wireframe": "Wireframe",
    "viewport.iso.opacity": "Opacity",
    "viewport.iso.grid": "Grid",
    "viewport.iso.grid_fast": "Fast",
    "viewport.iso.grid_medium": "Medium",
    "viewport.iso.grid_fine": "Fine",
    "viewport.iso.grid_ultra": "Ultra",
    "viewport.iso.prev_mo": "Previous orbital",
    "viewport.iso.next_mo": "Next orbital",
    "viewport.iso.clear": "Clear orbital / isosurface overlay",
    "viewport.empty_subtitle": "Empty system  /  Import CIF / POSCAR / XYZ / PDB or open a .inp file",
    "viewport.waiting_structure": "Waiting for structure",
    "viewport.subtitle": "{formula}  ·  {natoms} atoms  ·  Units Å{fixed_note}",
    "viewport.subtitle_fixed": "  ·  {fixed} fixed",
    "viewport.hud.default": "Drag rotate · Right-drag pan · Alt+drag rotate/move molecule · Scroll zoom · Click to measure",
    "viewport.hud.atom": "Atom #{idx} {symbol}   ({x:.4f}, {y:.4f}, {z:.4f}) Å{fix_tag}",
    "viewport.hud.fixed_tag": " [Fixed]",
    "viewport.hud.bond": "Bond  #{i}({si}) – #{j}({sj})  =  {d:.4f} Å",
    "viewport.hud.angle": "Angle  #{i}({si}) – #{j}({sj}) – #{k}({sk})  =  {ang:.2f}°",
    "viewport.hud.dihedral": "Dihedral  #{i}–#{j}–#{k}–#{l}  =  {dih:.2f}°",
    "viewport.hud.multi": '{count} atoms selected  ·  Click "Fix Selected" to write &FIXED_ATOMS',
    # Calculation Options Panel
    "options.tab.task_dft": "Task & DFT",
    "options.tab.scf_grid": "Grid & SCF",
    "options.tab.motion": "Motion & Fix",
    "options.tab.kinds": "Basis & Potential",
    "options.sec.task": "Task & Global",
    "options.sec.xc": "Functional & Dispersion",
    "options.sec.spin": "Charge & Spin",
    "options.sec.grid": "Multigrid & k-Points (&MGRID / &KPOINTS)",
    "options.sec.scf": "SCF Convergence (&SCF)",
    "options.sec.solver": "Solver Parameters",
    "options.sec.opt": "Geometry / Cell Optimization",
    "options.sec.md": "Molecular Dynamics (&MD)",
    "options.sec.fixed": "Fixed Atoms (&FIXED_ATOMS)",
    "options.sec.kinds": "Basis & Potential Files (&DFT)",
    "options.lbl.project": "Project Name",
    "options.lbl.run_type": "Run Type",
    "options.lbl.print_level": "Print Level",
    "options.lbl.stress": "Stress Tensor",
    "options.lbl.xc": "XC Functional",
    "options.lbl.vdw": "vdW Dispersion",
    "options.lbl.poisson_solver": "Poisson Solver",
    "options.lbl.poisson_periodic": "Poisson PBC",
    "options.lbl.qs_method": "QS Method",
    "options.lbl.charge": "Net Charge",
    "options.lbl.mult": "Multiplicity",
    "options.chk.uks": "Spin Polarized (UKS)",
    "options.lbl.cutoff": "CUTOFF",
    "options.lbl.rel_cutoff": "REL_CUTOFF",
    "options.lbl.ngrids": "NGRIDS",
    "options.lbl.eps_default": "QS EPS_DEFAULT",
    "options.lbl.kpoint_scheme": "k-Point Scheme",
    "options.lbl.kpoint_mesh": "k-Point Mesh",
    "options.kpoint.gamma_only": "Gamma-only (None)",
    "options.lbl.solver_mode": "Solver Mode",
    "options.solver.ot": "OT (Orbital Transform)",
    "options.solver.diag": "Diagonalization (DIIS / Smear)",
    "options.lbl.eps_scf": "EPS_SCF",
    "options.lbl.max_scf": "MAX_SCF",
    "options.lbl.scf_guess": "SCF Guess",
    "options.lbl.ot_min": "OT Minimizer",
    "options.lbl.ot_precond": "Preconditioner",
    "options.lbl.ot_linesearch": "Line Search",
    "options.lbl.outer_scf": "Outer SCF Steps",
    "options.lbl.diag_algo": "Diag Algorithm",
    "options.lbl.added_mos": "ADDED_MOS",
    "options.chk.smear": "Electronic Smearing (&SMEAR)",
    "options.lbl.smear_method": "Smear Method",
    "options.lbl.smear_temp": "Electronic Temp",
    "options.lbl.mixing": "Density Mixing",
    "options.lbl.mixing_alpha": "Mixing Alpha",
    "options.lbl.optimizer": "Optimizer",
    "options.lbl.cell_opt_type": "Cell Opt Type",
    "options.lbl.max_iter": "Max Steps",
    "options.lbl.max_force": "Max Force",
    "options.chk.keep_angles": "Keep Cell Angles (KEEP_ANGLES)",
    "options.chk.keep_sym": "Keep Symmetry (KEEP_SYMMETRY)",
    "options.lbl.ensemble": "Ensemble",
    "options.lbl.md_steps": "Total Steps",
    "options.lbl.md_dt": "Timestep",
    "options.lbl.md_temp": "Temperature",
    "options.lbl.thermostat": "Thermostat",
    "options.fixed.none": "No atoms currently fixed",
    "options.fixed.list": "LIST: {fixed_str} ({count} atoms)",
    "options.lbl.axes": "Axes",
    "options.btn.fix_selection": "Fix 3D Selection",
    "options.btn.unfix_selection": "Unfix",
    "options.btn.clear": "Clear",
    "options.lbl.basis_file": "Basis Library",
    "options.lbl.pot_file": "Potential Library",
    "options.kinds.hint": "Select basis set and pseudopotential from dropdowns on the right, or adjust numeric initial magnetization.",
    "options.kinds.col.species": "Species",
    "options.kinds.col.basis": "BASIS_SET",
    "options.kinds.col.potential": "POTENTIAL",
    "options.kinds.col.mag": "Mag",
    "options.default_hint_idle": "Hover or focus any parameter to view its official CP2K manual default value & description.",
    "options.default_hint_fmt": "CP2K Default ({path}): {default}",
    # Presets Bar & Predefined Parameters Dialog
    "presets.mode_tip": "Select a Calculation Mode template (Energy, Geo Opt, Cell Opt, TDDFPT, CI-NEB, BSSE, AIMD, Frequency, PDOS)",
    "presets.precision_tip": "Select a Precision preset (Fast, Standard, Accurate, Ultra)",
    "presets.predefined": "Predefined",
    "presets.predefined_tip": "Open Predefined template details to edit, save, or restore factory defaults for Calculation Modes & Precision Presets",
    "presets.apply": "Apply",
    "presets.apply_tip": "Apply the selected Calculation Mode and Precision Preset (preserves current Structure, Basis Sets, and Cell)",
    "predefined.title": "Predefined Template & Precision Settings",
    "predefined.tab.mode": "Calculation Mode",
    "predefined.tab.precision": "Precision Preset",
    "predefined.mode_label": "Mode",
    "predefined.precision_label": "Precision",
    "predefined.badge_custom": "Custom",
    "predefined.search_placeholder": "Filter sections or keywords (e.g. CUTOFF, EPS_SCF, GEO_OPT)...",
    "predefined.excluded_note": "Structure (&COORD), Basis Sets (&KIND), and Unit Cell (&CELL) are hidden here and preserved automatically. Grid/SCF convergence parameters are configured in the Precision Preset tab.",
    "predefined.precision_note": "Precision presets control multigrid cutoff, QS accuracy, SCF convergence, and geometry/cell optimization thresholds across all calculation modes.",
    "predefined.col.param": "Section / Keyword",
    "predefined.col.value": "Preset Value",
    "predefined.col.default": "CP2K Default",
    "predefined.param_count": "{count} predefined parameters",
    "predefined.btn.save": "Save Template",
    "predefined.tip.save": "Save current edits to overwrite this template/precision preset permanently",
    "predefined.btn.save_apply": "Save & Apply",
    "predefined.btn.factory_reset": "Restore Factory Defaults",
    "predefined.tip.factory_reset": "Clear all saved template & precision modifications and restore initial built-in defaults",
    "predefined.factory_confirm_title": "Restore Factory Defaults",
    "predefined.factory_confirm_body": "Reset all Calculation Mode templates and Precision presets back to their original built-in factory settings?\n\nAll saved custom template edits will be cleared.",
    "predefined.msg_saved": "Saved & overwritten template: {name}",
    "predefined.msg_factory_restored": "Restored all templates & precision presets to factory defaults.",
    # Diagnostics Panel
    "diagnostics.summary": "{errors} error(s), {warnings} warning(s), {infos} info",
    "diagnostics.filter_label": "Filter:",
    "diagnostics.filter.all": "All",
    "diagnostics.filter.errors": "Errors only",
    "diagnostics.filter.warnings_errors": "Warnings & Errors",
    "diagnostics.col.severity": "Severity",
    "diagnostics.col.code": "Code",
    "diagnostics.col.line": "Line",
    "diagnostics.col.message": "Message",
    # AST Tree
    "ast.search_placeholder": "Filter sections / keywords...",
    "ast.col.node": "Node",
    "ast.col.info": "Info",
    "ast.col.line": "Ln",
    "ast.items_count": "{count} items",
    "ast.preserved_tag": " [preserved]",
    # Section Inspector
    "inspector.no_selection": "No section selected",
    "inspector.goto_line": "Go to Line",
    "inspector.hint_default": "Select a section in the AST tree to inspect or edit its parameters.",
    "inspector.hint_preserved": (
        "Tabular section (&{name}) is alignment-protected. "
        "Edit coordinates/cell directly in the code editor (or in the 3D Viewport)."
    ),
    "inspector.hint_editable": "Lines {start}-{end}  |  Pick options or adjust numeric values directly; CP2K manual defaults shown.",
    "inspector.col.keyword": "Keyword",
    "inspector.col.value": "Value",
    "inspector.col.default": "CP2K Default",
    "inspector.col.line": "Line",
    "inspector.default_hint_fmt": "CP2K Default ({key}): {default}",
    "inspector.default_unknown": "Custom or uncatalogued CP2K keyword (check cp2k_input.xml for schema details).",
    "inspector.key_placeholder": "KEYWORD (e.g. CUTOFF)",
    "inspector.val_placeholder": "Value (e.g. 500)",
    "inspector.btn.set": "Set",
    "inspector.btn.delete": "Delete",
    # Diff Dialog
    "diff.no_changes": "(No textual changes)",
    "diff.btn.close": "Close",
    "diff.btn.cancel": "Cancel",
    "diff.btn.apply": "Apply Changes",
    # Export Image Dialog
    "export_img.title": "Export Structure Image",
    "export_img.preview_title": "Framing & White Margin Preview",
    "export_img.lbl.format": "Format",
    "export_img.lbl.scale": "Scale",
    "export_img.tip.scale": "Resolution multiplier (0.5× – 8.0×); higher scale produces higher resolution",
    "export_img.lbl.size_mode": "Size Mode",
    "export_img.mode.viewport": "Current Viewport Aspect",
    "export_img.mode.aspect": "Custom Aspect Ratio (White Margin)",
    "export_img.mode.resolution": "Custom Resolution (White Margin)",
    "export_img.lbl.aspect": "Aspect Ratio",
    "export_img.aspect.custom": "Custom",
    "export_img.lbl.resolution": "Resolution (px)",
    "export_img.lbl.background": "Background",
    "export_img.bg.white": "Pure White (#FFFFFF)",
    "export_img.bg.theme": "Current Theme (White Margin)",
    "export_img.bg.transparent": "Transparent (PNG / PDF)",
    "export_img.chk.transparent": "Transparent (PNG / PDF)",
    "export_img.tip.transparent": "Export with transparent background (supported for PNG and vector PDF; unavailable for JPG / BMP)",
    "export_img.lbl.overlays": "Options",
    "export_img.chk.cell": "Include Unit Cell",
    "export_img.tip.cell": "Show or hide the unit cell box in the exported image only (does not change the live 3D view)",
    "export_img.chk.axes": "Include XYZ Axes",
    "export_img.chk.overlay": "Include Geometry Info",
    "export_img.margin_note": "Extra width or height from custom aspect ratio / resolution expands as clean white margins without altering the molecular structure.",
    "export_img.summary_fmt": "{w} × {h} px  ·  Scale {scale:.2g}×  ·  Margin +{mx} px L/R, +{my} px T/B",
    "export_img.btn.reset_res": "Reset",
    "export_img.btn.export": "Export Image...",
    "export_img.btn.cancel": "Cancel",
    # Schema Browser (All CP2K Parameters)
    "schema_browser.search_placeholder": "Filter CP2K sections or keywords (e.g. BAND, BSSE, SMEAR, CUTOFF)...",
    "schema_browser.modified_only": "Modified Only",
    "schema_browser.expand_all": "Expand All",
    "schema_browser.collapse_all": "Collapse All",
    "schema_browser.col.param": "CP2K Section / Parameter",
    "schema_browser.col.value": "Value",
    "schema_browser.col.default": "CP2K Default",
    "schema_browser.col.status": "Status",
    "schema_browser.status.default": "Default",
    "schema_browser.status.modified": "Modified",
    "schema_browser.sec_default": "{total} defaults",
    "schema_browser.sec_modified": "{mod} modified / {total}",
    "schema_browser.counts": "{mod} modified · {total} params",
    "schema_browser.tip.reset": "Reset to CP2K default (removes from .inp)",
    "schema_browser.hint_idle": "Expand any CP2K section to adjust default/unset parameters. Modified values appear in .inp; default values stay hidden.",
    "schema_browser.hint_section": "Section &{path} — expand to browse and fine-tune official CP2K parameters.",
}


@dataclass(frozen=True)
class LanguagePack:
    """Metadata and translation mapping for a built-in or external language pack."""

    code: str
    name: str
    english_name: str
    strings: Mapping[str, str]
    version: str = "1.0.0"
    author: str = ""
    is_cjk: bool = False
    source_path: Optional[Path] = None
    builtin: bool = False

    @property
    def display_label(self) -> str:
        if self.builtin:
            return f"{self.name} (Built-in)"
        return f"{self.name} ({self.code})"


def _default_pack() -> LanguagePack:
    return LanguagePack(
        code=BUILTIN_LOCALE,
        name="English",
        english_name="English",
        strings=dict(DEFAULT_STRINGS),
        version="1.0.0",
        author="CP2K Studio",
        is_cjk=False,
        source_path=None,
        builtin=True,
    )


def _infer_is_cjk(code: str, strings: Mapping[str, str]) -> bool:
    norm = code.lower().replace("-", "_")
    if norm.startswith(("zh", "ja", "ko")):
        return True
    sample = "".join(list(strings.values())[:25])
    return any("\u3000" <= ch <= "\u9fff" or "\uac00" <= ch <= "\ud7af" for ch in sample)


def load_language_pack_file(path: Path | str) -> LanguagePack:
    """Parse and validate an external JSON language pack file."""
    target = Path(path)
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Language pack must be a JSON object: {target}")
    return load_language_pack_dict(raw, source_path=target)


def load_language_pack_dict(data: Mapping[str, Any], *, source_path: Optional[Path] = None) -> LanguagePack:
    """Validate and construct a LanguagePack from a parsed JSON dict."""
    code = str(data.get("code", "")).strip()
    if not code:
        raise ValueError("Language pack is missing required non-empty field 'code'.")
    if code.lower() == BUILTIN_LOCALE:
        raise ValueError("External language packs cannot override built-in locale code 'en'.")

    name = str(data.get("name") or code).strip()
    english_name = str(data.get("english_name") or name).strip()
    version = str(data.get("version") or "1.0.0").strip()
    author = str(data.get("author") or "").strip()

    raw_strings = data.get("strings")
    if not isinstance(raw_strings, Mapping):
        raise ValueError("Language pack is missing required object field 'strings'.")
    strings = {str(k): str(v) for k, v in raw_strings.items() if isinstance(k, str) and v is not None}

    is_cjk = bool(data["is_cjk"]) if "is_cjk" in data else _infer_is_cjk(code, strings)
    return LanguagePack(
        code=code,
        name=name,
        english_name=english_name,
        strings=strings,
        version=version,
        author=author,
        is_cjk=is_cjk,
        source_path=source_path,
        builtin=False,
    )


def default_user_packs_dir() -> Path:
    """Return the user-writable external language packs folder."""
    return Path.home() / ".cp2k_studio" / "language_packs"


def default_search_dirs() -> List[Path]:
    """Return ordered directories scanned for external language packs."""
    dirs: List[Path] = []
    # 1. Bundled frozen-app directory (PyInstaller _MEIPASS & executable-adjacent folder)
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            dirs.append(Path(meipass) / "language_packs")
        dirs.append(Path(sys.executable).resolve().parent / "language_packs")
    # 2. Adjacent repository / distribution `language_packs/` folder
    resolved = Path(__file__).resolve()
    if len(resolved.parents) > 3:
        dirs.append(resolved.parents[3] / "language_packs")
    # 3. Optional environment variable override (supports os.pathsep-separated paths)
    env_dirs = os.environ.get("CP2K_STUDIO_LANG_DIR", "").strip()
    if env_dirs:
        for part in env_dirs.split(os.pathsep):
            if part.strip():
                dirs.append(Path(part.strip()))
    # 3. User-level extension directory (highest priority)
    dirs.append(default_user_packs_dir())

    # Deduplicate preserving order
    seen: set[Path] = set()
    unique: List[Path] = []
    for d in dirs:
        try:
            key = d.resolve()
        except OSError:
            key = d
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


class LanguageManager:
    """Manages built-in English plus dynamically discovered external language packs."""

    def __init__(
        self,
        *,
        search_dirs: Optional[Sequence[Path | str]] = None,
        user_packs_dir: Optional[Path | str] = None,
        enable_entry_points: bool = True,
    ) -> None:
        self._custom_search_dirs: Optional[List[Path]] = (
            [Path(p) for p in search_dirs] if search_dirs is not None else None
        )
        self._user_packs_dir = Path(user_packs_dir) if user_packs_dir is not None else default_user_packs_dir()
        self._enable_entry_points = enable_entry_points
        self._packs: Dict[str, LanguagePack] = {BUILTIN_LOCALE: _default_pack()}
        self._current_code: str = BUILTIN_LOCALE
        self._listeners: List[Callable[[str], None]] = []
        self._load_errors: List[str] = []
        self.discover_packs()

    @property
    def user_packs_dir(self) -> Path:
        return self._user_packs_dir

    @property
    def current_code(self) -> str:
        return self._current_code

    @property
    def current_pack(self) -> LanguagePack:
        return self._packs.get(self._current_code, self._packs[BUILTIN_LOCALE])

    @property
    def is_cjk(self) -> bool:
        return self.current_pack.is_cjk

    @property
    def load_errors(self) -> List[str]:
        return list(self._load_errors)

    def add_listener(self, callback: Callable[[str], None]) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[str], None]) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def list_packs(self) -> List[LanguagePack]:
        """Return built-in English first, followed by external packs sorted by code."""
        builtin = self._packs[BUILTIN_LOCALE]
        externals = sorted(
            (p for code, p in self._packs.items() if code != BUILTIN_LOCALE),
            key=lambda p: p.code.lower(),
        )
        return [builtin, *externals]

    def list_external_packs(self) -> List[LanguagePack]:
        return [p for p in self.list_packs() if not p.builtin]

    def get_pack(self, code: str) -> Optional[LanguagePack]:
        if code in self._packs:
            return self._packs[code]
        norm = code.lower().replace("-", "_")
        for k, pack in self._packs.items():
            if k.lower().replace("-", "_") == norm:
                return pack
        return None

    def discover_packs(self) -> List[LanguagePack]:
        """Scan entry points and external directories for language packs."""
        packs: Dict[str, LanguagePack] = {BUILTIN_LOCALE: _default_pack()}
        errors: List[str] = []

        if self._enable_entry_points:
            for pack, err in self._discover_entry_points():
                if pack is not None:
                    packs[pack.code] = pack
                if err:
                    errors.append(err)

        dirs = (
            list(self._custom_search_dirs)
            if self._custom_search_dirs is not None
            else default_search_dirs()
        )
        if self._user_packs_dir not in dirs:
            dirs.append(self._user_packs_dir)

        for folder in dirs:
            try:
                if not folder.is_dir():
                    continue
                pack_files = list(self._iter_pack_files(folder))
            except OSError:
                continue
            for json_file in pack_files:
                try:
                    pack = load_language_pack_file(json_file)
                    packs[pack.code] = pack
                except Exception as exc:
                    errors.append(f"{json_file}: {exc}")

        self._packs = packs
        self._load_errors = errors
        if self.get_pack(self._current_code) is None:
            self._current_code = BUILTIN_LOCALE
        return self.list_packs()

    @staticmethod
    def _iter_pack_files(folder: Path) -> Iterable[Path]:
        """Yield top-level *.json packs and <subdir>/pack.json packs in deterministic order."""
        candidates: List[Path] = []
        for entry in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_file() and entry.suffix.lower() == ".json":
                if entry.name.lower().endswith("template.json"):
                    continue
                candidates.append(entry)
            elif entry.is_dir():
                manifest = entry / "pack.json"
                if manifest.is_file():
                    candidates.append(manifest)
        return candidates

    def _discover_entry_points(self) -> List[tuple[Optional[LanguagePack], Optional[str]]]:
        found: List[tuple[Optional[LanguagePack], Optional[str]]] = []
        try:
            eps = metadata.entry_points(group=ENTRY_POINT_GROUP)
        except Exception:
            return found

        for ep in eps:
            try:
                provider = ep.load()
                payload = provider() if callable(provider) else provider
                if isinstance(payload, LanguagePack):
                    found.append((payload, None))
                elif isinstance(payload, (str, Path)):
                    p = Path(payload)
                    if p.is_dir():
                        for jf in self._iter_pack_files(p):
                            found.append((load_language_pack_file(jf), None))
                    else:
                        found.append((load_language_pack_file(p), None))
                elif isinstance(payload, Mapping):
                    found.append((load_language_pack_dict(payload), None))
            except Exception as exc:
                found.append((None, f"entry_point {ep.name}: {exc}"))
        return found

    def load_external_file(self, path: Path | str, *, activate: bool = False) -> LanguagePack:
        """Load a standalone external pack file into memory (e.g. via --lang-pack)."""
        pack = load_language_pack_file(path)
        self._packs[pack.code] = pack
        if activate:
            self.set_language(pack.code)
        return pack

    def install_pack_file(self, source_file: Path | str, *, activate: bool = True) -> LanguagePack:
        """Validate and copy an external JSON language pack into the user packs folder."""
        src = Path(source_file)
        pack = load_language_pack_file(src)
        self._user_packs_dir.mkdir(parents=True, exist_ok=True)
        safe_code = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in pack.code)
        dest = self._user_packs_dir / f"{safe_code}.json"
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        installed = load_language_pack_file(dest)
        self._packs[installed.code] = installed
        if activate:
            self.set_language(installed.code)
        return installed

    def export_template(self, destination: Path | str) -> Path:
        """Write an up-to-date English reference template JSON for authoring new packs."""
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": PACK_SCHEMA_VERSION,
            "code": "xx_YY",
            "name": "Your Language Name",
            "english_name": "Your Language (English)",
            "version": "1.0.0",
            "author": "",
            "is_cjk": False,
            "strings": dict(DEFAULT_STRINGS),
        }
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return dest

    def set_language(self, code: str) -> bool:
        """Switch active language by locale code. Returns True if found and applied."""
        pack = self.get_pack(code)
        if pack is None:
            return False
        changed = pack.code != self._current_code
        self._current_code = pack.code
        if changed:
            for cb in list(self._listeners):
                cb(self._current_code)
        return True

    def translate(self, key: str, default: Optional[str] = None, /, **kwargs: Any) -> str:
        """Translate a key using active pack with English fallback and safe formatting."""
        fallback = DEFAULT_STRINGS.get(key, default if default is not None else key)
        template = self.current_pack.strings.get(key, fallback)
        if not kwargs:
            return template
        try:
            return template.format(**kwargs)
        except Exception:
            try:
                return fallback.format(**kwargs)
            except Exception:
                return fallback


_GLOBAL_MANAGER: Optional[LanguageManager] = None


def get_language_manager() -> LanguageManager:
    global _GLOBAL_MANAGER
    if _GLOBAL_MANAGER is None:
        _GLOBAL_MANAGER = LanguageManager()
    return _GLOBAL_MANAGER


def set_language_manager(manager: LanguageManager) -> None:
    global _GLOBAL_MANAGER
    _GLOBAL_MANAGER = manager


def tr(key: str, default: Optional[str] = None, /, **kwargs: Any) -> str:
    """Module-level shorthand for translating UI strings through the active LanguageManager."""
    return get_language_manager().translate(key, default, **kwargs)
