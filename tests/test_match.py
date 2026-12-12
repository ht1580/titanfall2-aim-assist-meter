"""Synthetic engagements with simultaneous manual steering and target motion."""
from pathlib import Path
import json
import random
import tempfile
import unittest

import meter


def play(k, *, locked=False, noise=.45, chunks=16, gun="car", fire_only=False, hz=120):
    rng = random.Random(184)
    for chunk in range(chunks):
        yield "AAM1|B|auto|test|1"
        i = 0
        for segment in range(1, 6):
            stick = rng.choice([-1, 1])*rng.uniform(.10, .36)
            target = 90*stick if locked else 50*stick + rng.uniform(-28, 28)
            fire = int(fire_only or rng.random() < .72)
            steering = 70*stick + 125*stick*abs(stick)
            view = steering + k*target + 2*fire + rng.gauss(0, noise)
            if chunk == 4 and segment == 2:
                view += 28
            for j in range(int(.175*hz)+1):
                t = j/hz
                yaw = (179+t*view+180)%360-180
                error = (target-view)*(t-.085)
                yield (f"AAM1|F|{i}|{i/hz:.5f}|{segment}|{gun}|pilot|1|{fire}|1|"
                       f"{stick:.6f}|.02|.7|0|{yaw:.6f}|0|{error:.6f}|0|500")
                i += 1
        yield f"AAM1|E|{i}"


class Match(unittest.TestCase):
    def test_raw_log_multiple_maps(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/"nslog.txt"
            start = ["AAM1|M|start"]
            records = start + list(play(.6)) + start + list(play(.1))
            p.write_text("".join("[SCRIPT CL] [info] "+r+chr(10) for r in records), encoding="ascii")
            report = meter.analyze(meter.read_files([p]))
            self.assertEqual(report["auto_chunks"], 16)
            self.assertAlmostEqual(report["estimate"]["value"], .1, delta=.03)

    def test_normal_play(self):
        for k in (0, .1, .3, .6, 1):
            r = meter.analyze(play(k))
            self.assertIsNotNone(r["estimate"])
            self.assertAlmostEqual(r["estimate"]["value"], k, delta=.03)
            self.assertEqual(r["estimate"]["method"], "match")
            self.assertGreater(r["estimate"]["firing"], 0)
            self.assertFalse(any(w["effect"]=="rotation" for w in r["windows"]))
            self.assertFalse(r["warnings"]["short"])

    def test_always_firing_and_different_rates(self):
        for hz in (50, 60, 90, 120):
            r = meter.analyze(play(.3, fire_only=True, hz=hz))
            self.assertAlmostEqual(r["estimate"]["value"], .3, delta=.03)

    def test_insufficient_or_indistinguishable(self):
        for kw in (dict(locked=True), dict(chunks=2), dict(noise=60)):
            self.assertIsNone(meter.analyze(play(.6, **kw))["estimate"])

    def test_group_and_output(self):
        rows = list(play(.65, chunks=8, gun="other")) + list(play(.3))
        r = meter.analyze(rows)
        self.assertEqual(len(r["match_groups"]), 2)
        self.assertAlmostEqual(r["estimate"]["value"], .3, delta=.03)
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)/"report"
            meter.write_report(r, p)
            self.assertIn("实战", (p/"index.html").read_text(encoding="utf8"))
            self.assertTrue((p/"match.csv").exists())
            summary = json.loads((p/"summary.json").read_text(encoding="utf8"))
            self.assertNotIn("match_rows", summary)
            self.assertEqual(summary["estimate"]["gun"], "car")

    def test_breaks_and_wrong_source(self):
        for replace in (("|pilot|1|","|pilot|0|"), ("|auto|test|1","|rotation|test|1"),
                        None):
            if replace is None:
                rows = (line if "|F|" not in line or int(line.split("|")[2])%3 else
                        "AAM1|G|"+"|".join(line.split("|")[2:4])+"|crowd" for line in play(.6))
            else:
                rows = (line.replace(*replace) for line in play(.6))
            self.assertIsNone(meter.analyze(rows)["estimate"])
