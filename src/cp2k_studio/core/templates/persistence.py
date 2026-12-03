"""User override persistence (~/.cp2k_studio/predefined_templates.json) and precision application."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from cp2k_studio.core.inp import Document, delete_param, set_param

from .catalog import (
    DEFAULT_PRECISION_ID,
    TEMPLATE_STORE_SCHEMA_VERSION,
    _PRECISION_BY_ID,
    _TEMPLATE_BY_ID,
    get_precision_preset,
)

_USER_TEMPLATES_PATH_OVERRIDE: Optional[Path] = None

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
