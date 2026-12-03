"""Cross-platform helper script to prepare icons, run PyInstaller, smoke-test, and archive release artifacts."""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC_FILE = ROOT / "packaging" / "cp2k_studio.spec"
ICON_SVG = ROOT / "src" / "cp2k_studio" / "resources" / "icons" / "cp2k-app-icon.svg"
EXAMPLES_DIR = ROOT / "Examples"


def _render_icon_png(dest: Path, size: int) -> None:
    """Render `cp2k-app-icon.svg` to a crisp PNG of `size x size` using PySide6 QtSvg."""
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    code = (
        "from PySide6.QtCore import Qt\n"
        "from PySide6.QtGui import QGuiApplication, QPainter, QPixmap\n"
        "from PySide6.QtSvg import QSvgRenderer\n"
        "app = QGuiApplication([])\n"
        f"r = QSvgRenderer({str(ICON_SVG)!r})\n"
        "assert r.isValid()\n"
        f"pm = QPixmap({size}, {size})\n"
        "pm.fill(Qt.GlobalColor.transparent)\n"
        "p = QPainter(pm)\n"
        "p.setRenderHint(QPainter.RenderHint.Antialiasing, True)\n"
        "p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)\n"
        "r.render(p)\n"
        "p.end()\n"
        f"assert pm.save({str(dest)!r}, 'PNG')\n"
    )
    subprocess.run([sys.executable, "-B", "-c", code], check=True, env=env)


def _prepare_macos_icns() -> Path:
    build_dir = ROOT / "build"
    iconset = build_dir / "cp2k-app-icon.iconset"
    if iconset.exists():
        shutil.rmtree(iconset)
    iconset.mkdir(parents=True, exist_ok=True)
    for sz in (16, 32, 128, 256, 512):
        _render_icon_png(iconset / f"icon_{sz}x{sz}.png", sz)
        _render_icon_png(iconset / f"icon_{sz}x{sz}@2x.png", sz * 2)
    icns_out = build_dir / "cp2k-app-icon.icns"
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(icns_out)], check=True)
    return icns_out


def _smoke_test_binary(exe_path: Path) -> None:
    """Verify the frozen executable boots cleanly, loads assets/VTK/ASE, and constructs MainWindow."""
    if not exe_path.is_file():
        raise FileNotFoundError(f"Expected frozen executable not found: {exe_path}")
    smoke_out = ROOT / "build" / "smoke_result.txt"
    smoke_out.parent.mkdir(parents=True, exist_ok=True)
    if smoke_out.exists():
        smoke_out.unlink()

    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["CP2K_STUDIO_SMOKE_TEST"] = "1"
    env["CP2K_STUDIO_SMOKE_OUT"] = str(smoke_out)
    res = subprocess.run(
        [str(exe_path)],
        capture_output=True,
        text=True,
        timeout=150,
        env=env,
    )
    file_out = smoke_out.read_text(encoding="utf-8").strip() if smoke_out.is_file() else ""
    print("SMOKE_FILE:", file_out)
    if res.stdout.strip():
        print("SMOKE_STDOUT:", res.stdout.strip())
    if res.stderr.strip():
        print("SMOKE_STDERR:", res.stderr.strip())
    if res.returncode != 0 or "SMOKE_OK" not in (file_out + res.stdout):
        raise RuntimeError(f"Frozen binary smoke test failed (exit={res.returncode})")


def _copy_examples(dest_dir: Path) -> None:
    if not EXAMPLES_DIR.is_dir():
        raise FileNotFoundError(f"Examples directory not found: {EXAMPLES_DIR}")
    shutil.copytree(EXAMPLES_DIR, dest_dir / "Examples")


def _assert_clean_release_tree(stage_root: Path) -> None:
    """Verify no _internal/ directory or stray .py source files leak into the release archive."""
    for p in stage_root.rglob("*"):
        rel = p.relative_to(stage_root).as_posix()
        if "_internal" in p.parts:
            raise RuntimeError(f"Unexpected _internal directory leaked into release: {rel}")
        if p.is_file() and p.suffix.lower() in (".py", ".pyc", ".pyo"):
            raise RuntimeError(f"Unexpected raw Python file leaked into release: {rel}")


def _package_windows(version: str, release_dir: Path) -> Path:
    exe = ROOT / "dist" / "CP2K_Studio.exe"
    _smoke_test_binary(exe)

    stage = ROOT / "build" / "win_stage"
    if stage.exists():
        shutil.rmtree(stage)
    pkg_root = stage / "CP2K_Studio"
    pkg_root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(exe, pkg_root / "CP2K_Studio.exe")
    _copy_examples(pkg_root)
    _assert_clean_release_tree(pkg_root)

    out_zip = release_dir / f"CP2K_Studio-{version}-windows-x64.zip"
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for f in sorted(pkg_root.rglob("*")):
            if f.is_file():
                zf.write(f, arcname=f.relative_to(stage))
    return out_zip


