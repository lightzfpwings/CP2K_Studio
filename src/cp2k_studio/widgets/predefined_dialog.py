"""Predefined Template & Precision Details Dialog with Save-Overwrite and Factory Reset.

Provides a clean 2-tab structured parameter editor matching the right-hand 2-row PresetsBar:
- Tab 1 (Calculation Mode): inspects & edits any of the 8 calculation mode templates
  (strictly excluding Structure `&COORD`/`&TOPOLOGY`, Basis Sets `&KIND`/`BASIS_SET_FILE_NAME`/
  `POTENTIAL_FILE_NAME`, Unit Cell `&CELL`, and Precision-tier parameters).
- Tab 2 (Precision Preset): inspects & edits any of the 4 precision tiers (`Fast`, `Standard`,
  `Accurate`, `Ultra`) covering grid cutoffs, QS accuracy, SCF convergence, and optimization
  convergence thresholds.
- Users can save modifications to persistently overwrite the selected template/precision preset,
  or click "Restore Factory Defaults" in the bottom-left corner to reset everything cleanly.
"""

from __future__ import annotations

import copy
from collections import Counter
from typing import Callable, Dict, List, Optional, Tuple

from cp2k_tools import Document, KeyValueNode, SectionNode, format_document
from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtGui import QDoubleValidator, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core import (
    DEFAULT_PRECISION_ID,
    DocumentController,
    ParamSpec,
    apply_precision_to_document,
    canonical_schema_keyword,
    get_effective_mode_text,
    get_effective_precision_params,
    get_precision_preset,
    get_predefined_template,
    is_excluded_predefined_keyword,
    is_excluded_predefined_section,
    is_mode_template_customized,
    is_precision_managed_keyword,
    is_precision_preset_customized,
    list_precision_presets,
    list_predefined_templates,
    lookup_param_spec,
    restore_factory_templates,
    sanitize_cp2k_template_conflicts,
    save_mode_template_override,
    save_precision_preset_override,
    tr,
)

_ROLE_KIND = Qt.ItemDataRole.UserRole
_ROLE_SEARCH = Qt.ItemDataRole.UserRole + 1

# Ordered grouping for the Precision Preset structured parameter table
_PRECISION_GROUPS: Tuple[Tuple[str, str, Tuple[Tuple[str, str], ...]], ...] = (
    (
        "&MGRID",
        "FORCE_EVAL.DFT.MGRID",
        (
            ("CUTOFF", "FORCE_EVAL.DFT.MGRID.CUTOFF"),
            ("REL_CUTOFF", "FORCE_EVAL.DFT.MGRID.REL_CUTOFF"),
            ("NGRIDS", "FORCE_EVAL.DFT.MGRID.NGRIDS"),
        ),
    ),
    (
        "&QS",
        "FORCE_EVAL.DFT.QS",
        (("EPS_DEFAULT", "FORCE_EVAL.DFT.QS.EPS_DEFAULT"),),
    ),
    (
        "&SCF (Inner SCF Loops)",
        "FORCE_EVAL.DFT.SCF",
        (
            ("EPS_SCF", "FORCE_EVAL.DFT.SCF.EPS_SCF"),
            ("MAX_SCF", "FORCE_EVAL.DFT.SCF.MAX_SCF"),
            ("MAX_SCF_HISTORY", "FORCE_EVAL.DFT.SCF.MAX_SCF_HISTORY"),
            ("MAX_DIIS", "FORCE_EVAL.DFT.SCF.MAX_DIIS"),
        ),
    ),
    (
        "&SCF / &OUTER_SCF (Outer SCF Loops)",
        "FORCE_EVAL.DFT.SCF.OUTER_SCF",
        (
            ("EPS_SCF", "FORCE_EVAL.DFT.SCF.OUTER_SCF.EPS_SCF"),
            ("MAX_SCF", "FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF"),
        ),
    ),
    (
        "&OPT_CONVERGENCE (GEO_OPT / CELL_OPT / BAND)",
        "MOTION.GEO_OPT",
        (
            ("MAX_FORCE", "MOTION.GEO_OPT.MAX_FORCE"),
            ("RMS_FORCE", "MOTION.GEO_OPT.RMS_FORCE"),
            ("MAX_DR", "MOTION.GEO_OPT.MAX_DR"),
            ("RMS_DR", "MOTION.GEO_OPT.RMS_DR"),
        ),
    ),
)


