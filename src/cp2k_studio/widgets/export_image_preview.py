"""Export geometry calculation, options models, and live framing preview widget."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QWidget

from cp2k_studio.core.i18n import tr

@dataclass(frozen=True)
class ExportGeometry:
    """Computed output dimensions and symmetric white-margin layout."""

    base_width: int
    base_height: int
    output_width: int
    output_height: int
    render_scale: float
    content_width: float
    content_height: float
    margin_x: float
    margin_y: float


@dataclass
class ImageExportOptions:
    """User-selected export parameters for structure image rendering."""

    fmt: str = "png"  # "png" | "jpg" | "bmp" | "pdf"
    scale: float = 2.0
    size_mode: str = "viewport"  # "viewport" | "aspect" | "resolution"
    aspect_w: float = 4.0
    aspect_h: float = 3.0
    output_width: int = 1440
    output_height: int = 1080
    background: str = "white"  # "white" | "theme" | "transparent"
    include_cell: Optional[bool] = None
    include_axes: bool = False
    include_overlay: bool = False
    jpg_quality: int = 95


_ASPECT_PRESETS: List[Tuple[str, Optional[Tuple[float, float]]]] = [
    ("1 : 1", (1.0, 1.0)),
    ("4 : 3", (4.0, 3.0)),
    ("3 : 2", (3.0, 2.0)),
    ("16 : 9", (16.0, 9.0)),
    ("16 : 10", (16.0, 10.0)),
    ("2 : 1", (2.0, 1.0)),
    ("3 : 4", (3.0, 4.0)),
    ("9 : 16", (9.0, 16.0)),
    ("custom", None),
]

_FORMAT_ITEMS: List[Tuple[str, str]] = [
    ("PNG (.png)", "png"),
    ("JPEG (.jpg)", "jpg"),
    ("BMP (.bmp)", "bmp"),
    ("PDF (.pdf)", "pdf"),
]


def compute_export_geometry(
    base_width: int,
    base_height: int,
    *,
    scale: float = 2.0,
    size_mode: str = "viewport",
    aspect_w: float = 4.0,
    aspect_h: float = 3.0,
    custom_width: Optional[int] = None,
    custom_height: Optional[int] = None,
) -> ExportGeometry:
    """Compute final export pixel dimensions and white-margin padding.

    Guarantee:
    - In ``viewport`` mode: ``out = round(base * scale)``, ``render_scale = scale``.
    - In ``aspect`` mode: keeps the entire base viewport intact (``render_scale = scale``)
      and expands whichever axis is needed to match ``aspect_w : aspect_h`` as white margins.
    - In ``resolution`` mode: ``render_scale = min(scale, out_w / base_w, out_h / base_h)``,
      so any extra width/height beyond ``base * scale`` becomes pure symmetric white margins
      without resizing or distorting the molecular structure.
    """
    bw = max(1, int(base_width))
    bh = max(1, int(base_height))
    sc = max(0.25, float(scale))

    if size_mode == "aspect":
        if custom_width is not None and custom_height is not None:
            out_w = max(1, int(custom_width))
            out_h = max(1, int(custom_height))
            render_s = min(sc, out_w / bw, out_h / bh)
        else:
            target_ratio = max(0.05, float(aspect_w)) / max(0.05, float(aspect_h))
            base_ratio = bw / bh
            if target_ratio >= base_ratio:
                logical_h = float(bh)
                logical_w = logical_h * target_ratio
            else:
                logical_w = float(bw)
                logical_h = logical_w / target_ratio
            out_w = max(1, round(logical_w * sc))
            out_h = max(1, round(logical_h * sc))
            render_s = sc
    elif size_mode == "resolution":
        out_w = max(1, int(custom_width if custom_width is not None else round(bw * sc)))
        out_h = max(1, int(custom_height if custom_height is not None else round(bh * sc)))
        render_s = min(sc, out_w / bw, out_h / bh)
    else:
        out_w = max(1, round(bw * sc))
        out_h = max(1, round(bh * sc))
        render_s = sc

    content_w = bw * render_s
    content_h = bh * render_s
    margin_x = max(0.0, (out_w - content_w) * 0.5)
    margin_y = max(0.0, (out_h - content_h) * 0.5)
    return ExportGeometry(
        base_width=bw,
        base_height=bh,
        output_width=out_w,
        output_height=out_h,
        render_scale=render_s,
        content_width=content_w,
        content_height=content_h,
        margin_x=margin_x,
        margin_y=margin_y,
    )


class _ExportPreviewWidget(QFrame):
    """Live thumbnail preview displaying the structure sheet and white-margin expansion."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 270)
        self._pixmap: Optional[QPixmap] = None
        self._geom: Optional[ExportGeometry] = None
        self._transparent = False

    def set_preview(
        self,
        image: QImage,
        geom: ExportGeometry,
        *,
        transparent: bool = False,
    ) -> None:
        self._pixmap = QPixmap.fromImage(image)
        self._geom = geom
        self._transparent = transparent
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        painter.fillRect(rect, QColor("#E9E5DD"))
        painter.setPen(QPen(QColor("#D6D0C6"), 1.0))
        painter.drawRoundedRect(rect, 6.0, 6.0)

        if self._pixmap is None or self._pixmap.isNull() or self._geom is None:
            return

        pad = 16.0
        avail_w = max(16.0, rect.width() - 2.0 * pad)
        avail_h = max(16.0, rect.height() - 2.0 * pad)
        pw = float(self._pixmap.width())
        ph = float(self._pixmap.height())
        fit = min(avail_w / max(1.0, pw), avail_h / max(1.0, ph))
        dw = pw * fit
        dh = ph * fit
        dx = rect.center().x() - dw * 0.5
        dy = rect.center().y() - dh * 0.5
        sheet = QRectF(dx, dy, dw, dh)

        # Subtle checkerboard behind transparent PNG previews
        if self._transparent:
            tile = 8
            painter.save()
            painter.setClipRect(sheet)
            c1, c2 = QColor("#FFFFFF"), QColor("#E2E4E6")
            x0, y0 = int(sheet.left()), int(sheet.top())
            x1, y1 = int(sheet.right()) + tile, int(sheet.bottom()) + tile
            for row, yy in enumerate(range(y0, y1, tile)):
                for col, xx in enumerate(range(x0, x1, tile)):
                    painter.fillRect(xx, yy, tile, tile, c1 if (row + col) % 2 == 0 else c2)
            painter.restore()

        painter.drawPixmap(sheet, self._pixmap, QRectF(0.0, 0.0, pw, ph))

        # Faint inner dashed guide showing where extra white margin was added (preview only)
        if self._geom.margin_x >= 1.0 or self._geom.margin_y >= 1.0:
            sx = dw / max(1.0, float(self._geom.output_width))
            sy = dh / max(1.0, float(self._geom.output_height))
            inner = QRectF(
                dx + self._geom.margin_x * sx,
                dy + self._geom.margin_y * sy,
                self._geom.content_width * sx,
                self._geom.content_height * sy,
            )
            guide_pen = QPen(QColor(30, 91, 88, 90), 1.0, Qt.PenStyle.DashLine)
            painter.setPen(guide_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(inner)

        # Crisp outer frame of the exported image
        painter.setPen(QPen(QColor("#BDB6AA"), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(sheet)
