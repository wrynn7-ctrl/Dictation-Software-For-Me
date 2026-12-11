# PyInstaller recipe for the Windows app. Build with build.bat, or:
#   pyinstaller packaging/dictation.spec --noconfirm
# Produces dist/Dictation/Dictation.exe (or dist/DictationNetworked/Dictation.exe) plus its libraries.
import glob
import os
import site

from PyInstaller.utils.hooks import collect_all

root = os.path.abspath(os.path.join(SPECPATH, ".."))
# Two editions from the same code: "standalone" (default) leaves out all server
# support; set DICTATION_EDITION=networked for the one that can use a server.
networked = os.environ.get("DICTATION_EDITION", "standalone").lower() == "networked"
folder = "DictationNetworked" if networked else "Dictation"
datas, binaries, hiddenimports = [], [], ["pynput.keyboard._win32", "pynput.mouse._win32"]

# Packages that load data files or libraries in ways PyInstaller cannot see.
for package in ("faster_whisper", "ctranslate2", "onnxruntime", "onnx_asr", "sounddevice", "tokenizers"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

# NVIDIA GPU libraries (cuBLAS, cuDNN). Kept in the same nvidia/<name>/bin layout
# that dictation/engine.py searches for.
for packages in site.getsitepackages():
    for dll in glob.glob(os.path.join(packages, "nvidia", "*", "bin", "*.dll")):
        name = os.path.basename(os.path.dirname(os.path.dirname(dll)))
        binaries.append((dll, os.path.join("nvidia", name, "bin")))

a = Analysis(
    [os.path.join(root, "Dictation.pyw")],
    pathex=[root],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "pytest", "dictation_server"] + ([] if networked else ["dictation.remote"]),
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Dictation",
    console=False,  # no console window; output goes to the log file
    icon=os.path.join(root, "packaging", "dictation.ico"),
)
COLLECT(exe, a.binaries, a.datas, name=folder)
