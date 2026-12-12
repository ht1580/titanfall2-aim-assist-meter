"""Offline measurement of controller responses from AA Meter v1 records."""
import argparse
import csv
import json
import math
import os
import re
import statistics as st
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import matchfit
from report import render

EFFECTS = ("rotation", "slowdown", "ads")
PHASES = ("off", "stock", "test")
REASONS = {"controller", "player", "weapon", "target", "crowd", "occluded", "state", "error"}
MIN_WINDOWS = 3


@dataclass(frozen=True)
class Frame:
    index: int
    t: float
    segment: int
    gun: str
    kind: str
    pad: int
    fire: int
    zoom: float
    rx: float
    ry: float
    lx: float
    ly: float
    yaw: float
    pitch: float
    error_yaw: float
    error_pitch: float
    distance: float


def delta(a, b):
    return (a - b + 180) % 360 - 180


def wrap_record(line):
    # Accept clean exports or native Northstar client messages, never chat.
    line = line.strip().lstrip("\ufeff")
    if line.startswith("AAM1|"):
        return line
    if "AAM1|" not in line:
        return ""
    match = re.fullmatch(r"(?:\[[^\]\r\n]{1,50}\]\s*){0,3}\[SCRIPT CL\]\s*(?:\[info\]\s*)?(AAM1\|.*)", line)
    return match[1] if match else ""


def parse_row(p, index):
    if len(p) not in (5, 19) or int(p[2]) != index or not 0 <= float(p[3]) <= 40:
        raise ValueError
    if p[1] == "G" and len(p) == 5 and p[4] in REASONS:
        return p[4]
    if p[1] != "F" or len(p) != 19:
        raise ValueError
    nums = list(map(float, p[9:]))
    f = Frame(index, float(p[3]), int(p[4]), p[5], p[6], int(p[7]), int(p[8]), *nums)
    if not (all(map(math.isfinite, nums)) and 1 <= f.segment <= 10000
            and re.fullmatch("[a-zA-Z0-9_]{1,80}", f.gun) and f.kind in ("pilot", "npc", "titan")
            and f.pad in (0, 1) and f.fire in (0, 1) and 0 <= f.zoom <= 1
            and max(map(abs, nums[1:5])) <= 1.01 and max(map(abs, nums[5:9])) <= 720
            and 0 < f.distance <= 100000):
        raise ValueError
    # v1.0.0 captured non-controller rows. Convert them to hard boundaries
    # before they can enter a report, even if the rest of the session is valid.
    return f if f.pad == 1 else "controller"


def sessions(lines, warnings, sources):
    demo = False
    header = None
    rows = []
    for line in lines:
        if line is None:
            demo = False
            if header:
                warnings["incomplete"] += 1
            header = None
            continue
        record = wrap_record(line)
        if not record:
            continue
        p = record.split("|")
        if record == "AAM1|DEMO" and not header:
            demo = True
        elif p[1] == "B":
            sources.add(demo)
            if header:
                warnings["incomplete"] += 1
            rows, header = [], None
            if p == ["AAM1", "B", "auto", "test", "1"]:
                header = ("auto", "test", "auto")
            elif (len(p) == 5 and p[2] in EFFECTS and p[3] in PHASES
                    and re.fullmatch("[1-9]", p[4])):
                header = tuple(p[2:])
            else:
                warnings["bad_record"] += 1
        elif header:
            try:
                if p[1] == "E":
                    if len(p) != 3 or int(p[2]) != len(rows):
                        raise ValueError
                    yield header, rows
                    header = None
                elif len(rows) < 4096:
                    rows.append(parse_row(p, len(rows)))
                else:
                    raise ValueError
            except (ValueError, OverflowError):
                warnings["bad_record"] += 1
                header = None
    if header:
        warnings["incomplete"] += 1


def reject_frame(f, effect):
    if not f.pad:
        return "controller"
    if f.fire:
        return "fire"
    if abs(f.pitch) > 35 or math.hypot(f.error_yaw, f.error_pitch) > 4.5:
        return "offset"
    if effect == "slowdown":
        if abs(f.ry) > .06 or not .12 <= abs(f.rx) <= .82:
            return "stick"
    elif math.hypot(f.rx, f.ry) > .06:
        return "manual"
    if effect != "ads" and .05 < f.zoom < .98:
        return "zoom"
    return ""


