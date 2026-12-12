"""Deterministic lab signals. These are not player measurements."""
from pathlib import Path


def wrap(value):
    return (value + 180) % 360 - 180


def trial(effect="rotation", phase="test", value=.30, group=1, repeats=6,
          stick=None, distance=600, pad=1, fire=0, speed=12, gun="mp_weapon_car",
          zoomed=False, delay=.025, drift=0):
    lines = [f"AAM1|B|{effect}|{phase}|{group}"]
    index = 0
    for seq in range(1, repeats + 1):
        for step in range(9):
            t = step / 8
            zoom = float(zoomed)
            rx = 0
            if effect == "rotation":
                target = 179 + speed * t * .2
                view = 179 + value * speed * t * .2
            elif effect == "slowdown":
                rx = .30
                target, view = 179 + drift*t, 177 + value * t * .2
            else:
                zoom = t
                target, view = 181 + drift*t, 179 + 2 * value * max(0, (t-.2)/.8)
            rx = rx if stick is None else stick
            line = (f"AAM1|F|{index}|{index*delay:.5f}|{seq}|{gun}|pilot|{pad}|{fire}|{zoom:.4f}|"
                    f"{rx:.4f}|0|0.7|0|{wrap(view):.6f}|0|{wrap(target-view):.6f}|0|{distance:.3f}")
            lines.append(line)
            index += 1
    lines.append(f"AAM1|E|{index}")
    return lines


def example():
    rows = ["AAM1|DEMO"]
    for effect, signals in (("rotation", (0, .60, .30)),
                            ("slowdown", (20, 13, 16.5)),
                            ("ads", (0, .75, .375))):
        for phase, value in zip(("off", "stock", "test"), signals):
            rows.extend(trial(effect, phase, value))
    return "\n".join("[SCRIPT CL] [info] " + row for row in rows) + "\n"


if __name__ == "__main__":
    (Path(__file__).resolve().parents[1]/"examples"/"synthetic.txt").write_text(example(), encoding="utf-8")
