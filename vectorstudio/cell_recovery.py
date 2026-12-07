"""Restore the exact archived Cell source without upstream network access."""
import argparse,hashlib,json,os,shutil,stat,tempfile,zipfile
from pathlib import Path,PurePosixPath

PIN="79244920f94b127e87fb958ab1b7418b25e70500"
ARCHIVE_SHA="5590838c7c4e9a0819b142d52df89b78d88acaff9f03c9bf532d3dfd5e15e7f8"
TREE_SHA="1ce5ad2e249465bafc7fc603347f8f1f0d50a174c49a0c94bba30e10615fa119"
ARCHIVE_NAME="cell-su7free-7924492-clean.zip"


def verify_tree(root):
    root=Path(root)
    rows=[]
    for p in root.rglob("*"):
        if p.is_symlink():raise ValueError("Symlink in Cell snapshot")
        if p.is_dir():continue
        if not p.is_file():raise ValueError("Unsupported Cell snapshot entry")
        rows.append((p.relative_to(root).as_posix(),hashlib.sha256(p.read_bytes()).hexdigest()))
        if len(rows)>58:raise ValueError("Unexpected files in Cell snapshot")
    digest=hashlib.sha256(json.dumps(sorted(rows),ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
    if len(rows)!=58 or digest!=TREE_SHA:raise ValueError("Cell source snapshot differs from pinned recovery tree")
    return digest


def restore(archive,destination):
    archive,destination=Path(archive),Path(destination).absolute()
    if archive.stat().st_size>2_000_000 or hashlib.sha256(archive.read_bytes()).hexdigest()!=ARCHIVE_SHA:
        raise ValueError("Cell recovery ZIP does not match the verified archive")
    if destination.exists() or destination.is_symlink():raise ValueError("Choose an unused Cell destination")
    with tempfile.TemporaryDirectory(dir=destination.parent,prefix=".vs-cell-restore-") as folder:
        folder=Path(folder)
        with zipfile.ZipFile(archive) as z:
            if len(z.infolist())>100 or sum(i.file_size for i in z.infolist())>2_000_000:
                raise ValueError("Invalid Cell ZIP limits")
            for i in z.infolist():
                p=PurePosixPath(i.filename)
                if p.is_absolute() or ".." in p.parts or not p.parts or p.parts[0]!="cell-su7free" or stat.S_ISLNK(i.external_attr>>16):
                    raise ValueError("Unsafe Cell archive entry")
            z.extractall(folder)
        checkout=folder/"cell-su7free"
        verify_tree(checkout)
        os.rename(checkout,destination)
    return destination


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("destination",type=Path)
    a=p.parse_args()
    print(restore(a.archive,a.destination))

if __name__=="__main__":main()
