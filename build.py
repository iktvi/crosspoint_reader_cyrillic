"""Сборка релизного ZIP плагина из исходников в .extract/crosspoint-reader/.

Версия берётся из driver.py (поле `version`), имя архива —
CrossPoint_Reader_v<maj>.<min>.<patch>.zip.

Использование: python build.py
"""

import re
import zipfile
from pathlib import Path

SRC = Path(__file__).parent / '.extract' / 'crosspoint-reader'
DRIVER = SRC / 'driver.py'

EXTRA_FILES = ['README.md']  # не-.py файлы для включения в архив


def plugin_version() -> str:
    match = re.search(r'version\s*=\s*\((\d+),\s*(\d+),\s*(\d+)\)', DRIVER.read_text(encoding='utf-8'))
    if not match:
        raise SystemExit(f'Version not found in {DRIVER}')
    return '.'.join(match.groups())


def main() -> None:
    files = sorted(p.name for p in SRC.glob('*.py')) + EXTRA_FILES
    missing = [f for f in files if not (SRC / f).exists()]
    if missing:
        raise SystemExit(f'Missing files: {", ".join(missing)}')

    out = Path(__file__).parent / f'CrossPoint_Reader_v{plugin_version()}.zip'
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for name in files:
            z.write(SRC / name, name)
    # ASCII-only output: Windows consoles may use a non-UTF-8 code page
    print(f'Built {out.name} ({len(files)} files)')


if __name__ == '__main__':
    main()