def segments(rows, effect, rejected):
    part = []
    for f in rows:
        why = f if isinstance(f, str) else reject_frame(f, effect)
        if why:
            rejected[why] += 1
            if part:
                yield part
                part = []
            continue
        if part:
            last = part[-1]
            gap = not 0 < f.t-last.t <= .09
            changed = (last.segment, last.gun, last.kind) != (f.segment, f.gun, f.kind)
            cross = effect != "ads" and (f.zoom >= .98) != (last.zoom >= .98)
            if gap or changed or cross:
                if gap:
                    rejected["timing"] += 1
                yield part
                part = []
        part.append(f)
    if part:
        yield part


def windows(part, effect):
    if effect == "ads":
        start = None
        for i, f in enumerate(part):
            if f.zoom <= .15:
                start = i
            elif start is not None:
                if f.t-part[start].t > 1.3 or f.zoom < part[i-1].zoom - .02:
                    start = None
                elif f.zoom >= .98:
                    if i-start >= 3:
                        yield part[start:i+1]
                    start = None
    else:
        start = 0
        for i, f in enumerate(part):
            if i-start >= 4 and f.t-part[start].t >= .16:
                yield part[start:i+1]
                start = i


def slope(x, y):
    xm, ym = st.mean(x), st.mean(y)
    return sum((a-xm)*(b-ym) for a, b in zip(x, y)) / sum((a-xm)**2 for a in x)


def measure(part, effect):
    first = part[0]
    dt = part[-1].t-first.t
    times = [f.t-first.t for f in part]
    vx = [delta(f.yaw, first.yaw) for f in part]
    vy = [delta(f.pitch, first.pitch) for f in part]
    tx = [delta(f.yaw+f.error_yaw, first.yaw+first.error_yaw) for f in part]
    ty = [delta(f.pitch+f.error_pitch, first.pitch+first.error_pitch) for f in part]
    radius = math.hypot(first.error_yaw, first.error_pitch)
    rx = [f.rx for f in part]
    if dt < .04 or any(abs(a-b) > 5 for a, b in zip(vx, vx[1:])):
        return None, "jump"
    if effect == "rotation":
        path = sum(abs(a-b) for a, b in zip(tx, tx[1:]))
        if (abs(tx[-1]) < 1 or abs(tx[-1]) > 90*dt or abs(tx[-1]) < .82*path
                or max(map(abs, ty)) > .7 or max(map(abs, vy)) > .8):
            return None, "motion"
        value = slope(tx, vx)
        control = abs(tx[-1])/dt
    else:
        if max(math.hypot(x, y) for x, y in zip(tx, ty)) > .25:
            return None, "moving"
        if effect == "ads":
            if radius < .8:
                return None, "center"
            value = (vx[-1]*first.error_yaw + vy[-1]*first.error_pitch) / (radius*radius)
            control = radius
        else:
            if max(rx)-min(rx) > .04 or max(map(abs, vy)) > .6:
                return None, "unstable"
            value = abs(slope(times, vx))
            control = st.median(rx)
    return dict(start=first.t, end=part[-1].t, n=len(part), segment=first.segment,
                view_yaw=vx[-1], view_pitch=vy[-1], target_yaw=tx[-1], target_pitch=ty[-1],
                distance=st.median(f.distance for f in part), control=control,
                response=value), ""


def bound(x):
    return max(0.0, min(1.0, x))


def describe(values):
    med = st.median(values)
    return dict(n=len(values), median=med, mad=st.median(abs(x-med) for x in values))


def summarize(key, buckets):
    effect, group, gun, kind, zoom, direction = key
    notes = []
    item = dict(effect=effect, group=group, gun=gun, kind=kind, zoom=zoom, notes=notes, direction=direction,
                raw=None, score=None, relative=None, nominal=None, relative_raw=None, phases={})
    stats = item["phases"]
    for phase, samples in buckets.items():
        stats[phase] = dict(**describe([s["response"] for s in samples]),
                            distance=st.median(s["distance"] for s in samples),
                            control=st.median(s["control"] for s in samples))
    if stats.get("test", {}).get("n", 0) < MIN_WINDOWS:
        notes.append("need_test")
        return item
    test = stats["test"]
    ready = {}
    for phase in (() if group == "auto" else ("off", "stock")):
        ref = stats.get(phase)
        if not ref or ref["n"] < MIN_WINDOWS:
            notes.append("need_"+phase)
            continue
        tol = .03 if effect == "slowdown" else (.35*test["control"] if effect == "rotation" else .35)
        if (abs(ref["distance"]/test["distance"]-1) > .20
                or abs(test["control"]-ref["control"]) > tol):
            notes.append("mismatch_"+phase)
            continue
        ready[phase] = ref["median"]
    off, stock = ready.get("off"), ready.get("stock")
    value = test["median"]
    if effect == "slowdown":
        if group == "auto":
            notes.append("speed_only")
        if off is None or off < 1:
            if off is not None:
                notes.append("weak")
            return item
        raw = 1-value/off
    else:
        raw = value - (off if off is not None else 0)
        if off is None:
            notes.append("uncalibrated")
    item.update(raw=raw, score=bound(raw))
    if not 0 <= raw <= 1:
        notes.append("outside")
    if test["mad"] > (.12*off if effect == "slowdown" else .12):
        notes.append("spread")
    if stock is not None and off is not None:
        span = off-stock if effect == "slowdown" else stock-off
        noise = max(stats[p]["mad"] for p in ("off", "stock"))
        if span < max(.05*off if effect=="slowdown" else .05, 2*noise):
            notes.append("weak")
        else:
            relative = (value-off)/(stock-off)
            item.update(relative_raw=relative, relative=bound(relative), nominal=.6*bound(relative))
            if not 0 <= relative <= 1:
                notes.append("relative_outside")
    return item


