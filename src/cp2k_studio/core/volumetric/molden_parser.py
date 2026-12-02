"""MOLDEN wavefunction file parser ([Atoms], [GTO], [MO], Cartesian/Spherical)."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from cp2k_studio.core.structure_bridge import BOHR_TO_ANGSTROM, StructureData
from .models import (
    GTOShell,
    MoldenDataset,
    MoldenMO,
    PathLike,
    _atomic_number_to_symbol,
    _parse_fortran_float,
)

def _double_factorial(n: int) -> int:
    if n <= 1:
        return 1
    out = 1
    k = n
    while k > 1:
        out *= k
        k -= 2
    return out


def _cart_gto_norm(alpha: float, lx: int, ly: int, lz: int) -> float:
    """Exact normalization factor for primitive Cartesian GTO x^lx y^ly z^lz exp(-alpha r^2)."""
    L = lx + ly + lz
    pref = (2.0 * alpha / math.pi) ** 0.75
    num = (4.0 * alpha) ** (0.5 * L)
    den = math.sqrt(
        _double_factorial(2 * lx - 1)
        * _double_factorial(2 * ly - 1)
        * _double_factorial(2 * lz - 1)
    )
    return pref * num / den


def _radial_shell_norm(alpha: float, L: int) -> float:
    """Radial normalization factor for spherical harmonic GTO r^L Y_Lm exp(-alpha r^2)."""
    return ((2.0 * alpha / math.pi) ** 0.75) * ((4.0 * alpha) ** (0.5 * L)) / math.sqrt(_double_factorial(2 * L - 1))


def _shell_ao_count(shell_type: str, spherical_d: bool, spherical_f: bool, spherical_g: bool) -> int:
    st = shell_type.lower()
    if st == "s":
        return 1
    if st == "p":
        return 3
    if st == "d":
        return 5 if spherical_d else 6
    if st == "f":
        return 7 if spherical_f else 10
    if st == "g":
        return 9 if spherical_g else 15
    return 0


def _assign_homo_lumo_tags(mos: List[MoldenMO]) -> int:
    """Tag HOMO/HOMO-1/LUMO/LUMO+1 per spin and return 0-based index of primary HOMO."""
    by_spin: Dict[str, List[int]] = {}
    for i, mo in enumerate(mos):
        key = "alpha" if mo.spin.lower().startswith("a") else "beta"
        by_spin.setdefault(key, []).append(i)

    primary_homo = 0
    found_any_homo = False
    for spin_key, idxs in by_spin.items():
        occ_idxs = [i for i in idxs if mos[i].occup > 1e-4]
        virt_idxs = [i for i in idxs if mos[i].occup <= 1e-4]
        if occ_idxs:
            homo_i = max(occ_idxs, key=lambda i: (mos[i].energy, i))
            mos[homo_i].tag = "HOMO"
            if spin_key == "alpha" or not found_any_homo:
                primary_homo = homo_i
                found_any_homo = True
            # Mark HOMO-1
            below = [i for i in occ_idxs if i != homo_i]
            if below:
                h1 = max(below, key=lambda i: (mos[i].energy, i))
                mos[h1].tag = "HOMO-1"
        if virt_idxs:
            lumo_i = min(virt_idxs, key=lambda i: (mos[i].energy, i))
            mos[lumo_i].tag = "LUMO"
            above = [i for i in virt_idxs if i != lumo_i]
            if above:
                l1 = min(above, key=lambda i: (mos[i].energy, i))
                mos[l1].tag = "LUMO+1"
    return primary_homo


def parse_molden_file(path: PathLike) -> MoldenDataset:
    """Parse a `[Molden Format]` wavefunction file (CP2K, Multiwfn, ORCA, Gaussian, PySCF)."""
    p = Path(path)
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()

    section = ""
    atoms_unit = "au"
    symbols: List[str] = []
    positions_list: List[Tuple[float, float, float]] = []
    shells: List[GTOShell] = []
    mos: List[MoldenMO] = []

    spherical_d = False
    spherical_f = False
    spherical_g = False

    # State for [GTO]
    current_atom_idx: Optional[int] = None
    i = 0
    n_lines = len(lines)

    # State for [MO]
    mo_sym = ""
    mo_ene = 0.0
    mo_spin = "Alpha"
    mo_occ = 0.0
    mo_coeffs: Dict[int, float] = {}
    in_mo_block = False

    def _flush_mo() -> None:
        nonlocal mo_sym, mo_ene, mo_spin, mo_occ, mo_coeffs, in_mo_block
        if not in_mo_block or not mo_coeffs:
            return
        max_idx = max(mo_coeffs.keys())
        arr = np.zeros(max_idx, dtype=np.float64)
        for k, v in mo_coeffs.items():
            if 1 <= k <= max_idx:
                arr[k - 1] = v
        mos.append(
            MoldenMO(
                index=len(mos) + 1,
                sym=mo_sym,
                energy=mo_ene,
                spin=mo_spin,
                occup=mo_occ,
                coeffs=arr,
            )
        )
        mo_sym = ""
        mo_ene = 0.0
        mo_spin = "Alpha"
        mo_occ = 0.0
        mo_coeffs = {}
        in_mo_block = False

    while i < n_lines:
        raw = lines[i].strip()
        i += 1
        if not raw:
            if section == "gto":
                current_atom_idx = None
            continue

        # Detect [Section] headers
        m_sec = re.match(r"^\[([^\]]+)\]\s*(.*)$", raw)
        if m_sec:
            if section == "mo":
                _flush_mo()
            sec_name = m_sec.group(1).strip().lower()
            sec_arg = m_sec.group(2).strip().lower()

            if sec_name == "5d":
                spherical_d = True
                spherical_f = True
                continue
            if sec_name in ("5d7f", "5d 7f"):
                spherical_d = True
                spherical_f = True
                continue
            if sec_name in ("5d10f", "5d 10f"):
                spherical_d = True
                spherical_f = False
                continue
            if sec_name == "7f":
                spherical_f = True
                continue
            if sec_name == "9g":
                spherical_g = True
                continue
            if sec_name == "6d":
                spherical_d = False
                continue
            if sec_name == "10f":
                spherical_f = False
                continue

            section = sec_name
            if section == "atoms":
                if "angs" in sec_arg:
                    atoms_unit = "angs"
                else:
                    atoms_unit = "au"
            elif section == "gto":
                current_atom_idx = None
            continue

        if section == "atoms":
            toks = raw.split()
            if len(toks) >= 6:
                el = re.sub(r"[^A-Za-z]", "", toks[0])
                el = (el[0].upper() + el[1:].lower()) if el else _atomic_number_to_symbol(int(toks[2]))
                scale = 1.0 if atoms_unit == "angs" else BOHR_TO_ANGSTROM
                x = _parse_fortran_float(toks[3]) * scale
                y = _parse_fortran_float(toks[4]) * scale
                z = _parse_fortran_float(toks[5]) * scale
                symbols.append(el)
                positions_list.append((x, y, z))

        elif section == "gto":
            toks = raw.split()
            if not toks:
                current_atom_idx = None
                continue
            # Atom header line: "<atom_idx> 0" (or just "<atom_idx>")
            if current_atom_idx is None:
                try:
                    current_atom_idx = int(toks[0]) - 1
                except ValueError:
                    current_atom_idx = None
                continue
            # Shell header line: "<type> <nprim> [<scale>]"
            st_l = toks[0].lower()
            if st_l in ("s", "p", "sp", "d", "f", "g") and len(toks) >= 2:
                nprim = int(toks[1])
                exps: List[float] = []
                c1s: List[float] = []
                c2s: List[float] = []
                for _ in range(nprim):
                    if i >= n_lines:
                        break
                    ptoks = lines[i].strip().split()
                    i += 1
                    if len(ptoks) < 2:
                        continue
                    exps.append(_parse_fortran_float(ptoks[0]))
                    c1s.append(_parse_fortran_float(ptoks[1]))
                    if st_l == "sp" and len(ptoks) >= 3:
                        c2s.append(_parse_fortran_float(ptoks[2]))
                exp_arr = np.asarray(exps, dtype=np.float64)
                if st_l == "sp":
                    shells.append(GTOShell(current_atom_idx, "s", exp_arr, np.asarray(c1s, dtype=np.float64)))
                    shells.append(GTOShell(current_atom_idx, "p", exp_arr, np.asarray(c2s, dtype=np.float64)))
                else:
                    shells.append(GTOShell(current_atom_idx, st_l, exp_arr, np.asarray(c1s, dtype=np.float64)))
            else:
                # Some Molden generators don't insert a blank line between atoms
                try:
                    current_atom_idx = int(toks[0]) - 1
                except ValueError:
                    pass

        elif section == "mo":
            if "=" in raw:
                key, val = raw.split("=", 1)
                kl = key.strip().lower()
                vs = val.strip()
                if kl == "sym":
                    if mo_coeffs:
                        _flush_mo()
                    in_mo_block = True
                    mo_sym = vs
                elif kl == "ene":
                    if mo_coeffs:
                        _flush_mo()
                    in_mo_block = True
                    try:
                        mo_ene = _parse_fortran_float(vs.split()[0])
                    except (ValueError, IndexError):
                        mo_ene = 0.0
                elif kl == "spin":
                    if mo_coeffs:
                        _flush_mo()
                    in_mo_block = True
                    mo_spin = vs
                elif kl == "occup":
                    in_mo_block = True
                    try:
                        mo_occ = _parse_fortran_float(vs.split()[0])
                    except (ValueError, IndexError):
                        mo_occ = 0.0
            else:
                toks = raw.split()
                if len(toks) >= 2:
                    try:
                        ao_i = int(toks[0])
                        c_val = _parse_fortran_float(toks[1])
                        in_mo_block = True
                        mo_coeffs[ao_i] = c_val
                    except ValueError:
                        pass

    if section == "mo":
        _flush_mo()

    if not symbols:
        raise ValueError(f"No [Atoms] found in Molden file: {p.name}")

    # Auto-infer spherical vs Cartesian if AO count matches one over the other
    nbasis_cart = sum(_shell_ao_count(sh.shell_type, False, False, False) for sh in shells)
    nbasis_cur = sum(_shell_ao_count(sh.shell_type, spherical_d, spherical_f, spherical_g) for sh in shells)
    nbasis_sph = sum(_shell_ao_count(sh.shell_type, True, True, True) for sh in shells)
    if mos:
        mo_len = max(len(m.coeffs) for m in mos)
        if mo_len != nbasis_cur:
            if mo_len == nbasis_sph:
                spherical_d = spherical_f = spherical_g = True
                nbasis_cur = nbasis_sph
            elif mo_len == nbasis_cart:
                spherical_d = spherical_f = spherical_g = False
                nbasis_cur = nbasis_cart

    # Pad all MO vectors to nbasis_cur
    nbasis = max(nbasis_cur, max((len(m.coeffs) for m in mos), default=0))
    for mo in mos:
        if len(mo.coeffs) < nbasis:
            padded = np.zeros(nbasis, dtype=np.float64)
            padded[: len(mo.coeffs)] = mo.coeffs
            mo.coeffs = padded

    default_mo_idx = _assign_homo_lumo_tags(mos) if mos else 0
    structure = StructureData(
        symbols=symbols,
        kinds=list(symbols),
        positions=np.asarray(positions_list, dtype=float),
        cell=None,
        pbc=(False, False, False),
        source_note=f"Loaded: {p.name}",
    )
    return MoldenDataset(
        path=p,
        title=p.stem,
        structure=structure,
        shells=shells,
        mos=mos,
        spherical_d=spherical_d,
        spherical_f=spherical_f,
        spherical_g=spherical_g,
        nbasis=nbasis,
        default_mo_index=default_mo_idx,
    )
