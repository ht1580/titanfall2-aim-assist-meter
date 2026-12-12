"""Build a release archive from a tested Windows executable."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile
import tempfile
import meter

ROOT = Path(__file__).resolve().parent


def pack(exe):
    mod = ROOT/"recorder"
    manifest = json.loads((mod/"mod.json").read_text(encoding="utf-8"))
    zip_path = exe.parent/("AA-Meter-"+manifest["Version"]+"-Windows-x64.zip")
    files = {name: ROOT/name for name in ("00-先看这里.html", "QUICKSTART.md", "README.md", "METHOD.md", "examples/synthetic.txt")}
    files["AA-Meter.exe"] = exe
    files["plugins/AAMeterLog.dll"] = exe.with_name("AAMeterLog.dll")
    for member in ["mod.json"] + ["mod/scripts/vscripts/"+x["Path"] for x in manifest["Scripts"]]:
        files["mods/"+manifest["Name"]+"/"+member] = mod/member
    with tempfile.TemporaryDirectory() as temp:
        report = Path(temp)/"report"
        sample = meter.analyze(meter.read_files([files["examples/synthetic.txt"]]))
        if not sample["demo"] or len(sample["windows"]) != 54:
            raise ValueError("Unexpected example data")
        meter.write_report(sample, report)
        for path in report.iterdir():
            files["examples/report/"+path.name] = path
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
