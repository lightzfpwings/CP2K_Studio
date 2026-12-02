"""Build minimal standalone `cp2ktool` bundles (2 files: cp2ktool + presets.ini) and zero-dep Python wheel.

Sources directly from `src/cp2k_studio/tools/` (pure Python stdlib, zero GUI/scientific deps):
    python scripts/build_cp2ktool_bundle.py --nuitka       # Recommended (Linux): native ELF binary + presets.ini
    python scripts/build_cp2ktool_bundle.py --wheel        # Pure-Python zero-dependency cp2k-tools .whl
    python scripts/build_cp2ktool_bundle.py                # Lightweight portable zipapp (cp2ktool + presets.ini)
    python scripts/build_cp2ktool_bundle.py --pyinstaller  # Legacy PyInstaller standalone binary
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_TOOLS = ROOT / "src" / "cp2k_studio" / "tools"
ROOT_PRESETS = ROOT / "presets.ini"
BUILTIN_PRESETS = SRC_TOOLS / "defaults" / "presets.ini"
DIST_DIR = ROOT / "dist"

STANDALONE_PYPROJECT = """[build-system]
requires = ["setuptools>=61.0"]
build-backend = "setuptools.build_meta"

[project]
name = "cp2k-tools"
version = "{version}"
description = "Zero-dependency CP2K input parser, preprocessor, formatter, validator, and preset engine"
requires-python = ">=3.8"
license = {{ text = "MIT" }}
keywords = ["cp2k", "computational-chemistry", "dft", "input-parser", "formatter", "linter"]
dependencies = []

[project.scripts]
cp2ktool = "cp2k_tools.cli:main"

[tool.setuptools.packages.find]
where = ["src"]

