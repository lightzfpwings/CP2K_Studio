"""Cross-vendor GPU detection and safe OpenGL surface configuration for CP2K Studio.

Supports:
- Intel integrated GPUs (UHD / Iris Xe / Arc Graphics) and discrete GPUs (Intel Arc A/B series)
- AMD integrated GPUs (Radeon Vega / 680M / 780M / 890M) and discrete GPUs (Radeon RX / Pro)
- NVIDIA discrete GPUs (GeForce / RTX / GTX / Quadro)
- Graceful automatic fallback to Qt CPU Raster on headless, Remote Desktop, or software GL 1.1 drivers
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Literal, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

RenderMode = Literal["auto", "opengl", "software"]
VendorFamily = Literal["intel", "amd", "nvidia", "software", "other"]
AdapterTier = Literal["integrated", "discrete", "software", "unknown"]

_GL_VENDOR = 0x1F00
_GL_RENDERER = 0x1F01
_GL_VERSION = 0x1F02


@dataclass(frozen=True)
class GPUInfo:
    """Classified runtime graphics adapter details reported by the active rendering context."""

    backend: Literal["opengl", "software"]
    vendor_raw: str = ""
    renderer_raw: str = ""
    version_raw: str = ""
    vendor_family: VendorFamily = "software"
    adapter_tier: AdapterTier = "software"
    major_version: int = 0
    minor_version: int = 0
    samples: int = 0
    hardware_accelerated: bool = False

    @property
    def short_label(self) -> str:
        if self.backend == "software" or not self.renderer_raw:
            return "Software CPU Raster"
        ver = f"OpenGL {self.major_version}.{self.minor_version}" if self.major_version > 0 else "OpenGL"
        return f"{self.renderer_raw} ({ver})"


def _parse_gl_version(version_str: str) -> Tuple[int, int]:
    m = re.search(r"(\d+)\.(\d+)", version_str or "")
    if not m:
        return (0, 0)
    return (int(m.group(1)), int(m.group(2)))


def classify_gl_adapter(
    vendor: str,
    renderer: str,
    version: str,
    *,
    samples: int = 0,
) -> GPUInfo:
    """Classify an OpenGL adapter across Intel/AMD/NVIDIA integrated & discrete GPUs."""
    v_low = (vendor or "").strip().lower()
    r_low = (renderer or "").strip().lower()
    combined = f"{v_low} {r_low}"
    major, minor = _parse_gl_version(version)

    # Detect broken/generic software OpenGL drivers (e.g. Windows GDI Generic 1.1, llvmpipe, SwiftShader)
    software_markers = (
        "gdi generic",
        "llvmpipe",
        "softpipe",
        "swrast",
        "swiftshader",
        "microsoft basic render",
        "mesa offscreen",
    )
    if any(tok in combined for tok in software_markers) or (major > 0 and major < 2):
        return GPUInfo(
            backend="opengl",
            vendor_raw=vendor.strip(),
            renderer_raw=renderer.strip(),
            version_raw=version.strip(),
            vendor_family="software",
            adapter_tier="software",
            major_version=major,
            minor_version=minor,
            samples=samples,
            hardware_accelerated=False,
        )

    vendor_family: VendorFamily = "other"
    adapter_tier: AdapterTier = "unknown"

    if any(tok in combined for tok in ("nvidia", "geforce", "quadro", "rtx", "gtx", "tesla")):
        vendor_family = "nvidia"
        adapter_tier = "discrete"
    elif any(tok in combined for tok in ("amd", "ati ", "ati technologies", "radeon")):
        vendor_family = "amd"
        # Distinguish AMD integrated APUs (780M/680M/890M/Vega/generic Radeon(TM) Graphics) vs discrete RX/Pro/W
        if re.search(r"\brx\s*\d|\bpro\s+w|\bfirepro\b|\binstinct\b|\bradeon\s+vii\b", r_low):
            adapter_tier = "discrete"
        elif any(
            tok in r_low
            for tok in ("vega", "780m", "760m", "740m", "680m", "660m", "890m", "880m", "610m", "radeon(tm) graphics", "radeon graphics", "apu")
        ):
            adapter_tier = "integrated"
        else:
            adapter_tier = "discrete"
    elif any(tok in combined for tok in ("intel", "iris", "uhd", "hd graphics", "arc")):
        vendor_family = "intel"
        # Intel Arc A-series / B-series are discrete GPUs; UHD / Iris Xe / Arc Graphics (Meteor/Lunar Lake) are iGPUs
        if re.search(r"\barc(?:\(tm\))?\s+[ab]\d{3}", r_low):
            adapter_tier = "discrete"
        else:
            adapter_tier = "integrated"

    return GPUInfo(
        backend="opengl",
        vendor_raw=vendor.strip(),
        renderer_raw=renderer.strip(),
        version_raw=version.strip(),
        vendor_family=vendor_family,
        adapter_tier=adapter_tier,
        major_version=major,
        minor_version=minor,
        samples=samples,
        hardware_accelerated=True,
    )


def software_gpu_info(reason: str = "") -> GPUInfo:
    return GPUInfo(
        backend="software",
        vendor_raw="Qt Raster",
        renderer_raw=reason or "Software CPU Raster",
        version_raw="",
        vendor_family="software",
        adapter_tier="software",
        hardware_accelerated=False,
    )


def build_safe_opengl_format(*, samples: int = 4) -> QSurfaceFormat:
    """Create a cross-vendor OpenGL QSurfaceFormat safe for Intel/AMD/NVIDIA iGPUs & dGPUs.

    Uses `NoProfile` (Compatibility-friendly) rather than CoreProfile so Qt's QPainter OpenGL2
    paint engine works reliably across Intel UHD/Iris Xe/Arc, AMD Radeon iGPU/RX, and NVIDIA GPUs.
    """
    fmt = QSurfaceFormat()
    fmt.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.NoProfile)
    fmt.setSwapBehavior(QSurfaceFormat.SwapBehavior.DoubleBuffer)
    fmt.setDepthBufferSize(24)
    fmt.setStencilBufferSize(8)
    fmt.setSamples(max(0, samples))
    return fmt


def is_headless_platform() -> bool:
    plat = os.environ.get("QT_QPA_PLATFORM", "").strip().lower()
    return plat in ("offscreen", "minimal", "vnc")


def configure_qt_graphics() -> None:
    """Configure Qt application attributes and default OpenGL format prior to QApplication creation.

    Safe to call idempotently before creating `QApplication`. Enables shared OpenGL contexts
    (prevents context loss when docking/undocking on AMD Adrenalin and Intel Windows drivers)
    and installs the 4x MSAA cross-vendor OpenGL surface format.
    """
    if is_headless_platform():
        return
    if QApplication.instance() is None:
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    QSurfaceFormat.setDefaultFormat(build_safe_opengl_format(samples=4))


def query_active_gl_info(context) -> GPUInfo:
    """Inspect a live, bound `QOpenGLContext` and return its classified `GPUInfo`."""
    if context is None or not context.isValid():
        return software_gpu_info("Invalid OpenGL Context")
    try:
        funcs = context.functions()
        vendor = str(funcs.glGetString(_GL_VENDOR) or "")
        renderer = str(funcs.glGetString(_GL_RENDERER) or "")
        version = str(funcs.glGetString(_GL_VERSION) or "")
        samples = int(context.format().samples())
        return classify_gl_adapter(vendor, renderer, version, samples=samples)
    except Exception:
        return software_gpu_info("OpenGL Probe Failed")
