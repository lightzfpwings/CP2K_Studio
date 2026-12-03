"""CP2K XML schema validator and version deprecation lookup tables."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Set, Tuple

from .ast_nodes import Diagnostic, Document, KeyValueNode, SectionNode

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
