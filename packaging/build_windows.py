# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Build and verify self-contained Windows binaries and a per-user installer.

Run with the app's Python interpreter. Tools stay in .build_tools; build work
and installation verification stay in temporary folders, never in the user's
real application installation or registry.
"""
from __future__ import annotations
import argparse
import configparser
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT/".build_tools"/"python"
sys.path.insert(0,str(ROOT))
from analysis import VERSION


def say(message):
    print(message,flush=True)


def run(command,*,cwd=None,env=None,timeout=None):
    arguments = command if isinstance(command,str) else [str(v) for v in command]
    say("RUN: "+(command if isinstance(command,str) else " ".join(str(v) for v in command[:4])))
    logfile = ROOT/".build_tools"/"build.log"
    logfile.parent.mkdir(parents=True,exist_ok=True)
    offset = logfile.stat().st_size if logfile.exists() else 0
    with logfile.open("a",encoding="utf-8") as log:
        log.write("\nCOMMAND: "+repr(arguments)+"\n")
        log.flush()
        result = subprocess.run(arguments,cwd=cwd,env=env,timeout=timeout,
                                creationflags=subprocess.CREATE_NO_WINDOW,stdout=log,
                                stderr=subprocess.STDOUT)
    with logfile.open('rb') as log:
        log.seek(offset)
        say("\n".join(log.read().decode('utf-8',errors='replace').splitlines()[-12:]))
    result.check_returncode()


def make_assets(folder):
    from PIL import Image,ImageDraw,ImageFont
    folder.mkdir(exist_ok=True)
    def icon(size):
        img = Image.new("RGBA",(size,size),(0,0,0,0))
        d = ImageDraw.Draw(img)
        def box(coords,fill,outline=None,width=1):
            d.rectangle(tuple(round(v*size/256) for v in coords),fill=fill,outline=outline,width=max(1,round(width*size/256)))
        box((35,28,228,235),(0,0,0,65))
        box((24,16,216,224),"#c0c0c0","#404040",3)
        box((27,19,212,221),"#fff5b0","white",3)
        box((32,24,207,61),"#000080")
        for x,y,r in [(65,96,10),(132,89,6),(178,106,13),(91,143,15),(152,155,9),(54,188,8),(190,192,7)]:
            d.ellipse(tuple(round(v*size/256) for v in (x-r,y-r,x+r,y+r)),fill="#164ba0")
        return img
    large = icon(256)
    large.save(folder/"app.ico",sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
    header = Image.new("RGB",(150,57),"white")
    header.paste(icon(48),(92,4),icon(48))
    ImageDraw.Draw(header).text((8,20),"WSP 95",fill="#000080")
    header.save(folder/"header.bmp")
    welcome = Image.new("RGB",(164,314),"#000080")
    draw = ImageDraw.Draw(welcome)
    for y in range(314):
        draw.line((0,y,163,y),fill=(0,round(48*y/314),128+round(42*y/314)))
    welcome.paste(icon(120),(22,35),icon(120))
    try:
        font = ImageFont.truetype("courbd.ttf",27)
        small = ImageFont.truetype("arial.ttf",12)
    except OSError:
        font = ImageFont.load_default(size=25)
        small = ImageFont.load_default(size=12)
    draw.text((23,182),"WSP",font=font,fill="white")
    draw.text((23,218),"ANALYZER 95",font=small,fill="white")
    draw.line((23,245,140,245),fill="#c0c0c0",width=1)
    draw.text((23,260),"SETUP",font=small,fill="#fff5b0")
    welcome.save(folder/"welcome.bmp")


def third_party_notices():
    parts = ["WSP Analyzer 95 / Third-party licenses and notices\n"]
    for name in ["numpy","scipy","Pillow","matplotlib","contourpy","cycler","fonttools","kiwisolver",
                 "packaging","pyparsing","python-dateutil","six","Jinja2","MarkupSafe","certifi",
                 "charset-normalizer","threadpoolctl",
                 "setuptools","pefile","pywin32-ctypes","altgraph","pyinstaller","pyinstaller-hooks-contrib"]:
        try:
            distribution = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        parts.append(f"\n{'='*72}\n{name} {distribution.version}\n")
        found = False
        for item in distribution.files or []:
            low = str(item).lower()
            if (".dist-info/licenses/" in low or ".dist-info/license" in low or ".dist-info/copying" in low or ".dist-info/notice" in low):
                file = Path(distribution.locate_file(item))
                if file.is_file():
                    try:
                        parts.append(f"\n--- {item} ---\n"+file.read_text(encoding="utf-8",errors="replace"))
                        found = True
                    except OSError:
                        pass
        if not found:
            parts.append(distribution.metadata.get("License",distribution.metadata.get("License-Expression","See the package's published license.")))
    python_root = Path(sys.base_prefix)
    for file in [python_root/"LICENSE.txt",python_root/"tcl"/"tcl8.6"/"license.terms",python_root/"tcl"/"tk8.6"/"license.terms"]:
        if file.is_file():
            parts.append(f"\n{'='*72}\n{file.name}\n"+file.read_text(encoding="utf-8",errors="replace"))
    nsis_notice = ROOT/'LICENSES'/'NSIS.txt'
    if nsis_notice.is_file():
        parts.append('\nNSIS\n'+nsis_notice.read_text(encoding='utf-8',errors='replace'))
    return "\n".join(parts)


def stage_source(work,docs_from=None):
    source = work/"source"
    source.mkdir(exist_ok=True)
    for name in ('LICENSE','COPYRIGHT'):
        shutil.copy2(ROOT/name,source/name)
    for name in ["analysis.py","app.py","app_paths.py","classic_dialogs.py","color_dialog.py",
                 "heatmap_colors.py","window_style.py","figure_text.py","text_dialog.py",
                 "frozen_checks.py","launcher.py","outputs.py"]:
        shutil.copy2(ROOT/name,source/name)
    demo = source/"demo"
    demo.mkdir(exist_ok=True)
    for file in (ROOT/"demo").iterdir():
        if file.is_file() and file.suffix.lower() in {".png",".json",".txt"}:
            shutil.copy2(file,demo/file.name)
    assets = source/"assets"
    make_assets(assets)
    if docs_from is not None:
        for name in ("THIRD_PARTY_NOTICES.txt","使い方.txt"):
            shutil.copy2(docs_from/name,source/name)
    else:
        (source/"THIRD_PARTY_NOTICES.txt").write_text(third_party_notices(),encoding="utf-8")
        (source/"使い方.txt").write_text((ROOT/"README.md").read_text(encoding="utf-8"),encoding="utf-8-sig")
    numeric_version = tuple(int(x) for x in VERSION.split("."))+(0,)
    version = f'''VSVersionInfo(ffi=FixedFileInfo(filevers={numeric_version!r},prodvers={numeric_version!r},mask=0x3f,flags=0x0,OS=0x40004,fileType=0x1,subtype=0x0,date=(0,0)),kids=[StringFileInfo([StringTable('041104B0',[StringStruct('CompanyName',''),StringStruct('FileDescription','感水紙・散布分布解析'),StringStruct('FileVersion','{VERSION}'),StringStruct('InternalName','WSPAnalyzer95'),StringStruct('OriginalFilename','WSPAnalyzer95.exe'),StringStruct('ProductName','WSP Analyzer 95'),StringStruct('ProductVersion','{VERSION}')])]),VarFileInfo([VarStruct('Translation',[1041,1200])])])'''
    (source/"version.txt").write_text(version,encoding="utf-8")
    return source


def build_app(source,work,onefile,env):
    mode = "onefile" if onefile else "folder"
    folder = work/mode
    folder.mkdir(exist_ok=True)
    analysis = f'''a = Analysis([{str(source/'launcher.py')!r}],pathex=[{str(source)!r}],binaries=[],datas=[({str(source/'demo')!r},'demo'),({str(source/'assets'/'app.ico')!r},'assets'),({str(source/'LICENSE')!r},'.'),({str(source/'COPYRIGHT')!r},'.'),({str(source/'THIRD_PARTY_NOTICES.txt')!r},'.')],hiddenimports=['PIL.ImageTk','tkinter','matplotlib.backends.backend_svg','matplotlib.backends.backend_pdf'],hookspath=[],hooksconfig={{'matplotlib':{{'backends':['Agg']}}}},runtime_hooks=[],excludes=['pytest','IPython','jupyter','pandas','PyQt5','PyQt6','PySide2','PySide6','tkinter.test'],noarchive=False)
pyz = PYZ(a.pure)
'''
    options = f"name='WSPAnalyzer95',debug=False,strip=False,upx=False,console=False,icon={str(source/'assets'/'app.ico')!r},version={str(source/'version.txt')!r}"
    if onefile:
        spec = analysis+f"exe = EXE(pyz,a.scripts,a.binaries,a.datas,[],{options})\n"
    else:
        spec = analysis+f"exe = EXE(pyz,a.scripts,[],exclude_binaries=True,{options})\ncoll = COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='WSPAnalyzer95')\n"
    spec_path = folder/"WSPAnalyzer95.spec"
    spec_path.write_text(spec,encoding="utf-8")
    run([sys.executable,"-m","PyInstaller","--noconfirm","--distpath",folder/"dist","--workpath",folder/"build",spec_path],cwd=source,env=env)
    return folder/"dist"/("WSPAnalyzer95.exe" if onefile else "WSPAnalyzer95/WSPAnalyzer95.exe")


def verify_binary(exe,folder,env):
    folder.mkdir(exist_ok=True)
    report = folder/"report.json"
    test_env = dict(env,WSP95_DATA_DIR=str(folder/"user-data"),MPLCONFIGDIR=str(folder/"matplotlib-cache"))
    try:
        run([exe,"--self-test",report],env=test_env,timeout=180)
    except subprocess.CalledProcessError:
        if report.is_file():
            say(report.read_text(encoding="utf-8"))
        raise
    data = json.loads(report.read_text(encoding="utf-8"))
    if not data["success"] or not data["frozen"]:
        raise RuntimeError(json.dumps(data,ensure_ascii=False,indent=2))
    say("PASS: frozen application and bundled dependencies")
    return data


def verify_installer(installer,work,env,previous_installer=None):
    install = work/"installed-verification"
    assert install.resolve().is_relative_to(work.resolve())
    # NSIS requires /D to be the last, unquoted argument, including paths with spaces.
    install_command = subprocess.list2cmdline([str(installer),"/S","/VERIFYONLY"])+f" /D={install}"
    run(install_command,env=env,timeout=180)
    app = install/"WSPAnalyzer95.exe"
    if not app.is_file() or not (install/"Uninstall.exe").is_file():
        raise RuntimeError("Installer did not produce the app and uninstaller")
    for name in ('LICENSE','COPYRIGHT'):
        assert (install/name).read_bytes()==(ROOT/name).read_bytes()
    report = verify_binary(app,work/"installed-check",env)
    sentinel = install/"user_experiment_do_not_delete.txt"
    sentinel.write_text("User-created experiment files must survive uninstallation.",encoding="utf-8")
    run([install/"Uninstall.exe","/S"],env=env,timeout=90)
    deadline = time.monotonic()+30
    while app.exists() and time.monotonic()<deadline:
        time.sleep(.25)
    if app.exists() or not sentinel.exists():
        raise RuntimeError("Uninstaller failed or removed user-created files")
    say("PASS: installer, installed binary, and data-preserving uninstaller")
    upgrade_report = verify_upgrade(installer,work,env,previous_installer)
    return {"application":report,"user_file_preserved":True,"registry_and_shortcuts_changed":False,
            "upgrade":upgrade_report}


def read_installation(path):
    data = path.read_bytes()
    parser = configparser.ConfigParser()
    parser.read_string(data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8-sig'))
    return parser


def verify_upgrade(installer,work,env,previous_installer=None):
    legacy = Path(previous_installer).resolve() if previous_installer else None
    if legacy is not None and not legacy.is_file():
        raise RuntimeError('Previous installer does not exist: '+str(legacy))
    install = Path(tempfile.mkdtemp(prefix='upgrade-verification-',dir=work))
    assert install.resolve().is_relative_to(work.resolve())
    def install_command(file):
        return subprocess.list2cmdline([str(file),'/S','/VERIFYONLY'])+f' /D={install}'
    run(install_command(legacy or installer),env=env,timeout=180)
    protected = {
        'experiment.wsp95.json':json.dumps({'format':'WSP95','version':'1.0.2',
            'config':{'rows':1,'cols':1,'dx':1,'dy':1,'liters':1,'name':'保管中の実験'},'cards':[]},ensure_ascii=False).encode('utf-8'),
        'photos/original.png':b'Existing user-owned image bytes',
        'user_settings.json':b'{"preserve_user_choice": true}',
    }
    for name,data in protected.items():
        path = install/name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
    ini_path = install/'installation.ini'
    ini = read_installation(ini_path)
    if legacy is None:
        # A fresh clone has no private binary fixtures. Exercise the same
        # maintenance path with a clearly identified simulated old layout.
        ini['Install']['ProductVersion'] = '0.0.0'
    ini['Install']['DesktopShortcut'] = '1'
    with ini_path.open('w',encoding='utf-8') as stream:
        ini.write(stream)
    run(install_command(installer),env=env,timeout=180)
    ini = read_installation(ini_path)
    assert ini['Install']['Operation']=='update'
    old_version = ini['Install']['PreviousVersion']
    assert old_version != VERSION
    assert ini['Install']['ProductVersion']==VERSION and ini['Install']['DesktopShortcut']=='1'
    for name,data in protected.items():
        assert (install/name).read_bytes()==data
    application = verify_binary(install/'WSPAnalyzer95.exe',work/'upgrade-check',env)
    run(install_command(installer),env=env,timeout=180)
    assert read_installation(ini_path)['Install']['Operation']=='repair'
    app_bytes = (install/'WSPAnalyzer95.exe').read_bytes()
    ini = read_installation(ini_path)
    ini['Install']['ProductVersion'] = '9.9.9'
    with ini_path.open('w',encoding='utf-8') as stream:
        ini.write(stream)
    blocked = subprocess.run(install_command(installer),env=env,timeout=180,
        creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    assert blocked.returncode==1638,blocked.returncode
    assert (install/'WSPAnalyzer95.exe').read_bytes()==app_bytes
    run([install/'Uninstall.exe','/S'],env=env,timeout=90)
    deadline = time.monotonic()+30
    while (install/'WSPAnalyzer95.exe').exists() and time.monotonic()<deadline:
        time.sleep(.25)
    assert not (install/'WSPAnalyzer95.exe').exists()
    for name,data in protected.items():
        assert (install/name).read_bytes()==data
    say('PASS: upgrade, same-version repair, downgrade protection, and user-file preservation')
    return dict(legacy_version=old_version,real_legacy_installer=legacy is not None,application=application,update=True,repair=True,
                downgrade_blocked=True,user_files_preserved=True)


def main():
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8",errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--release-dir",type=Path,default=ROOT/"release")
    parser.add_argument("--work-dir",type=Path,help="Reuse an interrupted local build workspace")
    parser.add_argument("--preserve-docs",action="store_true",help="Keep existing release text documentation byte-for-byte")
    parser.add_argument('--previous-installer',type=Path,help='Optional real older installer for upgrade verification')
    parser.add_argument('--tools-dir',type=Path,default=TOOLS,help='PyInstaller package directory')
    parser.add_argument('--nsis-dir',type=Path,default=ROOT/'.build_tools'/'nsis-3.13',help='NSIS portable directory')
    args = parser.parse_args()
    if sys.platform!="win32":
        raise SystemExit("Build on Windows with the application's Python interpreter.")
    tools_dir = args.tools_dir.resolve()
    if not (tools_dir/"PyInstaller").is_dir():
        raise SystemExit("Install PyInstaller 6.22.3 into .build_tools/python first.")
    nsis = args.nsis_dir.resolve()
    compiler = nsis/"Bin"/"makensis.exe"
    if not compiler.is_file():
        raise SystemExit("Extract the official NSIS 3.13 ZIP into .build_tools first.")
    work = args.work_dir.resolve() if args.work_dir else Path(tempfile.mkdtemp(prefix="WSP95_build_"))
    work.mkdir(parents=True,exist_ok=True)
    say("Build workspace: "+str(work))
    release = args.release_dir.resolve()
    release.mkdir(parents=True,exist_ok=True)
    preserved_docs = {}
    if args.preserve_docs:
        for name in ("THIRD_PARTY_NOTICES.txt","使い方.txt","はじめに.txt"):
            preserved_docs[name] = (release/name).read_bytes()
    local_tools = work/"build-tools"
    if not local_tools.is_dir():
        shutil.copytree(tools_dir,local_tools,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
    env = dict(os.environ,PYTHONPATH=str(local_tools),PYTHONIOENCODING="utf-8",PYINSTALLER_CONFIG_DIR=str(work/"pyinstaller-config"),NSISDIR=str(nsis))
    # License lookup sees the build tools too, without installing them globally.
    sys.path.insert(0,str(tools_dir))
    source = stage_source(work,release if args.preserve_docs else None)
    folder_exe = build_app(source,work,False,env)
    folder_report = verify_binary(folder_exe,work/"folder-check",env)
    onefile = build_app(source,work,True,env)
    binary_report = verify_binary(onefile,work/"binary-check",env)
    for name in ["THIRD_PARTY_NOTICES.txt","使い方.txt"]:
        if not args.preserve_docs:
            shutil.copy2(source/name,release/name)
    shutil.copy2(onefile,release/"WSPAnalyzer95.exe")
    for name in ('LICENSE','COPYRIGHT'):
        shutil.copy2(source/name,release/name)
    if not args.preserve_docs:
        (release/"はじめに.txt").write_text(
        "WSP Analyzer 95 / 配布版\n\n"
        f"バージョン: {VERSION}\n対象: Windows 10 / 11 (64ビット)\n\n"
        f"WSPAnalyzer95-Setup-{VERSION}.exe: セットアップ。画面に従ってインストールします。\n"
        "WSPAnalyzer95.exe: インストールなしでも実行できるアプリ本体。Pythonの追加インストールは不要です。\n"
        "使い方.txt: アプリの操作方法。\nTHIRD_PARTY_NOTICES.txt: 同梱ライブラリのライセンス。\n\n"
        "インストーラは現在のユーザーのアプリフォルダにインストールします。\n"
        "スタートメニュー、または作成したショートカットから起動してください。\n"
        "アンインストールはWindowsの「インストールされているアプリ」から実行できます。\n"
        "保存した実験ファイルと解析結果は、アンインストール後も保持します。\n"
        "ログ・デモ画像の保存場所: %LOCALAPPDATA%\\WSPAnalyzer95\n"
        "配布ファイルへのコード署名は付けていません。\n",encoding="utf-8-sig")
    run([compiler,"/V3","/INPUTCHARSET","UTF8","/OUTPUTCHARSET","UTF8",
         f"/DRELEASE_DIR={release}",f"/DASSET_DIR={source/'assets'}",
         f"/DPRODUCT_VERSION={VERSION}",ROOT/"packaging"/"installer.nsi"],env=env)
    installer = release/f"WSPAnalyzer95-Setup-{VERSION}.exe"
    installer_report = verify_installer(installer,work,env,args.previous_installer)
    for name,original in preserved_docs.items():
        if (release/name).read_bytes() != original:
            raise RuntimeError("Text documentation was changed: "+name)
    report = {"version":VERSION,"build_python":sys.version,"build_directory":str(work),
              "pyinstaller":"6.22.3","nsis":"3.13","folder_build":folder_report,
              "portable_binary":binary_report,"installer":installer_report,"files":{},
              "text_documentation_preserved":bool(preserved_docs)}
    for file in sorted([release/"WSPAnalyzer95.exe",installer]):
        if file.is_file() and file.suffix.lower()==".exe":
            with file.open("rb") as binary:
                digest = hashlib.file_digest(binary,"sha256").hexdigest()
            report["files"][file.name] = {"bytes":file.stat().st_size,"sha256":digest}
    (release/"build-verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    (release/"SHA256SUMS.txt").write_text("\n".join(v["sha256"]+"  "+name for name,v in report["files"].items())+"\n",encoding="ascii")
    say("BUILD AND VERIFICATION COMPLETE: "+str(release))


if __name__=="__main__":
    main()
