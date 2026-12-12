"""Build a release archive from a tested Windows executable."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent


def pack(exe):
    mod = ROOT/"recorder"
    manifest = json.loads((mod/"mod.json").read_text(encoding="utf-8"))
    zip_path = exe.parent/("AA-Meter-"+manifest["Version"]+".zip")
    files = {name: ROOT/name for name in ("README.md", "METHOD.md", "examples/synthetic.txt")}
    files["AA-Meter.exe"] = exe
    for member in ["mod.json"] + ["mod/scripts/vscripts/"+x["Path"] for x in manifest["Scripts"]]:
        files["mods/"+manifest["Name"]+"/"+member] = mod/member
    with zipfile.ZipFile(zip_path, "x", zipfile.ZIP_DEFLATED) as archive:
        for name, path in files.items():
            archive.write(path, name)
    with zipfile.ZipFile(zip_path) as archive:
        if (archive.testzip() or set(archive.namelist()) != set(files)
                or any(archive.read(n) != p.read_bytes() for n,p in files.items())):
            raise ValueError("Package verification failed")
    print(zip_path, hashlib.sha256(zip_path.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    pack(parser.parse_args().exe)
