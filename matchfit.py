"""Offline partial regression for controller tracking in ordinary matches."""
import math
import statistics as st
from collections import defaultdict


def _wrap(angle):
    return (angle + 180) % 360 - 180


def collect(rows, session):
    """Disjoint time intervals. A single endpoint can start the next interval."""
    part = []
    for f in rows:
        if (isinstance(f, str) or .05 < f.zoom < .98 or abs(f.pitch) > 45
                or math.hypot(f.error_yaw, f.error_pitch) > 5
                or abs(f.rx) > .85 or abs(f.ry) > .55):
            part = []
            continue
        if part:
            a = part[-1]
            if (not 0 < f.t-a.t <= .045 or f.segment != a.segment or f.gun != a.gun
                    or f.kind != a.kind or (f.zoom >= .98) != (a.zoom >= .98)
                    or abs(f.rx-a.rx) > .18 or abs(f.ry-a.ry) > .18):
                part = []
        part.append(f)
        dt = f.t-part[0].t
        if len(part) < 4 or dt < .074:
            continue
        a = part[0]
        view = _wrap(f.yaw-a.yaw)/dt
        target = _wrap(f.yaw+f.error_yaw-a.yaw-a.error_yaw)/dt
        if (max(abs(view), abs(target)) <= 150 and abs(f.pitch-a.pitch) <= 4
                and max(p.rx for p in part)-min(p.rx for p in part) <= .25):
            # Time-weight both stick axes, including partial trigger transitions.
            def mean(key):
                return sum((getattr(p,key)+getattr(q,key))*(q.t-p.t)
                           for p,q in zip(part,part[1:]))/(2*dt)
            yield dict(session=session, segment=a.segment, start=a.t, end=f.t, gun=f.gun,
                       kind=f.kind, zoom="zoom" if f.zoom >= .98 else "hip",
                       rx=mean("rx"), ry=mean("ry"), dx=f.rx-a.rx, fire=mean("fire"),
                       view=view, target=target)
        part = [f]


def dot(u, v):
    return sum(x*y for x,y in zip(u,v))


def residual(col, basis):
    for b in basis:
        weight = dot(col, b)
        col = [x-weight*y for x,y in zip(col, b)]
    return col


def fit(rows):
    # Remove the same input components from both speeds. Skip constant or
    # redundant controls, e.g. when every interval contains sustained fire.
    x = [w["rx"] for w in rows]
    controls = [[1.]*len(rows), x, [v*abs(v) for v in x]]
    controls.extend([w[k] for w in rows] for k in ("dx", "ry", "fire"))
    y = [w["view"] for w in rows]
    t = [w["target"] for w in rows]
    weights = [1.]*len(rows)
    for _ in range(4):
        basis = []
        for col in controls:
            r = residual([a*b for a,b in zip(col,weights)], basis)
            norm = math.sqrt(dot(r,r))
            if norm > 1e-7:
                basis.append([a/norm for a in r])
        tx = residual([a*b for a,b in zip(t,weights)], basis)
        vy = residual([a*b for a,b in zip(y,weights)], basis)
        var = dot(tx,tx)
        mass = dot(weights, weights)
        center = dot([a*b for a,b in zip(t,weights)],weights)/mass
        spread = sum(((v-center)*w)**2 for v,w in zip(t,weights))
        if var < max(9*mass, .06*spread):
            return None
        beta = dot(tx,vy)/var
        errors = [abs(a-beta*b)/w for a,b,w in zip(vy,tx,weights)]
        cutoff = max(.5, 2*st.median(errors))
        weights = [math.sqrt(cutoff/max(cutoff,e)) for e in errors]
    return beta, math.sqrt(var/mass), st.median(errors)


def solve(rows):
    buckets = defaultdict(list)
    for w in rows:
        buckets[w["gun"], w["kind"], w["zoom"]].append(w)
    groups = []
    for (gun,kind,zoom), samples in buckets.items():
        sessions = sorted({w["session"] for w in samples})
        info = dict(method="match", group="auto", gun=gun, kind=kind, zoom=zoom,
                    n=len(samples), chunks=len(sessions), firing=sum(s["fire"] > 0 for s in samples),
                    value=None, reason="short")
        groups.append(info)
        if len(samples) < 24 or len(sessions) < 5:
            continue
        info["reason"] = "coupled"
        full = fit(samples)
        if not full:
            continue
        value, signal, noise = full
        info.update(raw=value, signal=signal, noise=noise, reason="unstable")
        # Keep all windows from a recording chunk together during sensitivity checks.
        folds = {sid:i%5 for i,sid in enumerate(sessions)}
        checks = [fit([w for w in samples if folds[w["session"]] != j]) for j in range(5)]
        if not all(checks):
            continue
        trials = [v[0] for v in checks]
        info.update(low=min(trials), high=max(trials))
        if (max(abs(x-value) for x in trials) > .12 or noise > .6*signal
                or not -.10 <= value <= 1.10):
            continue
        info.update(value=max(0.,min(1.,value)), reason="")
    return sorted(groups, key=lambda g:(g["value"] is not None, g["n"]), reverse=True)
