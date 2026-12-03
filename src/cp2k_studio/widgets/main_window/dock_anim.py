"""Animated dock proportion transitions and responsive workspace rebalancing."""

from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6.QtCore import Qt, QVariantAnimation
from PySide6.QtWidgets import QDockWidget, QStyle

from cp2k_studio.core import tr
from cp2k_studio.widgets.motion import animations_enabled


class _MainWindowDockAnimMixin:
    """Smooth OutCubic dock resize animations and 1:2:1 / 1:4 proportion resets."""

    def _stop_dock_animation(self) -> None:
        if self._dock_anim.state() == QVariantAnimation.State.Running:
            self._dock_anim.stop()
        self._dock_anim_h_specs = []
        self._dock_anim_v_spec = None
        self._dock_anim_last_vals = None

    def _apply_dock_sizes_immediate(
        self,
        h_sizes: List[Tuple[QDockWidget, int]],
        v_size: Optional[Tuple[QDockWidget, int]],
    ) -> None:
        self._rebalancing_docks = True
        try:
            for dock, width in h_sizes:
                self.resizeDocks([dock], [width], Qt.Orientation.Horizontal)
            if v_size is not None:
                dock, height = v_size
                self.resizeDocks([dock], [height], Qt.Orientation.Vertical)
        finally:
            self._rebalancing_docks = False

    def _on_dock_anim_tick(self, value) -> None:
        t = max(0.0, min(1.0, float(value)))
        h_pairs = [
            (dock, round(start + (target - start) * t))
            for dock, start, target in self._dock_anim_h_specs
        ]
        v_pair = (
            (
                self._dock_anim_v_spec[0],
                round(
                    self._dock_anim_v_spec[1]
                    + (self._dock_anim_v_spec[2] - self._dock_anim_v_spec[1]) * t
                ),
            )
            if self._dock_anim_v_spec is not None
            else None
        )
        key = (tuple(w for _, w in h_pairs), v_pair[1] if v_pair is not None else None)
        if key == self._dock_anim_last_vals:
            return
        self._dock_anim_last_vals = key
        self._apply_dock_sizes_immediate(h_pairs, v_pair)

    def _on_dock_anim_finished(self) -> None:
        h_final = [(dock, target) for dock, _, target in self._dock_anim_h_specs]
        v_final = (
            (self._dock_anim_v_spec[0], self._dock_anim_v_spec[2])
            if self._dock_anim_v_spec is not None
            else None
        )
        self._dock_anim_h_specs = []
        self._dock_anim_v_spec = None
        self._dock_anim_last_vals = None
        if h_final or v_final is not None:
            self._apply_dock_sizes_immediate(h_final, v_final)

    def _transition_dock_proportions(
        self,
        *,
        h_targets: Optional[List[Tuple[QDockWidget, int]]] = None,
        v_target: Optional[Tuple[QDockWidget, int]] = None,
        animate: bool = True,
        force_animate: bool = False,
    ) -> None:
        """Apply or smoothly glide dock sizes with synchronized OutCubic easing."""
        running = self._dock_anim.state() == QVariantAnimation.State.Running
        if running:
            if h_targets is None and self._dock_anim_h_specs:
                h_targets = [(dock, target) for dock, _, target in self._dock_anim_h_specs]
            if v_target is None and self._dock_anim_v_spec is not None:
                v_target = (self._dock_anim_v_spec[0], self._dock_anim_v_spec[2])
            self._stop_dock_animation()

        h_list = list(h_targets or [])
        should_anim = (
            animate
            and self.isVisible()
            and (force_animate or animations_enabled())
        )
        if not should_anim:
            self._apply_dock_sizes_immediate(h_list, v_target)
            return

        h_specs: List[Tuple[QDockWidget, int, int]] = []
        max_delta = 0
        for dock, target_w in h_list:
            cur_w = max(1, dock.width())
            max_delta = max(max_delta, abs(target_w - cur_w))
            h_specs.append((dock, cur_w, target_w))

        v_spec: Optional[Tuple[QDockWidget, int, int]] = None
        if v_target is not None:
            dock, target_h = v_target
            cur_h = max(1, dock.height())
            max_delta = max(max_delta, abs(target_h - cur_h))
            v_spec = (dock, cur_h, target_h)

        if max_delta <= 1:
            self._apply_dock_sizes_immediate(h_list, v_target)
            return

        self._dock_anim_h_specs = h_specs
        self._dock_anim_v_spec = v_spec
        self._dock_anim_last_vals = None
        self._dock_anim.start()

    def _compute_horizontal_targets(self) -> List[Tuple[QDockWidget, int]]:
        left_docked = (
            self.structure_dock.isVisible()
            and not self.structure_dock.isFloating()
            and self.dockWidgetArea(self.structure_dock) == Qt.DockWidgetArea.LeftDockWidgetArea
        )
        right_docked = (
            self.bottom_dock.isVisible()
            and not self.bottom_dock.isFloating()
            and self.dockWidgetArea(self.bottom_dock) == Qt.DockWidgetArea.RightDockWidgetArea
        )
        if not left_docked and not right_docked:
            return []

        sep_count = int(left_docked) + int(right_docked)
        sep_w = max(
            1,
            self.style().pixelMetric(QStyle.PixelMetric.PM_DockWidgetSeparatorExtent, None, self),
        )
        total_w = max(self.contentsRect().width(), self.width(), 1)
        usable_w = max(0, total_w - sep_count * sep_w)
        quarter_w = max(220, round(usable_w / 4))

        targets: List[Tuple[QDockWidget, int]] = []
        if left_docked:
            targets.append((self.structure_dock, quarter_w))
        if right_docked:
            targets.append((self.bottom_dock, quarter_w))
        return targets

    def _compute_vertical_target(self, *, ratio: Optional[float] = None) -> Optional[Tuple[QDockWidget, int]]:
        bottom_docked = (
            self.options_dock.isVisible()
            and not self.options_dock.isFloating()
            and self.dockWidgetArea(self.options_dock) == Qt.DockWidgetArea.BottomDockWidgetArea
        )
        if not bottom_docked:
            return None

        target_ratio = self._target_bottom_height_ratio() if ratio is None else ratio
        vp_h = self.viewport.height()
        opt_h = self.options_dock.height()
        if vp_h > 0 and opt_h > 0:
            usable_h = vp_h + opt_h
        else:
            sep_h = max(
                1,
                self.style().pixelMetric(QStyle.PixelMetric.PM_DockWidgetSeparatorExtent, None, self),
            )
            usable_h = max(0, max(self.contentsRect().height(), self.height(), 1) - sep_h)
        target_h = max(140, round(usable_h * target_ratio))
        return (self.options_dock, target_h)

    def reset_horizontal_proportions(
        self,
        *,
        show_feedback: bool = False,
        animate: bool = True,
    ) -> None:
        """Reset Left : Center : Right docks to 1/4 : 1/2 : 1/4 of the CURRENT window width."""
        targets = self._compute_horizontal_targets()
        if not targets:
            return
        self._transition_dock_proportions(h_targets=targets, animate=animate)

        if show_feedback:
            msg = tr("msg.layout_proportions_reset")
            self.statusBar().showMessage(msg, 2400)
            self.viewport.show_toast(msg, duration_ms=1700)

    def _is_advanced_ast_tab_active(self) -> bool:
        cur = self.options_panel.tabs.currentWidget()
        return (
            (hasattr(self, "_advanced_ast_tab") and cur is self._advanced_ast_tab)
            or (hasattr(self, "_schema_browser_tab") and cur is self._schema_browser_tab)
        )

    def _target_bottom_height_ratio(self) -> float:
        return 0.5 if self._is_advanced_ast_tab_active() else 0.25

    def _on_options_tab_changed(self, _index: int) -> None:
        is_adv = self._is_advanced_ast_tab_active()
        if is_adv:
            self.reset_vertical_proportions(ratio=0.5, show_feedback=False, animate=True)
        elif self._was_advanced_ast_active:
            self.reset_vertical_proportions(ratio=0.25, show_feedback=False, animate=True)
        self._was_advanced_ast_active = is_adv

    def reset_vertical_proportions(
        self,
        *,
        ratio: Optional[float] = None,
        show_feedback: bool = False,
        animate: bool = True,
    ) -> None:
        """Reset Bottom Calculation Parameters dock height to the target workspace ratio."""
        target = self._compute_vertical_target(ratio=ratio)
        if target is None:
            return
        self._transition_dock_proportions(v_target=target, animate=animate)

        if show_feedback:
            msg = tr("msg.layout_height_reset")
            self.statusBar().showMessage(msg, 2400)
            self.viewport.show_toast(msg, duration_ms=1700)

    def _on_resize_rebalance_timeout(self) -> None:
        self._apply_default_dock_proportions(animate=True)

    def _apply_default_dock_proportions(
        self,
        *,
        animate: bool = False,
        force_animate: bool = False,
    ) -> None:
        if self._rebalancing_docks:
            return
        h_targets = self._compute_horizontal_targets()
        v_target = self._compute_vertical_target()
        if not h_targets and v_target is None:
            return
        self._transition_dock_proportions(
            h_targets=h_targets,
            v_target=v_target,
            animate=animate,
            force_animate=force_animate,
        )