def rotation_estimate(groups, windows_by_key):
    """Estimate horizontal follow from measured motion, without a stock constant."""
    estimates = []
    for g in groups:
        if g["effect"] != "rotation" or g["raw"] is None:
            continue
        key = tuple(g[k] for k in ("effect", "group", "gun", "kind", "zoom", "direction"))
        rows = windows_by_key[key]["test"]
        samples = [w["response"] for w in rows]
        sides = [[w["response"] for w in rows if sign*w["target_yaw"] > 0] for sign in (-1, 1)]
        balanced = min(map(len, sides)) >= MIN_WINDOWS
        # Balance the two directions only when each has independent support.
        raw = st.mean(map(st.median, sides)) if balanced else st.median(samples)
        offset = None
        if "need_off" not in g["notes"] and "mismatch_off" not in g["notes"] and "off" in g["phases"]:
            offset = g["phases"]["off"]["median"]
        raw -= offset or 0.0
        low, _, high = st.quantiles(samples, n=4, method="inclusive")
        estimates.append(dict(value=bound(raw), raw=raw, n=len(samples), directions=sum(bool(x) for x in sides),
                              balanced=balanced, sides=list(map(len, sides)), q25=low-(offset or 0.0),
                              q75=high-(offset or 0.0), offset=offset, group=g["group"], gun=g["gun"],
                              kind=g["kind"], zoom=g["zoom"]))
    # Never pool incompatible settings or mix auto observations with manual trials.
    return max(estimates, key=lambda e: (e["group"] == "auto", e["n"], e["balanced"]), default=None)


def analyze(lines):
    warnings, rejected = Counter(), Counter()
    groups = defaultdict(lambda: defaultdict(list))
    sources = set()
    seconds = 0.0
    intervals = 0
    result = dict(match_rows=[], match_groups=[], estimate=None, sample_hz=None, sessions=0, auto_chunks=0, frames=0, samples=[], windows=[], rejected=rejected, warnings=warnings)
    for sid, ((mode, phase, group), rows) in enumerate(sessions(lines, warnings, sources), 1):
        result["sessions"] += 1
        auto = mode == "auto"
        result["auto_chunks"] += int(auto)
        base = dict(session=sid, effect=mode, phase=phase, group=group)
        if auto:
            result["match_rows"].extend(matchfit.collect(rows, sid))
        previous = None
        for f in rows:
            if isinstance(f, Frame):
                if previous is not None and 0 < f.t - previous.t <= .09:
                    seconds += f.t - previous.t
                    intervals += 1
                if auto:
                    # Count each sample once, even though three different windows are tested.
                    reasons = [reject_frame(f, e) for e in EFFECTS]
                    why = reasons[0] if all(reasons) else ""
                    if why:
                        rejected[why] += 1
                else:
                    why = reject_frame(f, mode)
                result["samples"].append(dict(**base, **asdict(f), filter=why))
            elif auto:
                rejected[f] += 1
            previous = f if isinstance(f, Frame) else None

        for effect in (EFFECTS if auto else (mode,)):
            base["effect"] = effect
            filtered = Counter() if auto else rejected
            for part in segments(rows, effect, filtered):
                zoom = "transition" if effect=="ads" else ("zoom" if part[0].zoom >= .98 else "hip")

                for window in windows(part, effect):
                    measured, why = measure(window, effect)
                    if why:
                        rejected[why] += 1
                        continue
                    direction = ""
                    if effect == "slowdown":
                        direction = "X+" if measured["control"] > 0 else "X-"
                    key = (effect, group, part[0].gun, part[0].kind, zoom, direction)
                    record = dict(**base, gun=key[2], kind=key[3], zoom=zoom, direction=direction, **measured)
                    result["windows"].append(record)
                    groups[key][phase].append(record)
            if auto and effect == "rotation" and filtered["timing"]:
                rejected["timing"] += filtered["timing"]
    result["demo"] = True in sources
    if len(sources) > 1:
        warnings["mixed"] += 1
        result.update(match_rows=[], groups=[], windows=[], samples=[], frames=0, sessions=0, auto_chunks=0)
        return result
    result["frames"] = len(result["samples"])
    result["groups"] = [summarize(k, v) for k, v in sorted(groups.items())]
    result["estimate"] = rotation_estimate(result["groups"], groups)
    result["match_groups"] = matchfit.solve(result["match_rows"])
    if result["match_groups"] and result["match_groups"][0]["value"] is not None:
        result["estimate"] = result["match_groups"][0]
    result["sample_hz"] = intervals / seconds if seconds else None
    if not result["sessions"]:
        warnings["missing"] += 1
    elif not result["windows"] and not result["estimate"]:
        warnings["short"] += 1
    if any("need_test" in g["notes"] for g in result["groups"]):
        warnings["need_test"] += 1
    return result


