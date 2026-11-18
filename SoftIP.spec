# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import os
import ssl
from PyInstaller.utils.hooks import collect_all

APP_DIR = Path(SPECPATH) / "app"
datas = [(str(APP_DIR / "assets"), "assets"),
         (str(APP_DIR / "templates"), "templates"),
         (str(APP_DIR / "desktop_runtime"), "desktop_runtime"),
         (str(APP_DIR / "ui"), "ui"),
         (str(APP_DIR / "ocr_runtime"), "ocr_runtime"),
         (str(APP_DIR / "translation_runtime"), "translation_runtime"),
         (str(APP_DIR / "windows_ocr.ps1"), "."),
         (str(APP_DIR / "pdf_ocr.ps1"), ".")]
datas.append((str(APP_DIR / "grant_annex.ps1"), "."))
datas.append((str(APP_DIR / "update_runtime"), "update_runtime"))
# This Python runtime loads its certificate distrust policy in SSLContext.__new__.
# Keep the exact policy file next to frozen ssl.pyc, as in the source runtime.
# Omitting it makes every SSLContext fail before any HTTPS request is sent.
ssl_policy = Path(ssl.__file__).with_name("codex-rejected-cas.pem")
if ssl_policy.is_file():
    datas.append((str(ssl_policy), "."))
binaries = []
hiddenimports = []
for package in ("pdfplumber", "pypdfium2", "pypdfium2_raw", "PIL", "cryptography", "reportlab", "ctranslate2", "sentencepiece"):
    package_datas, package_binaries, package_hiddenimports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hiddenimports
a = Analysis([str(APP_DIR / "unified_app.py")], pathex=[str(APP_DIR)],
    binaries=binaries, datas=datas, hiddenimports=hiddenimports,
    hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=["tkinter"],
    noarchive=False, optimize=0)
pyz = PYZ(a.pure)
bootstrap = os.environ.get('SOFTIP_PACKAGE_MODE', 'onedir') == 'bootstrap'
exe = EXE(pyz, a.scripts, *( [a.binaries, a.datas, []] if bootstrap else [[]] ),
    exclude_binaries=not bootstrap, name="SoftIP", contents_directory='_internal',
    version=str(Path(SPECPATH) / "version_info.txt"),
    icon=str(APP_DIR / "assets" / "softip-ribbon-s.ico"),
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    upx_exclude=[], runtime_tmpdir=None, console=False,
    disable_windowed_traceback=False, argv_emulation=False, target_arch=None,
    codesign_identity=None, entitlements_file=None)
if not bootstrap:
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='SoftIP')

