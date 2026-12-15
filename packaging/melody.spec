# PyInstaller spec - build with:  .venv\Scripts\pyinstaller packaging\melody.spec --noconfirm
# Produces dist\Melody\Melody.exe (one-folder build; fast start, used by the Inno Setup installer).
import os

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

datas = []
for folder in ("assets", "data"):
    src = os.path.join(ROOT, folder)
    if not os.path.isdir(src):
        raise SystemExit(f"missing {folder}/ - run tools/extract_whitelist.py and tools/extract_assets.py first")
    datas.append((src, folder))

hiddenimports = collect_submodules("winrt")
binaries = collect_dynamic_libs("winrt")

# Qt modules the app never uses - keeps the bundle small
EXCLUDES = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "PySide6.QtMultimedia", "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner",
    "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSensors",
    "tkinter", "unittest", "pydoc", "cryptography",
]

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=EXCLUDES,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Melody",
    icon=os.path.join(SPECPATH, "melody.ico"),
    console=False,
    version=os.path.join(SPECPATH, "version_info.txt"),
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="Melody")