def _parse_int(raw: str, fallback: int) -> int:
    try:
        return int(float(raw.strip().split()[0]))
    except (ValueError, IndexError):
        return fallback


def _parse_float(raw: str, fallback: float) -> float:
    try:
        return float(raw.strip().split()[0].replace("D", "E").replace("d", "e"))
    except (ValueError, IndexError):
        return fallback


def _norm_bool(raw: str) -> str:
    s = (raw or "").strip().upper()
    if s in ("", "T", "TRUE", ".TRUE.", "YES", "ON", "1"):
        return "TRUE"
    return "FALSE"


class PredefinedParametersDialog(QDialog):
    """Modal details editor for Calculation Mode templates and Precision presets."""

    def __init__(
        self,
        controller: DocumentController,
        *,
        initial_template_id: str = "energy",
        initial_precision_id: str = DEFAULT_PRECISION_ID,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._mode_doc: Document = controller.engine.parse("")
        self._precision_params: Dict[str, str] = {}
        self._mode_dirty: bool = False
        self._precision_dirty: bool = False
        self._mode_param_count: int = 0
        self._precision_param_count: int = 0

        self.setWindowTitle(tr("predefined.title"))
        self.resize(860, 640)
        self.setMinimumSize(660, 460)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        # Two structured tabs mirroring the 2 dropdowns in the right-hand Template row
        self.tabs = QTabWidget(self)
        self._build_mode_tab(initial_template_id)
        self._build_precision_tab(initial_precision_id)
        root.addWidget(self.tabs, 1)

        # Bottom Action Row: Corner Factory Reset | Live Status | Save Template | Close | Save & Apply
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.factory_reset_btn = QPushButton(tr("predefined.btn.factory_reset"), self)
        self.factory_reset_btn.setToolTip(tr("predefined.tip.factory_reset"))
        self.factory_reset_btn.clicked.connect(lambda: self.restore_factory_defaults(confirm=True))

        self.status_label = QLabel(self)
        self.status_label.setObjectName("muted")

        self.save_btn = QPushButton(tr("predefined.btn.save"), self)
        self.save_btn.setToolTip(tr("predefined.tip.save"))
        self.save_btn.clicked.connect(self._on_save_clicked)

        self.cancel_btn = QPushButton(tr("diff.btn.close"), self)
        self.cancel_btn.clicked.connect(self.reject)

        self.apply_btn = QPushButton(tr("predefined.btn.save_apply"), self)
        self.apply_btn.setProperty("accent", True)
        self.apply_btn.clicked.connect(self._on_save_and_apply_clicked)

        btn_row.addWidget(self.factory_reset_btn)
        btn_row.addWidget(self.status_label, 1)
        btn_row.addWidget(self.save_btn)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.apply_btn)
        root.addLayout(btn_row)

        self.template_combo.currentIndexChanged.connect(lambda _: self._load_selected_mode())
        self.precision_combo.currentIndexChanged.connect(lambda _: self._load_selected_precision())
        self.mode_search.textChanged.connect(
            lambda: self._apply_tree_filter(self.mode_tree, self.mode_search.text())
        )
        self.precision_search.textChanged.connect(
            lambda: self._apply_tree_filter(self.precision_tree, self.precision_search.text())
        )
        self.tabs.currentChanged.connect(lambda _: self._refresh_count_status())

        self._load_selected_mode()
        self._load_selected_precision()
        self._refresh_count_status()

    # ------------------------------------------------------------------
    # Tab Construction
    # ------------------------------------------------------------------
    def _build_mode_tab(self, initial_template_id: str) -> None:
        page = QWidget(self.tabs)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 6)
        lay.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        lbl = QLabel(tr("predefined.mode_label"), page)
        lbl.setObjectName("muted")
        self.template_combo = QComboBox(page)
        self.template_combo.setMinimumWidth(240)
        self._populate_mode_combo(initial_template_id)

        self.mode_custom_badge = QLabel(tr("predefined.badge_custom"), page)
        self.mode_custom_badge.setObjectName("platformBadge")

        self.mode_search = QLineEdit(page)
        self.mode_search.setClearButtonEnabled(True)
        self.mode_search.setPlaceholderText(tr("predefined.search_placeholder"))

        top.addWidget(lbl)
        top.addWidget(self.template_combo, 2)
        top.addWidget(self.mode_custom_badge)
        top.addWidget(self.mode_search, 2)
        lay.addLayout(top)

        info_card = QFrame(page)
        info_card.setObjectName("infoCard")
        info_lay = QVBoxLayout(info_card)
        info_lay.setContentsMargins(10, 7, 10, 7)
        info_lay.setSpacing(2)
        self.mode_desc_label = QLabel(info_card)
        self.mode_desc_label.setObjectName("panelSummary")
        self.mode_desc_label.setWordWrap(True)
        self.mode_note_label = QLabel(tr("predefined.excluded_note"), info_card)
        self.mode_note_label.setObjectName("muted")
        self.mode_note_label.setWordWrap(True)
        info_lay.addWidget(self.mode_desc_label)
        info_lay.addWidget(self.mode_note_label)
        lay.addWidget(info_card)

        self.mode_tree = self._create_param_tree(page)
        lay.addWidget(self.mode_tree, 1)

        self.tabs.addTab(page, tr("predefined.tab.mode"))

    def _build_precision_tab(self, initial_precision_id: str) -> None:
        page = QWidget(self.tabs)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 6)
        lay.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        lbl = QLabel(tr("predefined.precision_label"), page)
        lbl.setObjectName("muted")
        self.precision_combo = QComboBox(page)
        self.precision_combo.setMinimumWidth(200)
        self._populate_precision_combo(initial_precision_id)

        self.precision_custom_badge = QLabel(tr("predefined.badge_custom"), page)
        self.precision_custom_badge.setObjectName("platformBadge")

        self.precision_search = QLineEdit(page)
        self.precision_search.setClearButtonEnabled(True)
        self.precision_search.setPlaceholderText(tr("predefined.search_placeholder"))

        top.addWidget(lbl)
        top.addWidget(self.precision_combo, 2)
        top.addWidget(self.precision_custom_badge)
        top.addWidget(self.precision_search, 2)
        lay.addLayout(top)

        info_card = QFrame(page)
        info_card.setObjectName("infoCard")
        info_lay = QVBoxLayout(info_card)
        info_lay.setContentsMargins(10, 7, 10, 7)
        info_lay.setSpacing(2)
        self.precision_desc_label = QLabel(info_card)
        self.precision_desc_label.setObjectName("panelSummary")
        self.precision_desc_label.setWordWrap(True)
        self.precision_note_label = QLabel(tr("predefined.precision_note"), info_card)
        self.precision_note_label.setObjectName("muted")
        self.precision_note_label.setWordWrap(True)
        info_lay.addWidget(self.precision_desc_label)
        info_lay.addWidget(self.precision_note_label)
        lay.addWidget(info_card)

        self.precision_tree = self._create_param_tree(page)
        lay.addWidget(self.precision_tree, 1)

        self.tabs.addTab(page, tr("predefined.tab.precision"))

    @staticmethod
    def _create_param_tree(parent: QWidget) -> QTreeWidget:
        tree = QTreeWidget(parent)
        tree.setColumnCount(3)
        tree.setHeaderLabels(
            [
                tr("predefined.col.param"),
                tr("predefined.col.value"),
                tr("predefined.col.default"),
            ]
        )
        tree.setAlternatingRowColors(True)
        tree.setUniformRowHeights(False)
        tree.setIndentation(16)
        hdr = tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        tree.setColumnWidth(0, 300)
        return tree

    # ------------------------------------------------------------------
    # Combo Population & Selection Accessors
    # ------------------------------------------------------------------
    def _populate_mode_combo(self, select_id: str) -> None:
        self.template_combo.blockSignals(True)
        try:
            self.template_combo.clear()
            for tpl in list_predefined_templates():
                label = tpl.display_name()
                if is_mode_template_customized(tpl.template_id):
                    label = f"{label} *"
                self.template_combo.addItem(label, tpl.template_id)
            idx = self.template_combo.findData(select_id)
            self.template_combo.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self.template_combo.blockSignals(False)

    def _populate_precision_combo(self, select_id: str) -> None:
        self.precision_combo.blockSignals(True)
        try:
            self.precision_combo.clear()
            for prec in list_precision_presets():
                label = prec.display_name()
                if is_precision_preset_customized(prec.precision_id):
                    label = f"{label} *"
                self.precision_combo.addItem(label, prec.precision_id)
            idx = self.precision_combo.findData(select_id)
            self.precision_combo.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self.precision_combo.blockSignals(False)

    def selected_template_id(self) -> str:
        val = self.template_combo.currentData()
        return str(val) if val else "energy"

    def selected_precision_id(self) -> str:
        val = self.precision_combo.currentData()
        return str(val) if val else DEFAULT_PRECISION_ID

    def build_composed_document(self) -> Document:
        """Compose the currently selected Calculation Mode document + Precision parameters cleanly."""
        composed = copy.deepcopy(self._mode_doc)
        apply_precision_to_document(
            composed,
            self.selected_precision_id(),
            params_override=self._precision_params,
        )
        return sanitize_cp2k_template_conflicts(
            composed,
            structure=self._controller.state.structure,
        )

    # ------------------------------------------------------------------
    # Loading & Tree Population
    # ------------------------------------------------------------------
    def _load_selected_mode(self) -> None:
        tid = self.selected_template_id()
        tpl_spec = get_predefined_template(tid)
        if tpl_spec is not None:
            self.mode_desc_label.setText(f"{tpl_spec.display_name()}  —  {tpl_spec.description()}")
        else:
            self.mode_desc_label.setText(tid)
        self.mode_custom_badge.setVisible(is_mode_template_customized(tid))

        st = self._controller.state
        proj = st.detection.project if (st.detection and st.detection.project) else None
        raw_text = get_effective_mode_text(
            tid,
            current_structure=st.structure,
            project_name=proj,
            preserve_structure=True,
        )
        self._mode_doc = self._controller.engine.parse(raw_text)
        self._mode_dirty = False
        self._populate_mode_tree()
        if self.mode_search.text().strip():
            self._apply_tree_filter(self.mode_tree, self.mode_search.text())
        self._refresh_count_status()

    def _load_selected_precision(self) -> None:
        pid = self.selected_precision_id()
        prec_spec = get_precision_preset(pid)
        if prec_spec is not None:
            self.precision_desc_label.setText(
                f"{prec_spec.display_name()}  —  {prec_spec.description()}"
            )
        else:
            self.precision_desc_label.setText(pid)
        self.precision_custom_badge.setVisible(is_precision_preset_customized(pid))

        self._precision_params = get_effective_precision_params(pid)
        self._precision_dirty = False
        self._populate_precision_tree()
        if self.precision_search.text().strip():
            self._apply_tree_filter(self.precision_tree, self.precision_search.text())
        self._refresh_count_status()

    def _populate_mode_tree(self) -> None:
        self.mode_tree.setUpdatesEnabled(False)
        try:
            self.mode_tree.clear()
            self._mode_param_count = 0

            sec_font = QFont(self.font())
            sec_font.setWeight(QFont.Weight.DemiBold)

            def _build_section_items(
                parent_nodes: List,
                prefix: str,
            ) -> List[Tuple[QTreeWidgetItem, List[Tuple[QTreeWidgetItem, QWidget]]]]:
                built: List[Tuple[QTreeWidgetItem, List[Tuple[QTreeWidgetItem, QWidget]]]] = []
                sec_counts = Counter(
                    ch.canonical_name for ch in parent_nodes if isinstance(ch, SectionNode)
                )
                sec_seen: Counter[str] = Counter()

                for ch in parent_nodes:
                    if not isinstance(ch, SectionNode):
                        continue
                    sec_name = ch.canonical_name
                    sec_seen[sec_name] += 1
                    sec_path = f"{prefix}.{sec_name}" if prefix else sec_name
                    if is_excluded_predefined_section(sec_path):
                        continue

                    label = f"&{sec_name}"
                    if sec_counts[sec_name] > 1:
                        label = f"&{sec_name} [{sec_seen[sec_name]}]"

                    sec_item = QTreeWidgetItem([label, "", ""])
                    sec_item.setData(0, _ROLE_KIND, "section")
                    sec_item.setData(0, _ROLE_SEARCH, f"{sec_path} {label}".lower())
                    sec_item.setFont(0, sec_font)
                    sec_item.setSizeHint(0, QSize(0, 28))

                    pending_widgets: List[Tuple[QTreeWidgetItem, QWidget]] = []

                    # 1. Section parameter (e.g. &XC_FUNCTIONAL PBE, &SMEAR ON)
                    if ch.param and ch.param.strip():
                        spec = lookup_param_spec(sec_path, "@PARAM")

                        def _on_param_edit(val: str, node: SectionNode = ch) -> None:
                            node.param = val.strip()
                            self._mode_dirty = True

                        p_item, editor = self._create_param_row(
                            tree=self.mode_tree,
                            sec_path=sec_path,
                            display_key="@PARAM",
                            raw_val=ch.param.strip(),
                            spec=spec,
                            on_change=_on_param_edit,
                        )
                        sec_item.addChild(p_item)
                        pending_widgets.append((p_item, editor))
                        self._mode_param_count += 1

                    # 2. Direct KeyValueNode children (excluding Basis/Cell/Structure & Precision keys)
                    for sub in ch.children:
                        if not isinstance(sub, KeyValueNode):
                            continue
                        canon_kw = canonical_schema_keyword(sec_path, sub.canonical_key)
                        if is_excluded_predefined_keyword(sec_path, sub.canonical_key):
                            continue
                        if is_excluded_predefined_keyword(sec_path, canon_kw):
                            continue
                        if is_precision_managed_keyword(sec_path, canon_kw):
                            continue
                        spec = lookup_param_spec(sec_path, canon_kw) or lookup_param_spec(
                            sec_path, sub.canonical_key
                        )

                        def _on_kv_edit(val: str, kv: KeyValueNode = sub) -> None:
                            kv.value = val.strip()
                            self._mode_dirty = True

                        p_item, editor = self._create_param_row(
                            tree=self.mode_tree,
                            sec_path=sec_path,
                            display_key=canon_kw,
                            raw_val=sub.value,
                            spec=spec,
                            on_change=_on_kv_edit,
                        )
                        sec_item.addChild(p_item)
                        pending_widgets.append((p_item, editor))
                        self._mode_param_count += 1

                    # 3. Nested subsections
                    for child_sec_item, child_widgets in _build_section_items(ch.children, sec_path):
                        sec_item.addChild(child_sec_item)
                        pending_widgets.extend(child_widgets)

                    if sec_item.childCount() > 0:
                        built.append((sec_item, pending_widgets))

                return built

            for sec_item, widgets in _build_section_items(self._mode_doc.children, ""):
                self.mode_tree.addTopLevelItem(sec_item)
                for p_item, editor in widgets:
                    self.mode_tree.setItemWidget(p_item, 1, editor)

            self.mode_tree.expandAll()
        finally:
            self.mode_tree.setUpdatesEnabled(True)

    def _populate_precision_tree(self) -> None:
        self.precision_tree.setUpdatesEnabled(False)
        try:
            self.precision_tree.clear()
            self._precision_param_count = 0

            sec_font = QFont(self.font())
            sec_font.setWeight(QFont.Weight.DemiBold)

            for group_label, sec_path, entries in _PRECISION_GROUPS:
                sec_item = QTreeWidgetItem([group_label, "", ""])
                sec_item.setData(0, _ROLE_KIND, "section")
                sec_item.setData(0, _ROLE_SEARCH, f"{sec_path} {group_label}".lower())
                sec_item.setFont(0, sec_font)
                sec_item.setSizeHint(0, QSize(0, 28))

                pending: List[Tuple[QTreeWidgetItem, QWidget]] = []
                for kw, full_path in entries:
                    raw_val = self._precision_params.get(full_path, "")
                    spec = lookup_param_spec(sec_path, kw)

                    def _on_prec_edit(val: str, path_key: str = full_path) -> None:
                        self._precision_params[path_key] = val.strip()
                        self._precision_dirty = True

                    p_item, editor = self._create_param_row(
                        tree=self.precision_tree,
                        sec_path=sec_path,
                        display_key=kw,
                        raw_val=raw_val,
                        spec=spec,
                        on_change=_on_prec_edit,
                    )
                    sec_item.addChild(p_item)
                    pending.append((p_item, editor))
                    self._precision_param_count += 1

                self.precision_tree.addTopLevelItem(sec_item)
                for p_item, editor in pending:
                    self.precision_tree.setItemWidget(p_item, 1, editor)

            self.precision_tree.expandAll()
        finally:
            self.precision_tree.setUpdatesEnabled(True)

    # ------------------------------------------------------------------
    # Save Overwrite & Restore Factory Defaults
    # ------------------------------------------------------------------
    def save_current_overrides(self) -> bool:
        """Persistently save modified Calculation Mode and/or Precision preset to disk."""
        saved_any = False
        tid = self.selected_template_id()
        pid = self.selected_precision_id()

        if self._mode_dirty or self.tabs.currentIndex() == 0:
            if self._mode_dirty:
                sanitize_cp2k_template_conflicts(self._mode_doc)
                save_mode_template_override(tid, format_document(self._mode_doc))
                self._mode_dirty = False
                saved_any = True
        if self._precision_dirty or self.tabs.currentIndex() == 1:
            if self._precision_dirty:
                save_precision_preset_override(pid, self._precision_params)
                self._precision_dirty = False
                saved_any = True

        # If user explicitly clicked Save on an already-loaded tab without new edits, still allow saving active tab
        if not saved_any:
            if self.tabs.currentIndex() == 0:
                sanitize_cp2k_template_conflicts(self._mode_doc)
                save_mode_template_override(tid, format_document(self._mode_doc))
            else:
                save_precision_preset_override(pid, self._precision_params)
            saved_any = True

        self._populate_mode_combo(tid)
        self._populate_precision_combo(pid)
        self.mode_custom_badge.setVisible(is_mode_template_customized(tid))
        self.precision_custom_badge.setVisible(is_precision_preset_customized(pid))
        return saved_any

    def _on_save_clicked(self) -> None:
        self.save_current_overrides()
        if self.tabs.currentIndex() == 0:
            tpl = get_predefined_template(self.selected_template_id())
            name = tpl.short_name() if tpl is not None else self.selected_template_id()
        else:
            prec = get_precision_preset(self.selected_precision_id())
            name = prec.display_name() if prec is not None else self.selected_precision_id()
        self.status_label.setText(tr("predefined.msg_saved", name=name))

    def _on_save_and_apply_clicked(self) -> None:
        if self._mode_dirty or self._precision_dirty:
            self.save_current_overrides()
        self.accept()

    def restore_factory_defaults(self, *, confirm: bool = True) -> bool:
        """Reset all saved Calculation Mode & Precision templates back to factory defaults."""
        if confirm:
            ans = QMessageBox.question(
                self,
                tr("predefined.factory_confirm_title"),
                tr("predefined.factory_confirm_body"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return False

        restore_factory_templates()
        tid = self.selected_template_id()
        pid = self.selected_precision_id()
        self._populate_mode_combo(tid)
        self._populate_precision_combo(pid)
        self._load_selected_mode()
        self._load_selected_precision()
        self.status_label.setText(tr("predefined.msg_factory_restored"))
        return True

    def _refresh_count_status(self) -> None:
        cnt = self._mode_param_count if self.tabs.currentIndex() == 0 else self._precision_param_count
        self.status_label.setText(tr("predefined.param_count", count=cnt))

    # ------------------------------------------------------------------
    # Schema-Aware Inline Parameter Editors & Tree Filter
    # ------------------------------------------------------------------
    def _create_param_row(
        self,
        *,
        tree: QTreeWidget,
        sec_path: str,
        display_key: str,
        raw_val: str,
        spec: Optional[ParamSpec],
        on_change: Callable[[str], None],
    ) -> Tuple[QTreeWidgetItem, QWidget]:
        default_str = spec.default if spec is not None else "—"
        item = QTreeWidgetItem([display_key, "", default_str])
        item.setData(0, _ROLE_KIND, "param")
        item.setData(0, _ROLE_SEARCH, f"{sec_path}.{display_key} {raw_val} {default_str}".lower())
        item.setSizeHint(0, QSize(0, 30))
        item.setSizeHint(1, QSize(0, 30))
        if spec is not None:
            tip = spec.format_tooltip()
            item.setToolTip(0, tip)
            item.setToolTip(2, tip)

        editor = self._build_value_editor(tree, display_key, raw_val, spec, on_change)
        container = QWidget(tree)
        row = QHBoxLayout(container)
        row.setContentsMargins(2, 1, 4, 1)
        row.setSpacing(4)
        row.addWidget(editor, 1)
        return item, container

    @staticmethod
    def _build_value_editor(
        tree: QTreeWidget,
        display_key: str,
        raw_val: str,
        spec: Optional[ParamSpec],
        on_change: Callable[[str], None],
    ) -> QWidget:
        clean_val = raw_val.strip()
        upper_val = clean_val.upper()

        if display_key == "@PARAM" and upper_val in ("ON", "OFF") and (
            spec is None or not spec.options
        ):
            cb = QComboBox(tree)
            cb.addItems(["ON", "OFF"])
            cb.setCurrentIndex(0 if upper_val == "ON" else 1)
            cb.currentTextChanged.connect(on_change)
            return cb

        if spec is not None:
            tip = spec.format_tooltip()
            if spec.kind in ("enum", "bool"):
                cb = QComboBox(tree)
                cb.setMinimumWidth(0)
                cb.setSizeAdjustPolicy(
                    QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
                )
                choices = (
                    list(spec.options)
                    if spec.options
                    else (["TRUE", "FALSE"] if spec.kind == "bool" else [])
                )
                cb.addItems(choices)
                target = _norm_bool(clean_val) if spec.kind == "bool" else upper_val
                idx = cb.findText(target, Qt.MatchFlag.MatchFixedString)
                if idx >= 0:
                    cb.setCurrentIndex(idx)
                elif clean_val:
                    cb.addItem(clean_val)
                    cb.setCurrentIndex(cb.count() - 1)
                cb.setToolTip(tip)
                cb.currentTextChanged.connect(on_change)
                return cb

            if spec.kind == "int":
                sp = QSpinBox(tree)
                sp.setMinimumWidth(0)
                lo = int(spec.min_val) if spec.min_val is not None else -1000000
                hi = int(spec.max_val) if spec.max_val is not None else 10000000
                sp.setRange(lo, hi)
                sp.setSingleStep(max(1, int(spec.step)))
                if spec.unit:
                    sp.setSuffix(f" {spec.unit}")
                if sp.lineEdit() is not None:
                    sp.lineEdit().setTextMargins(6, 0, 0, 0)
                sp.setValue(_parse_int(clean_val, 0))
                sp.setToolTip(tip)
                sp.valueChanged.connect(lambda v: on_change(str(v)))
                return sp

            if spec.kind == "float":
                sp = QDoubleSpinBox(tree)
                sp.setMinimumWidth(0)
                sp.setLocale(QLocale.c())
                lo = float(spec.min_val) if spec.min_val is not None else -1e6
                hi = float(spec.max_val) if spec.max_val is not None else 1e7
                sp.setRange(lo, hi)
                sp.setSingleStep(float(spec.step))
                sp.setDecimals(int(spec.decimals))
                if spec.unit:
                    sp.setSuffix(f" {spec.unit}")
                if sp.lineEdit() is not None:
                    sp.lineEdit().setTextMargins(6, 0, 0, 0)
                sp.setValue(_parse_float(clean_val, 0.0))
                sp.setToolTip(tip)
                sp.valueChanged.connect(lambda v, dec=int(spec.decimals): on_change(f"{v:.{dec}f}"))
                return sp

            if spec.kind == "sci":
                cb = QComboBox(tree)
                cb.setMinimumWidth(0)
                cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
                cb.setProperty("numeric", True)
                cb.setEditable(True)
                cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                if spec.options:
                    cb.addItems(list(spec.options))
                validator = QDoubleValidator(1e-20, 1e8, 10, cb)
                validator.setNotation(QDoubleValidator.Notation.ScientificNotation)
                validator.setLocale(QLocale.c())
                le = cb.lineEdit()
                if le is not None:
                    le.setValidator(validator)
                    le.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                cb.setEditText(clean_val)
                if le is not None:
                    le.setCursorPosition(0)
                cb.setToolTip(tip)
                cb.editTextChanged.connect(lambda txt: txt.strip() and on_change(txt.strip()))
                return cb

        if upper_val in ("TRUE", "FALSE", "T", "F", ".TRUE.", ".FALSE."):
            cb = QComboBox(tree)
            cb.addItems(["TRUE", "FALSE"])
            cb.setCurrentIndex(0 if _norm_bool(clean_val) == "TRUE" else 1)
            cb.currentTextChanged.connect(on_change)
            return cb

        ed = QLineEdit(clean_val, tree)
        ed.setCursorPosition(0)
        if spec is not None:
            ed.setToolTip(spec.format_tooltip())
        ed.textChanged.connect(on_change)
        return ed

    def _apply_tree_filter(self, tree: QTreeWidget, raw_query: str) -> None:
        query = raw_query.strip().lower()

        def _filter_item(item: QTreeWidgetItem) -> bool:
            kind = item.data(0, _ROLE_KIND)
            search_blob = str(item.data(0, _ROLE_SEARCH) or "")
            if kind == "param":
                vis = (not query) or (query in search_blob)
                item.setHidden(not vis)
                return vis

            sec_direct_match = bool(query and query in search_blob)
            any_child_vis = False
            for i in range(item.childCount()):
                ch = item.child(i)
                if sec_direct_match:
                    self._show_subtree(ch)
                    any_child_vis = True
                else:
                    if _filter_item(ch):
                        any_child_vis = True
            item.setHidden(not any_child_vis)
            if any_child_vis:
                item.setExpanded(True)
            return any_child_vis

        for i in range(tree.topLevelItemCount()):
            _filter_item(tree.topLevelItem(i))

    def _show_subtree(self, item: QTreeWidgetItem) -> None:
        item.setHidden(False)
        if item.data(0, _ROLE_KIND) == "section":
            item.setExpanded(True)
        for i in range(item.childCount()):
            self._show_subtree(item.child(i))
