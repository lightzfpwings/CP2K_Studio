# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform trimmed PyInstaller spec for CP2K Studio (Windows / Linux / macOS).

Produces a self-contained, slimmed desktop bundle:
- Keeps all bundled icons, startup template, external language packs (`zh_CN.json`),
  and the `color_packs` folder.
- Aggressively prunes unused Qt6 heavy modules (WebEngine, QML, Quick, Multimedia, 3D,
  Charts, Designer, Sql, Pdf, etc.) and unused VTK rendering/IO/MPI libraries while
  retaining VTK's core volumetric algorithms (`vtkImageResize`, `vtkFlyingEdges3D`,
  `vtkWindowedSincPolyDataFilter`).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent
SRC_DIR = ROOT / "src"
ICONS_DIR = SRC_DIR / "cp2k_studio" / "resources" / "icons"
TEMPLATES_DIR = SRC_DIR / "cp2k_studio" / "resources" / "templates"

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

# Platform-specific app icon
if IS_WIN:
    APP_ICON = str(ICONS_DIR / "cp2k-app-icon.ico")
elif IS_MAC:
    icns_cand = ROOT / "build" / "cp2k-app-icon.icns"
    APP_ICON = str(icns_cand) if icns_cand.is_file() else None
else:
    APP_ICON = None

# Bundled runtime data files
datas = [
    (str(ICONS_DIR), "cp2k_studio/resources/icons"),
    (str(TEMPLATES_DIR), "cp2k_studio/resources/templates"),
    (str(ROOT / "language_packs"), "language_packs"),
    (str(ROOT / "color_packs"), "color_packs"),
]

# Explicitly collect only the VTK modules actually used by cp2k_studio.core.volumetric
hiddenimports = [
    "cp2k_studio",
    "cp2k_studio.app",
    "cp2k_studio.cli",
    "cp2k_studio.cli.common",
    "cp2k_studio.cli.cmd_inp",
    "cp2k_studio.cli.cmd_templates",
    "cp2k_studio.cli.cmd_structure",
    "cp2k_studio.cli.cmd_volumetric",
    "cp2k_studio.cli.dispatcher",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPrintSupport",
    "PySide6.QtSvg",
    "vtkmodules.vtkCommonCore",
    "vtkmodules.vtkCommonDataModel",
    "vtkmodules.vtkCommonExecutionModel",
    "vtkmodules.vtkCommonMath",
    "vtkmodules.vtkCommonMisc",
    "vtkmodules.vtkCommonSystem",
    "vtkmodules.vtkCommonTransforms",
    "vtkmodules.vtkFiltersCore",
    "vtkmodules.vtkImagingCore",
    "vtkmodules.util.numpy_support",
    # Common ASE structure I/O format modules loaded dynamically by ase.io
    "ase.io.xyz",
    "ase.io.extxyz",
    "ase.io.cif",
    "ase.io.vasp",
    "ase.io.proteindatabank",
    "ase.io.xsf",
    "ase.io.cube",
    "ase.io.sdf",
    "ase.io.gromacs",
    "ase.io.gaussian",
    "ase.io.espresso",
    "ase.io.lammpsdata",
    "ase.io.dmol",
    "ase.io.castep",
    "ase.io.dftb",
]

excludes = [
    # Heavy unused Qt6 modules
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel",
    "PySide6.QtWebSockets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickControls2",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQml",
    "PySide6.QtQmlModels",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DAnimation",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtGraphs",
    "PySide6.QtGraphsWidgets",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtLocation",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSerialBus",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtNetworkAuth",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtStateMachine",
    "PySide6.QtTextToSpeech",
    "PySide6.QtSpatialAudio",
    "PySide6.QtHttpServer",
    "PySide6.QtDBus",
    "PySide6.QtUiTools",
    # Heavy unused VTK rendering / GUI / IO / Web / MPI modules
    "vtkmodules.all",
    "vtkmodules.qt",
    "vtkmodules.tk",
    "vtkmodules.wx",
    "vtkmodules.gtk",
    "vtkmodules.web",
    "vtkmodules.vtkRenderingCore",
    "vtkmodules.vtkRenderingOpenGL2",
    "vtkmodules.vtkRenderingUI",
    "vtkmodules.vtkRenderingFreeType",
    "vtkmodules.vtkRenderingVolume",
    "vtkmodules.vtkRenderingVolumeOpenGL2",
    "vtkmodules.vtkInteractionStyle",
    "vtkmodules.vtkInteractionWidgets",
    "vtkmodules.vtkViewsCore",
    "vtkmodules.vtkChartsCore",
    "vtkmodules.vtkIOXML",
    "vtkmodules.vtkIOLegacy",
    "vtkmodules.vtkIOImage",
    "vtkmodules.vtkIOGeometry",
    "vtkmodules.vtkIOParallel",
    # Heavy unrelated Python packages (keep scipy because ase.io requires scipy.integrate)
    "matplotlib",
    "tkinter",
    "_tkinter",
    "IPython",
    "jupyter",
    "notebook",
    "pytest",
    "pytestqt",
    "pyqtgraph",
    "pandas",
    "sympy",
    "PIL",
    "cv2",
    "torch",
]

