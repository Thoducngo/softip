from pathlib import Path
app=Path(SPECPATH)/'app'
a=Analysis([str(app/'prepare_onedir_main.py')],pathex=[str(app)],binaries=[],datas=[],
           hiddenimports=[],excludes=['tkinter'],noarchive=False,optimize=0)
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,a.binaries,a.datas,[],name='Prepare-OnedirTransition',console=False,
        debug=False,strip=False,upx=False,icon=str(app/'assets/softip-ribbon-s.ico'))
