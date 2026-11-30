"""Fetch checksum-pinned official portable Windows PostgreSQL test tools.

No installer, system service or global PATH change is made. Used only for
isolated restore tests; production operators may supply FEDHEALTH_PG_BIN.
"""
import hashlib
from pathlib import Path, PurePosixPath
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
URL = 'https://get.enterprisedb.com/postgresql/postgresql-18.7-2-windows-x64-binaries.zip'
SHA256 = '74f3740a2e7844118857f297c2067d226f8f2b0652de96022ce54bb27cd60a79'


if __name__ == '__main__':
    output = ROOT / 'tmp/tools'
    output.mkdir(parents=True, exist_ok=True)
    archive = output / 'postgresql-portable.zip'
    if not archive.exists():
        with urllib.request.urlopen(URL, timeout=90) as response, archive.open('wb') as target:
            total = 0
            while block := response.read(1024 * 1024):
                total += len(block)
                if total > 500 * 1024 * 1024:
                    raise ValueError('Unexpected archive size; inspect the official download')
                target.write(block)
    digest = hashlib.file_digest(archive.open('rb'), 'sha256').hexdigest()
    if digest != SHA256:
        raise ValueError('Official checksum did not match; no binaries were extracted or executed')
    with zipfile.ZipFile(archive) as zipped:
        for entry in zipped.infolist():
            name = PurePosixPath(entry.filename)
            if name.is_absolute() or '..' in name.parts:
                raise ValueError('Unsafe archive path')
            if not entry.filename.startswith(('pgsql/bin/', 'pgsql/lib/', 'pgsql/share/')):
                continue
            destination = (output / entry.filename).resolve()
            if not destination.is_relative_to(output.resolve()):
                raise ValueError('Archive escaped the tool directory')
            if entry.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(zipped.read(entry))
    if not (output / 'pgsql/bin/pg_dump.exe').is_file():
        raise ValueError('Expected tools were not present')
    print(f'Official PostgreSQL tools verified: {SHA256}. Directory: {output / "pgsql/bin"}')