a = Analysis(
    [str(ROOT / "packaging" / "launch_cp2k_studio.py")],
    pathex=[str(SRC_DIR)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)

# ----------------------------------------------------------------------
# Post-Analysis Binary & Data Pruning (strips unused Qt6 & VTK bloat)
# ----------------------------------------------------------------------
_PRUNE_QT_TOKENS = (
    "qt6webengine",
    "qt6quick",
    "qt6qml",
    "qt6multimedia",
    "qt63d",
    "qt6charts",
    "qt6datavisualization",
    "qt6graphs",
    "qt6designer",
    "qt6help",
    "qt6bluetooth",
    "qt6nfc",
    "qt6positioning",
    "qt6location",
    "qt6sensors",
    "qt6serial",
    "qt6sql",
    "qt6test",
    "qt6pdf",
    "qt6remoteobjects",
    "qt6scxml",
    "qt6statemachine",
    "qt6texttospeech",
    "qt6spatialaudio",
    "qt6httpserver",
    "qt6shadertools",
    "qt6virtualkeyboard",
    "qt6labs",
    "qtwebengineprocess",
    "qwebengine",
    "opengl32sw",
    "d3dcompiler",
    "ffmpeg",
    "avcodec",
    "avformat",
    "avutil",
    "swscale",
    "swresample",
)

_PRUNE_VTK_PREFIXES = (
    "vtkrendering",
    "vtkinteraction",
    "vtkviews",
    "vtkcharts",
    "vtkio",
    "vtkweb",
    "vtkgeovis",
    "vtkinfovis",
    "vtkparallel",
    "vtkaccelerators",
    "vtkdomains",
    "vtktesting",
    "vtkpythoncontext2d",
    "vtkfiltersmodeling",
    "vtkfiltersflowpaths",
    "vtkfiltershybrid",
    "vtkfiltersparallel",
    "vtkfilterstexture",
    "vtkfilterspoints",
    "vtkfiltersverdict",
    "vtkfiltersamr",
    "vtkfiltershypertree",
    "vtkfiltersimaging",
    "vtkfiltersstatistics",
    "vtkfilterssources",
    "vtkimaginghybrid",
    "vtkimagingmorphological",
    "vtkimagingstatistics",
    "vtkimagingstencil",
    "vtkimagingfourier",
    "vtkimagingmath",
    "vtkimagingsources",
    "vtkimagingcolor",
    "vtkgl2ps",
    "vtkglew",
    "vtkglad",
    "vtktheora",
    "vtkogg",
    "vtkproj",
    "vtksqlite",
    "vtkcgns",
    "vtkexodus",
    "vtknetcdf",
    "vtkhdf5",
    "vtkm",
    "libosmesa",
    "osmesa",
)

_PRUNE_DATA_SUBSTRINGS = (
    "pyside6/translations/",
    "pyside6/qml/",
    "pyside6/resources/qtwebengine",
    "pyside6/qt/translations/",
    "pyside6/qt/qml/",
    "pyside6/plugins/sqldrivers/",
    "pyside6/plugins/multimedia/",
    "pyside6/plugins/position/",
    "pyside6/plugins/sensors/",
    "pyside6/plugins/texttospeech/",
    "pyside6/plugins/designer/",
    "pyside6/plugins/qmltooling/",
    "pyside6/plugins/geoservices/",
    "pyside6/plugins/sceneparsers/",
    "pyside6/plugins/renderers/",
    "pyside6/plugins/renderplugins/",
    "pyside6/plugins/geometryloaders/",
    "pyside6/plugins/webview/",
    "pyside6/plugins/canbus/",
    "pyside6/plugins/networkinformation/",
    "ase/test/",
    "scipy/tests/",
    "numpy/tests/",
)


def _should_keep_binary(entry) -> bool:
    dest = str(entry[0]).replace("\\", "/").lower()
    base = os.path.basename(dest)
    for tok in _PRUNE_QT_TOKENS:
        if tok in base or tok in dest:
            return False
    for pref in _PRUNE_VTK_PREFIXES:
        if base.startswith(pref) or base.startswith(f"lib{pref}"):
            return False
    for sub in _PRUNE_DATA_SUBSTRINGS:
        if sub in dest:
            return False
    return True


def _should_keep_data(entry) -> bool:
    dest = str(entry[0]).replace("\\", "/").lower()
    if dest.endswith(".py") or dest.endswith(".pyi"):
        return False
    for sub in _PRUNE_DATA_SUBSTRINGS:
        if sub in dest:
            return False
    return True


a.binaries = [b for b in a.binaries if _should_keep_binary(b)]
a.datas = [d for d in a.datas if _should_keep_data(d)]
if hasattr(a, "symlinks"):
    a.symlinks = [s for s in a.symlinks if _should_keep_binary(s)]

pyz = PYZ(a.pure)

if IS_MAC:
    # macOS .app bundle is already a single drag-and-drop application package;
    # Apple/PyInstaller recommends onedir inside .app for instant launch & Gatekeeper speed.
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="CP2K_Studio",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=APP_ICON,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name="CP2K_Studio",
    )
    app = BUNDLE(
        coll,
        name="CP2K Studio.app",
        icon=APP_ICON,
        bundle_identifier="org.cp2kstudio.desktop",
        info_plist={
            "CFBundleName": "CP2K Studio",
            "CFBundleDisplayName": "CP2K Studio",
            "CFBundleShortVersionString": "0.3.0",
            "CFBundleVersion": "0.3.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        },
    )
else:
    # Windows & Linux: produce a single completely self-contained native executable (--onefile)
    # with zero exposed _internal/ folder and zero loose .py/.dll/.so files.
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="CP2K_Studio",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=APP_ICON,
    )