def _package_linux(version: str, release_dir: Path) -> list[Path]:
    exe = ROOT / "dist" / "CP2K_Studio"
    _smoke_test_binary(exe)
    artifacts: list[Path] = []

    # 1. Clean portable tar.gz containing ONLY the single self-contained binary + Examples/
    stage = ROOT / "build" / "linux_stage"
    if stage.exists():
        shutil.rmtree(stage)
    pkg_root = stage / "CP2K_Studio"
    pkg_root.mkdir(parents=True, exist_ok=True)
    dest_exe = pkg_root / "CP2K_Studio"
    shutil.copy2(exe, dest_exe)
    dest_exe.chmod(0o755)
    _copy_examples(pkg_root)
    _assert_clean_release_tree(pkg_root)

    out_tgz = release_dir / f"CP2K_Studio-{version}-linux-x64.tar.gz"
    with tarfile.open(out_tgz, "w:gz") as tf:
        tf.add(pkg_root, arcname="CP2K_Studio")
    artifacts.append(out_tgz)

    # 2. Single-file AppImage if appimagetool is available on PATH
    appimagetool = shutil.which("appimagetool") or shutil.which("appimagetool-x86_64.AppImage")
    if appimagetool:
        appdir = ROOT / "build" / "CP2K_Studio.AppDir"
        if appdir.exists():
            shutil.rmtree(appdir)
        usr_bin = appdir / "usr" / "bin"
        usr_bin.mkdir(parents=True, exist_ok=True)
        shutil.copy2(exe, usr_bin / "CP2K_Studio")
        (usr_bin / "CP2K_Studio").chmod(0o755)
        _copy_examples(appdir / "usr" / "share" / "cp2k-studio")
        icon_png = appdir / "cp2k-studio.png"
        _render_icon_png(icon_png, 256)
        (appdir / ".DirIcon").symlink_to("cp2k-studio.png")
        apprun = appdir / "AppRun"
        apprun.write_text(
            "#!/bin/sh\n"
            'HERE="$(dirname "$(readlink -f "${0}")")"\n'
            'exec "${HERE}/usr/bin/CP2K_Studio" "$@"\n',
            encoding="utf-8",
            newline="\n",
        )
        apprun.chmod(0o755)
        (appdir / "cp2k-studio.desktop").write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=CP2K Studio\n"
            "Comment=Structure-First Desktop Workbench for CP2K\n"
            "Exec=CP2K_Studio\n"
            "Icon=cp2k-studio\n"
            "Categories=Science;Chemistry;Physics;\n"
            "Terminal=false\n",
            encoding="utf-8",
            newline="\n",
        )
        out_appimage = release_dir / f"CP2K_Studio-{version}-linux-x64.AppImage"
        env = dict(os.environ)
        env["ARCH"] = "x86_64"
        env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
        subprocess.run([appimagetool, str(appdir), str(out_appimage)], check=True, env=env)
        artifacts.append(out_appimage)

    return artifacts


def _package_macos(version: str, release_dir: Path) -> Path:
    app_bundle = ROOT / "dist" / "CP2K Studio.app"
    exe = app_bundle / "Contents" / "MacOS" / "CP2K_Studio"
    _smoke_test_binary(exe)
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"

    # Stage clean DMG folder with CP2K Studio.app, /Applications symlink, and Examples/
    dmg_stage = ROOT / "build" / "dmg_stage"
    if dmg_stage.exists():
        shutil.rmtree(dmg_stage)
    dmg_stage.mkdir(parents=True, exist_ok=True)
    shutil.copytree(app_bundle, dmg_stage / "CP2K Studio.app", symlinks=True)
    (dmg_stage / "Applications").symlink_to("/Applications")
    _copy_examples(dmg_stage)

    out_dmg = release_dir / f"CP2K_Studio-{version}-macos-{arch}.dmg"
    if out_dmg.exists():
        out_dmg.unlink()
    subprocess.run(
        [
            "hdiutil",
            "create",
            "-volname",
            "CP2K Studio",
            "-srcfolder",
            str(dmg_stage),
            "-ov",
            "-format",
            "UDZO",
            str(out_dmg),
        ],
        check=True,
    )
    return out_dmg


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & package CP2K Studio release bundle.")
    parser.add_argument("--version", default="v0.3.0", help="Release tag/version label (e.g. v0.3.0).")
    parser.add_argument(
        "--output-dir",
        default=str(ROOT / "release_artifacts"),
        help="Destination folder for packaged archives.",
    )
    args = parser.parse_args()

    release_dir = Path(args.output_dir).resolve()
    release_dir.mkdir(parents=True, exist_ok=True)

    if sys.platform == "darwin":
        _prepare_macos_icns()

    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", str(SPEC_FILE)],
        check=True,
        cwd=str(ROOT),
    )

    if sys.platform == "win32":
        arts = [_package_windows(args.version, release_dir)]
    elif sys.platform == "darwin":
        arts = [_package_macos(args.version, release_dir)]
    else:
        arts = _package_linux(args.version, release_dir)

    for art in arts:
        size_mb = art.stat().st_size / (1024 * 1024)
        print(f"ARTIFACT_READY: {art.name} ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
