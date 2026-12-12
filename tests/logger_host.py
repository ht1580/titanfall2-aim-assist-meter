"""Exercise the logger via Northstar v3 slots, without launching the game."""
import ctypes as ct
from pathlib import Path
import shutil
import sys
import time
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import meter
from test_estimate import motion


def run(dll, root):
    logs = root/"logs"
    logs.mkdir(parents=True)
    mod = root/"mods"/"ht1580.AAMeter"
    mod.mkdir(parents=True)
    (mod/"mod.json").write_text("{}",encoding="ascii")
    plugins = root/"plugins"
    plugins.mkdir()
    path = plugins/"AAMeterLog.dll"
    shutil.copyfile(dll, path)
    lib = ct.WinDLL(str(path))
    try:
        lib.CreateInterface.argtypes = [ct.c_char_p, ct.POINTER(ct.c_int)]
        lib.CreateInterface.restype = ct.c_void_p
        status = ct.c_int(-1)
        obj = lib.CreateInterface(b"PluginCallbacks001",ct.byref(status))
        assert obj and status.value == 0
        slots = ct.cast(obj,ct.POINTER(ct.POINTER(ct.c_void_p))).contents
        def slot(i, result, *types):
            return ct.WINFUNCTYPE(result,ct.c_void_p,*types)(slots[i])
        init = slot(0,None,ct.c_void_p,ct.c_void_p,ct.c_bool)
        frame = slot(6,None)
        unload = slot(2,ct.c_bool)
        init(obj,None,None,False)
        frame(obj)
        assert not list(mod.rglob("*.log"))
        prefix = "[2026-12-11] [22:49:00] [SCRIPT CL] [info] "
        lines = motion(.6)
        part = "".join(prefix+s+"\r\n" for s in lines).encode()
        # A new source may be created after plugin startup.
        source = logs/"nslog2026-12-11 22-49-00.txt"
        with source.open("wb") as f:
            f.write(b"private message\n[CHAT] "+part+b"X"*800+b"\n"+part[:-4])
            f.flush()
            time.sleep(1.1)
            frame(obj)
            assert not list(mod.rglob("*.log"))
            f.write(part[-4:]+b"\n[SCRIPT CL] [info] AAM1|B|auto|test|1\n[CHAT] Private\n")
            f.flush()
            time.sleep(.35)
            frame(obj)
            out, = (mod/"logs").glob("AA-Meter-*.log")
            assert out.read_text(encoding="ascii").splitlines()==lines
            f.write(part+part[:200])
            f.flush()
            time.sleep(.35)
            frame(obj)
            f.write(("\n"+prefix+"AAM1|M|start\n").encode()+part)
            f.flush()
            assert unload(obj)
            other, = set((mod/"logs").glob("AA-Meter-*.log"))-{out}
            assert other.read_text(encoding="ascii").splitlines()==lines
        assert out.read_text(encoding="ascii").splitlines()==lines*2
        r=meter.analyze(meter.read_files([out]))
        assert r["auto_chunks"]==2 and abs(r["estimate"]["value"]-.6)<1e-4
    finally:
        ct.windll.kernel32.FreeLibrary(ct.c_void_p(lib._handle))
    print("PASS v3 log writer, split lines, chat exclusion, clean complete blocks, 0.600")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        run(Path(sys.argv[1]), Path(d)/"配置目录")
