"""Built-in English UI strings for menus, docks, actions, status bar, dialogs, and structure panel."""

from __future__ import annotations

from typing import Dict

DEFAULT_UI_STRINGS: Dict[str, str] = {
    # Menus
    "menu.file": "File",
    "menu.edit": "Edit",
    "menu.view": "View",
    "menu.render_mode": "Render Mode",
    "menu.color_pack": "Atom Colors",
    "menu.font_scale": "Font Scale",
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
    "action.render_opengl": "GPU OpenGL Shader Acceleration (GLSL)",
    "action.render_software": "Software Compatibility (CPU Raster)",
    "action.render_active": "Active: {adapter}",
    "action.theme_light": "Warm Alabaster Light Theme (Default)",
    "action.theme_dark": "Warm Obsidian Dark Theme",
    "action.font_increase": "Increase Font Size",
    "action.font_decrease": "Decrease Font Size",
    "action.font_reset": "Reset Font Size (100%)",
    "action.font_preset_default": "{pct}% (Default)",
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
    "status.render_gpu": "GPU: {adapter}",
    "status.render_cpu": "Renderer: CPU Software",
    "status.render_tip": "Use View → Render Mode to switch between GPU GLSL shader acceleration and CPU compatibility mode.",
    "status.font_scale_tip": "Click to adjust smooth UI & editor font scale (Ctrl+= / Ctrl+- / Ctrl+Shift+0).",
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
    "msg.font_scale_changed": "Font scale: {pct}%",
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
        '<span style="font-weight: 600;">OpenGL / Qt</span>, and a native lossless '
        '<span style="font-weight: 600;">CP2K AST</span> engine.</p>'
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
}
