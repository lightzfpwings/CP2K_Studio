"""High-DPI PNG/JPG/BMP and true vector PDF export helpers for Matte 3D canvases."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QMarginsF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter

from .matte_canvas import _Matte3DRendererMixin


def render_canvas_to_qimage(
    canvas: _Matte3DRendererMixin,
    output_width: int,
    output_height: int,
    *,
    scale: float = 2.0,
    background: str = "white",
    include_axes: bool = False,
    include_overlay: bool = False,
    include_cell: Optional[bool] = None,
) -> QImage:
    """Render a Matte 3D canvas into an offscreen QImage with symmetric white-margin expansion."""
    w = max(1, int(output_width))
    h = max(1, int(output_height))
    fmt = (
        QImage.Format.Format_ARGB32_Premultiplied
        if background == "transparent"
        else QImage.Format.Format_RGB32
    )
    img = QImage(w, h, fmt)
    if background == "transparent":
        img.fill(Qt.GlobalColor.transparent)
    else:
        img.fill(QColor("#FFFFFF"))
    painter = QPainter(img)
    try:
        canvas.render_export_scene(
            painter,
            w,
            h,
            scale=scale,
            background=background,
            include_axes=include_axes,
            include_overlay=include_overlay,
            include_cell=include_cell,
        )
    finally:
        painter.end()
    return img


def export_canvas_to_file(
    canvas: _Matte3DRendererMixin,
    file_path: str | Path,
    *,
    title: str = "CP2K Studio Structure",
    fmt: str,
    output_width: int,
    output_height: int,
    scale: float = 2.0,
    background: str = "white",
    include_axes: bool = False,
    include_overlay: bool = False,
    include_cell: Optional[bool] = None,
    jpg_quality: int = 95,
) -> Path:
    """Export a Matte 3D canvas to PNG, JPG, BMP, or true vector PDF."""
    dest = Path(file_path)
    fmt_norm = fmt.strip().lower().lstrip(".")
    if fmt_norm == "jpeg":
        fmt_norm = "jpg"
    if fmt_norm not in ("png", "jpg", "bmp", "pdf"):
        raise ValueError(f"Unsupported export format: {fmt}")

    w = max(1, int(output_width))
    h = max(1, int(output_height))
    effective_bg = background if (background != "transparent" or fmt_norm in ("png", "pdf")) else "white"
    dest.parent.mkdir(parents=True, exist_ok=True)

    if fmt_norm == "pdf":
        pdf_dpi = 96
        page_w_pt = (w / float(pdf_dpi)) * 72.0
        page_h_pt = (h / float(pdf_dpi)) * 72.0
        writer = QPdfWriter(str(dest))
        writer.setTitle(title or "CP2K Studio Structure")
        writer.setCreator("CP2K Studio")
        writer.setResolution(pdf_dpi)
        writer.setPageLayout(
            QPageLayout(
                QPageSize(QSizeF(page_w_pt, page_h_pt), QPageSize.Unit.Point),
                QPageLayout.Orientation.Portrait,
                QMarginsF(0.0, 0.0, 0.0, 0.0),
                QPageLayout.Unit.Point,
            )
        )
        painter = QPainter(writer)
        try:
            dev_w = max(1, writer.width())
            dev_h = max(1, writer.height())
            if dev_w != w or dev_h != h:
                painter.scale(dev_w / float(w), dev_h / float(h))
            canvas.render_export_scene(
                painter,
                w,
                h,
                scale=scale,
                background=effective_bg,
                include_axes=include_axes,
                include_overlay=include_overlay,
                include_cell=include_cell,
            )
        finally:
            painter.end()
        if not dest.is_file() or dest.stat().st_size == 0:
            raise OSError(f"Failed to write PDF file: {dest}")
        return dest

    img = render_canvas_to_qimage(
        canvas,
        w,
        h,
        scale=scale,
        background=effective_bg,
        include_axes=include_axes,
        include_overlay=include_overlay,
        include_cell=include_cell,
    )
    qt_fmt = {"png": "PNG", "jpg": "JPEG", "bmp": "BMP"}[fmt_norm]
    quality = int(jpg_quality) if fmt_norm == "jpg" else -1
    if not img.save(str(dest), qt_fmt, quality):
        raise OSError(f"Failed to write {qt_fmt} image: {dest}")
    return dest
