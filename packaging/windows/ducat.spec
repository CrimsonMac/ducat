# PyInstaller spec for the Windows build. Run from the repository root:
#     pyinstaller --noconfirm packaging/windows/ducat.spec
import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

root = Path(SPECPATH).parent.parent  # noqa: F821 (provided by PyInstaller)
sys.path.insert(0, str(root))
from ducat import APP_NAME, __version__  # noqa: E402

numbers = (*map(int, __version__.split(".")), 0)
version = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[StringFileInfo([StringTable("040904B0", [
        StringStruct("FileDescription", APP_NAME), StringStruct("ProductName", APP_NAME),
        StringStruct("FileVersion", __version__), StringStruct("ProductVersion", __version__),
        StringStruct("OriginalFilename", APP_NAME + ".exe"), StringStruct("LegalCopyright", "GPL-3.0")])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])])])

a = Analysis(  # noqa: F821
    [str(root / "packaging" / "windows" / "launch.py")],
    pathex=[str(root)],
    datas=[(str(root / "ducat" / "resources"), "ducat/resources"), (str(root / "LICENSE"), "."),
           (str(root / "THIRD-PARTY-NOTICES.md"), ".")],
    hiddenimports=["PyQt6.QtSvg"],
    excludes=["PyQt6.QtDBus", "tkinter", "unittest", "pydoc"],
)
# A software renderer for OpenGL and Qt's translations, which Ducat does not use.
a.binaries = [b for b in a.binaries if "opengl32sw" not in b[0].lower()]
a.datas = [d for d in a.datas if "translations" not in d[0].replace("\\", "/").split("/")]
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    exclude_binaries=True,
    name=APP_NAME,
    icon=str(root / "packaging" / "windows" / "ducat.ico"),
    version=version,
    console=False,
    upx=False,
)
COLLECT(exe, a.binaries, a.datas, name=APP_NAME, upx=False)  # noqa: F821