[tool.setuptools.package-data]
cp2k_tools = ["defaults/*.ini"]
"""


def _read_tools_version() -> str:
    for line in (SRC_TOOLS / "__init__.py").read_text(encoding="utf-8").splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return "0.1.0"


def sync_default_presets() -> None:
    """Ensure built-in defaults/presets.ini stays identical to root presets.ini."""
    BUILTIN_PRESETS.parent.mkdir(parents=True, exist_ok=True)
    if ROOT_PRESETS.is_file():
        shutil.copy2(str(ROOT_PRESETS), str(BUILTIN_PRESETS))
    elif BUILTIN_PRESETS.is_file():
        shutil.copy2(str(BUILTIN_PRESETS), str(ROOT_PRESETS))


def _stage_standalone_pkg(dest_src_dir: Path) -> Path:
    """Copy `src/cp2k_studio/tools` as a standalone zero-dep `cp2k_tools` package (uses relative imports)."""
    pkg_dir = dest_src_dir / "cp2k_tools"
    shutil.copytree(
        SRC_TOOLS,
        pkg_dir,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    return pkg_dir


def _package_release_dir(built_bin: Path, exe_name: str, os_tag: str, arch_tag: str) -> Path:
    """Package ONLY the compiled binary and presets.ini (2 files total) into a clean archive."""
    release_dir = DIST_DIR / f"CP2K_Tools-{os_tag}-{arch_tag}"
    if release_dir.exists():
        shutil.rmtree(release_dir)
    release_dir.mkdir(parents=True, exist_ok=True)

    dst_bin = release_dir / exe_name
    shutil.copy2(str(built_bin), str(dst_bin))
    if os_tag != "windows":
        try:
            dst_bin.chmod(dst_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except OSError:
            pass

    shutil.copy2(str(ROOT_PRESETS), str(release_dir / "presets.ini"))

    if os_tag == "windows":
        archive = DIST_DIR / f"CP2K_Tools-{os_tag}-{arch_tag}.zip"
        if archive.exists():
            archive.unlink()
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(release_dir.iterdir()):
                zf.write(item, arcname=f"CP2K_Tools/{item.name}")
    else:
        archive = DIST_DIR / f"CP2K_Tools-{os_tag}-{arch_tag}.tar.gz"
        if archive.exists():
            archive.unlink()
        with tarfile.open(archive, "w:gz") as tf:
            for item in sorted(release_dir.iterdir()):
                info = tf.gettarinfo(str(item), arcname=f"CP2K_Tools/{item.name}")
                info.mode = 0o755 if item.name == exe_name else 0o644
                with item.open("rb") as fh:
                    tf.addfile(info, fh)

    print(f"[OK] Standalone release directory : {release_dir}")
    print(f"[OK] Standalone release archive   : {archive}")
    return archive


def build_portable_pyz() -> Path:
    """Build a minimal 2-file portable bundle (cp2ktool + presets.ini) using Python zipapp."""
    sync_default_presets()
    bundle_dir = DIST_DIR / "CP2K_Tools_portable"
    if bundle_dir.exists():
        shutil.rmtree(bundle_dir)
    bundle_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "stage"
        stage.mkdir()
        _stage_standalone_pkg(stage)
        (stage / "__main__.py").write_text(
            "import sys\nfrom cp2k_tools.cli import main\nsys.exit(main())\n",
            encoding="utf-8",
            newline="\n",
        )
        target_pyz = bundle_dir / "cp2ktool"
        zipapp.create_archive(
            source=stage,
            target=target_pyz,
            interpreter="/usr/bin/env python3",
            compressed=True,
        )
        try:
            target_pyz.chmod(target_pyz.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except OSError:
            pass

    shutil.copy2(str(ROOT_PRESETS), str(bundle_dir / "presets.ini"))

    archive_path = DIST_DIR / "CP2K_Tools-portable-pyz.tar.gz"
    if archive_path.exists():
        archive_path.unlink()
    with tarfile.open(archive_path, "w:gz") as tf:
        for item in sorted(bundle_dir.iterdir()):
            info = tf.gettarinfo(str(item), arcname=f"CP2K_Tools/{item.name}")
            info.mode = 0o755 if item.name == "cp2ktool" else 0o644
            with item.open("rb") as fh:
                tf.addfile(info, fh)

    print(f"[OK] Portable zipapp bundle directory : {bundle_dir}")
    print(f"[OK] Portable zipapp archive          : {archive_path}")
    return archive_path


def build_nuitka_bundle() -> Path:
    """Compile cp2k_studio.tools (staged as standalone cp2k_tools) to C/C++ native ELF via Nuitka."""
    sync_default_presets()
    is_win = os.name == "nt"
    exe_name = "cp2ktool.exe" if is_win else "cp2ktool"
    os_tag = "windows" if is_win else platform.system().lower()
    arch_tag = platform.machine().lower() or "x86_64"

    out_dir = ROOT / "build" / "nuitka_cp2ktool"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        stage_src = Path(tmp) / "src"
        stage_src.mkdir()
        pkg_dir = _stage_standalone_pkg(stage_src)
        staged_presets = pkg_dir / "defaults" / "presets.ini"

        launcher = out_dir / "_nuitka_entry.py"
        launcher.write_text(
            "import sys\nfrom cp2k_tools.cli import main\nif __name__ == '__main__':\n    sys.exit(main())\n",
            encoding="utf-8",
            newline="\n",
        )

        env = os.environ.copy()
        env["PYTHONPATH"] = str(stage_src) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")

        cmd = [
            sys.executable,
            "-m",
            "nuitka",
            "--onefile",
            "--standalone",
            "--assume-yes-for-downloads",
            "--remove-output",
            f"--output-dir={out_dir}",
            f"--output-filename={exe_name}",
            "--include-package=cp2k_tools",
            f"--include-data-files={staged_presets}=cp2k_tools/defaults/presets.ini",
            "--nofollow-import-to=unittest,pytest,tkinter,doctest,pdb,pydoc",
            str(launcher),
        ]
        subprocess.run(cmd, cwd=str(ROOT), env=env, check=True)

    built_bin = out_dir / exe_name
    if not built_bin.is_file():
        raise FileNotFoundError(f"Expected Nuitka output not found: {built_bin}")
    return _package_release_dir(built_bin, exe_name, os_tag, arch_tag)


def build_wheel_package() -> Path:
    """Build a pure-Python zero-dependency `cp2k-tools` wheel (.whl) from `src/cp2k_studio/tools`."""
    sync_default_presets()
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    version = _read_tools_version()

    with tempfile.TemporaryDirectory() as tmp:
        stage_root = Path(tmp) / "pkg"
        stage_src = stage_root / "src"
        stage_src.mkdir(parents=True)
        _stage_standalone_pkg(stage_src)
        (stage_root / "pyproject.toml").write_text(
            STANDALONE_PYPROJECT.format(version=version),
            encoding="utf-8",
            newline="\n",
        )
        wheel_dir = Path(tmp) / "wheel"
        wheel_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            "--no-deps",
            "--no-build-isolation",
            "-w",
            str(wheel_dir),
            str(stage_root),
        ]
        subprocess.run(cmd, cwd=str(stage_root), check=True)
        wheels = sorted(wheel_dir.glob("*.whl"))
        if not wheels:
            raise FileNotFoundError("Wheel build succeeded but no .whl file was found.")
        target = DIST_DIR / wheels[-1].name
        shutil.copy2(str(wheels[-1]), str(target))

    print(f"[OK] Python plugin wheel : {target}")
    return target


def build_pyinstaller_bundle() -> Path:
    """Build a standalone zero-Python release package using PyInstaller."""
    sync_default_presets()
    is_win = os.name == "nt"
    sep = ";" if is_win else ":"
    exe_name = "cp2ktool.exe" if is_win else "cp2ktool"
    os_tag = "windows" if is_win else platform.system().lower()
    arch_tag = platform.machine().lower() or "x86_64"

    spec_dir = ROOT / "build" / "pyinstaller_cp2ktool"
    spec_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        stage_src = Path(tmp) / "src"
        stage_src.mkdir()
        pkg_dir = _stage_standalone_pkg(stage_src)
        staged_presets = pkg_dir / "defaults" / "presets.ini"
        entry_script = pkg_dir / "__main__.py"

        env = os.environ.copy()
        if is_win:
            prefix = Path(sys.prefix)
            extra_bins = [str(p) for p in (prefix / "Library" / "bin", prefix / "DLLs", prefix) if p.is_dir()]
            if extra_bins:
                env["PATH"] = os.pathsep.join(extra_bins) + os.pathsep + env.get("PATH", "")

        cmd = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--onefile",
            "--clean",
            "--name",
            "cp2ktool",
            "--specpath",
            str(spec_dir),
            "--paths",
            str(stage_src),
            "--add-data",
            f"{staged_presets}{sep}cp2k_tools/defaults",
            str(entry_script),
        ]
        subprocess.run(cmd, cwd=str(ROOT), env=env, check=True)

    built_bin = DIST_DIR / exe_name
    if not built_bin.is_file():
        raise FileNotFoundError(f"Expected PyInstaller output not found: {built_bin}")
    return _package_release_dir(built_bin, exe_name, os_tag, arch_tag)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build standalone cp2ktool CLI bundles & zero-dep Python wheel.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--nuitka", action="store_true", help="Compile native standalone binary via Nuitka")
    mode.add_argument("--wheel", action="store_true", help="Build pure-Python zero-dep cp2k-tools .whl")
    mode.add_argument("--pyinstaller", action="store_true", help="Build standalone executable via PyInstaller")
    args = parser.parse_args()

    if args.nuitka:
        build_nuitka_bundle()
    elif args.wheel:
        build_wheel_package()
    elif args.pyinstaller:
        build_pyinstaller_bundle()
    else:
        build_portable_pyz()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
