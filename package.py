"""Build a Windows x64 release inside a clean checkout and an isolated venv."""
from importlib.metadata import distributions
from pathlib import Path
import hashlib
import shutil
import subprocess
import sys
import zipfile

from updates import VERSION, validate

root=Path(__file__).resolve().parent
out=root/"dist"
bundle=out/"Keyline"


def notices():
    folder=bundle/"notices"
    shutil.copytree(root/"notices",folder)
    shutil.copyfile(root/"opensky/LICENSE",folder/"OpenSky-MIT.txt")
    shutil.copyfile(Path(sys.base_prefix)/"LICENSE.txt",folder/"Python.txt")
    for dist in distributions():
        name=dist.metadata["Name"]
        if name.lower() in {"pip","setuptools","pefile","altgraph","pywin32-ctypes","pyinstaller-hooks-contrib"}:
            continue
        for f in dist.files or []:
            if not f.name.lower().startswith(("copying","license","licence","notice")):continue
            if f.suffix.lower() not in ("",".txt",".md",".rst"):continue
            target=folder/(name+"-"+dist.version)/Path(*f.parts[-2:])
            target.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(dist.locate_file(f),target)


def main():
    if sys.prefix==sys.base_prefix or sys.platform!="win32":
        raise SystemExit("Use an isolated Windows venv.")
    if bundle.exists():
        raise SystemExit("Choose a fresh build directory. The existing dist/Keyline was not changed.")
    subprocess.run(["powershell.exe","-NoProfile","-File",str(root/"build.ps1")],cwd=root,check=True)
    info=root/"build"/"version.txt"
    info.parent.mkdir(exist_ok=True)
    v=tuple(map(int,VERSION.split(".")))+(0,)
    info.write_text(f"""VSVersionInfo(ffi=FixedFileInfo(filevers={v},prodvers={v}),
    kids=[StringFileInfo([StringTable('040904B0',[
    StringStruct('FileDescription','Keyline'),StringStruct('ProductName','Keyline'),
    StringStruct('FileVersion','{VERSION}'),StringStruct('ProductVersion','{VERSION}')])]),
    VarFileInfo([VarStruct('Translation',[1033,1200])])])""",encoding="utf-8")
    subprocess.run([sys.executable,"-m","PyInstaller","--windowed","--onedir","--noupx",
        "--name","Keyline","--icon","Keyline.ico","--version-file",str(info),
        "--add-binary","controls.exe;.","--hidden-import","windows_capture.windows_capture",
        "--exclude-module","tkinter","--exclude-module","PySide6.QtQml",
        "--exclude-module","PySide6.QtQuick","--exclude-module","PySide6.QtWebEngineCore",
        "--exclude-module","matplotlib.backends.backend_qt","--hidden-import","matplotlib.backends.backend_agg",
        "island.py"],check=True,cwd=root)
    notices()
    path=out/f"Keyline-v{VERSION}-windows-x64.zip"
    with zipfile.ZipFile(path,"x",zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for f in sorted(bundle.rglob("*")):
            if f.is_file():archive.write(f,f.relative_to(out))
    with zipfile.ZipFile(path) as archive:validate(archive)
    with path.open("rb") as fh:digest=hashlib.file_digest(fh,"sha256").hexdigest()
    path.with_suffix(".zip.sha256").write_text(digest+"  "+path.name+"\n",encoding="ascii")
    print(path.name,digest)


if __name__=="__main__":main()
