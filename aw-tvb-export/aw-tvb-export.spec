# -*- mode: python -*-
# PyInstaller-spec voor aw-tvb-export, net als de spec van aw-watcher-afk.
# De .exe komt met het instellingenbestand in dist/aw-tvb-export/; de
# hoofd-Makefile kopieert die map naar dist/activitywatch/, waar aw-qt hem vindt.

a = Analysis(
    ["aw_tvb_export/__main__.py"],
    pathex=[SPECPATH],
    binaries=None,
    datas=[("aw-tvb-export.ini", ".")],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
)
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="aw-tvb-export",
    contents_directory=".",
    debug=False,
    strip=False,
    upx=True,
    console=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    name="aw-tvb-export",
)
