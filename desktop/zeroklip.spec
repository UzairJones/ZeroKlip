# PyInstaller recipe for the Windows desktop app. Run it through desktop/build.ps1.
# One folder with two programs that share their files:
#   ZeroKlip.exe      the app, in its own window
#   zeroklip-cli.exe  the command line (restore a backup, reset a password, check the audit trail)
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

DESKTOP = Path(SPECPATH)
REPO = DESKTOP.parent
BACKEND = REPO / "backend"
sys.path.insert(0, str(BACKEND))
from zeroklip import __version__  # noqa: E402

datas = [
    (str(BACKEND / "zeroklip" / "desktop.html"), "zeroklip"),
    (str(BACKEND / "alembic.ini"), "."),
    (str(BACKEND / "migrations" / "env.py"), "migrations"),
    (str(BACKEND / "migrations" / "script.py.mako"), "migrations"),
    (str(REPO / "frontend" / "dist"), "frontend/dist"),
    (str(REPO / "LICENSE"), "."),
    (str(REPO / "NOTICE"), "."),
]
datas += [(str(path), "migrations/versions") for path in (BACKEND / "migrations" / "versions").glob("*.py")]


def version_info(name, description):
    numbers = tuple(int(part) for part in __version__.split(".")) + (0,)
    strings = {"CompanyName": "ZeroKlip", "FileDescription": description, "FileVersion": __version__,
               "InternalName": name, "OriginalFilename": f"{name}.exe", "ProductName": "ZeroKlip",
               "ProductVersion": __version__, "LegalCopyright": "Copyright 2026 Uzair Jones. Apache License 2.0."}
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in strings.items()])]),
              VarFileInfo([VarStruct("Translation", [1033, 1200])])])


analysis = Analysis(
    [str(DESKTOP / "app.py"), str(DESKTOP / "cli.py")],
    pathex=[str(BACKEND)],
    datas=datas,
    # Imported by name at run time, so PyInstaller can't see them
    hiddenimports=collect_submodules("zeroklip") + ["logging.config"],
    excludes=["tkinter", "pytest", "httpx", "psycopg", "PyQt5", "PyQt6", "PySide2", "PySide6", "qtpy", "gi", "cefpython3"],
)
pyz = PYZ(analysis.pure)
shared = [script for script in analysis.scripts if script[0] not in ("app", "cli")]


def program(script, name, description, console):
    own = [entry for entry in analysis.scripts if entry[0] == script]
    # upx off: packed programs trip virus scanners
    return EXE(pyz, shared + own, [], exclude_binaries=True, name=name, console=console, upx=False,
               icon=str(DESKTOP / "zeroklip.ico"), version=version_info(name, description))


COLLECT(
    program("app", "ZeroKlip", "ZeroKlip", console=False),
    program("cli", "zeroklip-cli", "ZeroKlip command line", console=True),
    analysis.binaries, analysis.datas, name="ZeroKlip", upx=False)
# .NET reads its settings next to the program, and PyInstaller puts every other file in a folder below it
shutil.copy(DESKTOP / "ZeroKlip.exe.config", Path(DISTPATH) / "ZeroKlip")
