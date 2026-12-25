# PyInstaller: gera dist/WFOverlay/ (pasta com WFOverlay.exe e as bibliotecas).
# Uso, na raiz do projeto:
#   python tools/make_icon.py build/wf-overlay.ico
#   pyinstaller --noconfirm packaging/wf-overlay.spec
# Pasta (onedir) e não arquivo único: abre mais rápido e o antivírus implica menos.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH).parent
ICON = ROOT / "build" / "wf-overlay.ico"

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    # Modelos e config.yaml do OCR, certificados, dados dos buffs e fontes da interface.
    datas=collect_data_files("rapidocr_onnxruntime")
    + collect_data_files("certifi")
    + [(str(ROOT / "core" / "data" / name), "core/data") for name in ("buff_catalog.json", "buff_icons.npz")]
    + [(str(ROOT / "ui" / "assets" / "fonts"), "ui/assets/fonts")],
    binaries=collect_dynamic_libs("onnxruntime"),
    hiddenimports=["logging.handlers"],
    excludes=["tkinter", "pytest", "matplotlib", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="WFOverlay",
    console=False,  # sem janela preta; o log vai para %LOCALAPPDATA%\wf-overlay\overlay.log
    icon=str(ICON) if ICON.exists() else None,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="WFOverlay", upx=False)