def write_report(result, dest):
    dest.mkdir(parents=True, exist_ok=False)
    for name, key in (("frames", "samples"), ("windows", "windows"), ("match", "match_rows")):
        if key == "match_rows" and not result[key]:
            continue
        rows = result[key]
        with (dest/(name+".csv")).open("w", newline="", encoding="utf-8-sig") as f:
            if rows:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
    summary = {k:v for k,v in result.items() if k not in ("samples", "windows", "match_rows")}
    summary["match_count"] = len(result["match_rows"])
    summary["valid_windows"] = len(result["windows"])
    (dest/"summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    (dest/"index.html").write_text(render(summary), encoding="utf-8")


def read_files(files):
    for path in files:
        with path.open("r", encoding="utf-8-sig", errors="replace") as f:
            # Raw Northstar logs can span maps. Use the newest marker for
            # automatic chunks only, preserving explicitly labelled trials.
            last = 0
            for i, line in enumerate(f, 1):
                if "AAM1|M|start" in line and wrap_record(line) == "AAM1|M|start":
                    last = i
            f.seek(0)
            skip = False
            for i, line in enumerate(f, 1):
                if i <= last:
                    row = wrap_record(line)
                    if row.startswith("AAM1|B|"):
                        skip = row.startswith("AAM1|B|auto|")
                    if skip:
                        continue
                yield line
        yield None


def main():
    # Piped Windows output otherwise uses the local ANSI code page.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty() and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="AA Meter | Titanfall 2 offline controller analysis")
    parser.add_argument("logs", nargs="*", type=Path, help="AA Meter log or Northstar log from the match")
    parser.add_argument("-o", "--out", type=Path, help="New output directory")
    parser.add_argument("--no-open", action="store_true", help="Do not open the HTML report")
    args = parser.parse_args()
    if not args.logs:
        from tkinter import Tk, filedialog
        app = Tk()
        app.withdraw()
        args.logs = list(map(Path, filedialog.askopenfilenames(title="选择 AA Meter 专用日志或 Northstar 日志",
                         filetypes=[("Northstar logs", "*.txt *.log"), ("All", "*.*")])))
        app.destroy()
        if not args.logs:
            return
    dest = args.out or args.logs[0].resolve().parent/("AA-Report-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    try:
        result = analyze(read_files(list(dict.fromkeys(p.resolve() for p in args.logs))))
        write_report(result, dest)
        print(dest/"index.html")
        print("Sessions:", result["sessions"], "match windows:", len(result["match_rows"]),
              "component windows:", len(result["windows"]))
        estimate = result["estimate"]
        print("Horizontal follow:", f'{estimate["value"]:.3f}' if estimate else "insufficient data")
        if os.name == "nt" and not args.no_open:
            os.startfile(str((dest/"index.html").resolve()))
    except OSError as e:
        if getattr(sys, "frozen", False) and not args.no_open:
            from tkinter import messagebox
            messagebox.showerror("AA Meter", str(e))
        raise SystemExit(str(e))


if __name__ == "__main__":
    main()
