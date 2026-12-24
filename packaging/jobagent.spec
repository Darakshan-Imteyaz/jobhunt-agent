# PyInstaller spec — build with:  pyinstaller packaging/jobagent.spec --noconfirm
# (run from the repository root, after `npm run build` and `python packaging/make_icons.py`)
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
PKG = ROOT / "backend" / "jobagent"
ICONS = ROOT / "packaging" / "icons"

datas = [
    (str(PKG / "schema.sql"), "jobagent"),
    (str(PKG / "data"), "jobagent/data"),
    (str(PKG / "static"), "jobagent/static"),
]
hidden = collect_submodules("uvicorn") + collect_submodules("jobagent") + ["keyring.backends", "multipart", "python_multipart"]
if sys.platform == "win32":
    hidden += ["webview.platforms.edgechromium", "webview.platforms.winforms", "keyring.backends.Windows", "windows_toasts"]
elif sys.platform == "darwin":
    hidden += ["webview.platforms.cocoa", "keyring.backends.macOS"]

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "backend")],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "PyQt5", "PyQt6", "PySide2", "PySide6", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="JobHunt Agent" if sys.platform == "darwin" else "JobHuntAgent",
    console=False, icon=str(ICONS / ("icon.icns" if sys.platform == "darwin" else "icon.ico")),
)
coll = COLLECT(exe, a.binaries, a.datas, name="JobHuntAgent")
if sys.platform == "darwin":
    app = BUNDLE(
        coll, name="JobHunt Agent.app", icon=str(ICONS / "icon.icns"), bundle_identifier="app.jobhunt.agent",
        info_plist={"CFBundleShortVersionString": "0.3.0", "CFBundleVersion": "0.3.0", "NSHighResolutionCapable": True,
                    "LSMinimumSystemVersion": "11.0", "NSHumanReadableCopyright": "MIT License"},
    )
