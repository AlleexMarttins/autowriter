# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
import os

project_dir = Path(SPECPATH).resolve()
datas = [('favicon.ico', '.')]
for pet_pose in ('greeting', 'inspection', 'concern'):
    pet_dir = 'assets/animations/production-v2'
    pet_file = f'{pet_dir}/beatrice-{pet_pose}-v2.gif'
    datas.append((pet_file, pet_dir))
datas.append(('assets/animations/production-v2/beatrice-success-v3.gif', 'assets/animations/production-v2'))
if (project_dir / 'message_template.txt').exists():
    datas.append(('message_template.txt', '.'))
if (project_dir / 'credentials.json').exists():
    datas.append(('credentials.json', '.'))

a = Analysis(
    ['downloads_pdf_mover.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[
        'pystray',
        'PIL',
        'PIL.Image',
        'pypdf',
        'PySide6',
        'PySide6.QtCore',
        'PySide6.QtGui',
        'PySide6.QtWidgets',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# Qt usa a ICU fornecida pelo Windows. Não embutir uma ICU de outra ferramenta
# encontrada no PATH: suas funções têm nomes incompatíveis com as do sistema.
a.binaries = [(dest, source, kind) for dest, source, kind in a.binaries
              if Path(dest).name.lower() != 'icuuc.dll']
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='PdfWatcher',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=os.getenv('BEATRICE_DIAGNOSTIC_BUILD') == '1',
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['favicon.ico'],
)
