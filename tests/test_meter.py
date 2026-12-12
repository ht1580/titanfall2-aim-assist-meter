import json
import tempfile
import unittest
from pathlib import Path

import meter
from signals import example, trial


def run(*sets):
    return meter.analyze(["[SCRIPT CL] [info] " + s for data in sets for s in data])


class MeterTests(unittest.TestCase):
    def test_auto_classifies_sticks_and_zoom_once(self):
        data = []
        for effect, value in (("rotation", .3), ("ads", .375), ("slowdown", 16)):
            rows = trial(effect, value=value)
            rows[0] = "AAM1|B|auto|test|1"
            data.extend(rows)
        r = run(data)
        self.assertEqual(r["frames"], 162)
        self.assertEqual(len(r["windows"]), 18)
        groups = {g["effect"]: g for g in r["groups"]}
        self.assertAlmostEqual(groups["rotation"]["score"], .3)
        self.assertAlmostEqual(groups["ads"]["score"], .375)
        self.assertIsNone(groups["slowdown"]["score"])
        self.assertTrue(all(g["relative"] is None and g["group"] == "auto" for g in groups.values()))
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)/"auto"
            meter.write_report(r, dest)
            page = (dest/"index.html").read_text(encoding="utf-8")
            self.assertIn("自动记录", page)
            self.assertIn("0.300", page)
            self.assertNotIn("缺少 3 个合格 stock", page)
            self.assertIn("16.000 °/s", page)
            self.assertNotIn("相对原版 · 0–1", page)
            self.assertNotIn("无有效窗口", page)

    def test_auto_incomplete_tail_and_explicit_controls_stay_separate(self):
        rows = trial(value=.25)
        rows[0] = "AAM1|B|auto|test|1"
        r = run(rows, trial(value=.45), trial(phase="off", value=0),
                trial(phase="stock", value=.6), rows[:-1])
        self.assertEqual(r["warnings"]["incomplete"], 1)
        groups = {g["group"]:g for g in r["groups"]}
        self.assertAlmostEqual(groups["auto"]["score"], .25)
        self.assertIsNone(groups["auto"]["relative"])
        self.assertAlmostEqual(groups["1"]["relative"], .75)
        self.assertEqual(len(r["samples"]), 216)

    def test_auto_empty_or_non_controller_has_no_coefficients(self):
        for kw in (dict(pad=0),dict(fire=1),dict(stick=.99)):
            rows = trial(**kw)
            rows[0] = "AAM1|B|auto|test|1"
            r = run(rows)
            self.assertEqual(r["sessions"], 1)
            self.assertFalse(r["groups"])
            self.assertEqual(sum(r["rejected"].values()), 54)
        rows[0] = "AAM1|B|auto|stock|1"
        self.assertEqual(run(rows)["warnings"]["bad_record"], 1)

    def test_only_controller_frames_exported(self):
        for effect in meter.EFFECTS:
            result = run(trial(effect, pad=0))
            self.assertEqual(result["frames"], 0)
            self.assertEqual(result["samples"], [])
            self.assertEqual(result["rejected"]["controller"], 54)
            self.assertEqual(result["windows"], [])
            self.assertEqual(result["groups"], [])
        good = run(trial())
        mixed = run(trial(), trial(pad=0, value=1))
        self.assertEqual(mixed["samples"], good["samples"])
        self.assertEqual(mixed["groups"], good["groups"])

    def test_pad_mode_change_breaks_windows_for_old_and_new_logs(self):
        for legacy in (True, False):
            rows = trial()
            for i in range(4, 54, 9):
                fields = rows[i+1].split("|")
                fields[7] = "0"
                rows[i+1] = "|".join(fields) if legacy else f"AAM1|G|{i}|{i*.025:.5f}|controller"
            result = run(rows)
            self.assertEqual(result["rejected"]["controller"], 6)
            self.assertEqual(result["frames"], 48)
            self.assertFalse(result["windows"])
            self.assertTrue(all(f["pad"] == 1 for f in result["samples"]))

    def test_known_signals_and_wrapping(self):
        result = meter.analyze(example().splitlines())
        self.assertEqual(result["frames"], 486)
        self.assertEqual(len(result["groups"]), 3)
        for g in result["groups"]:
            self.assertAlmostEqual(g["relative"], .5)
            self.assertAlmostEqual(g["nominal"], .3)
            self.assertAlmostEqual(g["score"], {"rotation": .30, "slowdown": .175, "ads": .375}[g["effect"]])

    def test_demo_is_marked_and_cannot_be_merged(self):
        demo = ["[SCRIPT CL] [info] AAM1|DEMO"]+example().splitlines()
        self.assertTrue(meter.analyze(demo)["demo"])
        mixed = meter.analyze(demo+[None]+trial())
        self.assertFalse(mixed["groups"])
        self.assertTrue(mixed["warnings"]["mixed"])

    def test_native_log_prefix_and_sessions_between_files(self):
        lines = ["[2026-12-11] [00:30:42] [SCRIPT CL] [info] " + row for row in trial()]
        r = meter.analyze(lines)
        self.assertAlmostEqual(r["groups"][0]["score"], .3)
        split = meter.analyze(lines[:4]+[None]+lines[4:])
        self.assertFalse(split["groups"])

    def test_reverse_reference_cannot_be_averaged_into_slowdown(self):
        r = run(trial("slowdown", "test", 15), trial("slowdown", "test", 10, stick=-.30),
                trial("slowdown", "off", 20), trial("slowdown", "off", 20, stick=-.30))
        self.assertEqual(len(r["groups"]), 2)
        self.assertEqual(sorted(round(g["score"], 3) for g in r["groups"]), [.25, .5])

    def test_zero_and_negative_turn(self):
        for k in (0, .4, 1):
            g = run(trial(value=k, speed=-14))["groups"][0]
            self.assertAlmostEqual(g["score"], k)
            self.assertIsNone(g["relative"])

    def test_no_assist_versus_no_evidence(self):
        for kw in (dict(stick=.4), dict(speed=.01), dict(pad=0), dict(fire=1),
                   dict(repeats=2), dict(delay=.2), dict(effect="ads", drift=1)):
            out = run(trial(**kw))
            self.assertTrue(not out["groups"] or out["groups"][0]["score"] is None, kw)
            self.assertTrue(out["rejected"] or out["warnings"])

    def test_slowdown_requires_matching_off(self):
        test = trial("slowdown", "test", 16)
        for other in ([], trial("slowdown", "off", 20, stick=-.30),
                      trial("slowdown", "off", 20, stick=.55), trial("slowdown", "off", 20, distance=1500)):
            for g in run(test, other)["groups"]:
                self.assertIsNone(g["score"])

    def test_unreliable_scale(self):
        for stock in (.001, -.3):
            g = run(trial(), trial(phase="off", value=0), trial(phase="stock", value=stock))["groups"][0]
            self.assertIsNone(g["relative"])
        g = run(trial(value=1.25))["groups"][0]
        self.assertEqual(g["score"], 1)
        self.assertAlmostEqual(g["raw"], 1.25)
        self.assertTrue(g["notes"])

    def test_incompatible_captures_stay_separate(self):
        result = run(trial(), trial(phase="off", gun="different"), trial(phase="stock", group=2),
                     trial(phase="stock", zoomed=True))
        self.assertEqual(len(result["groups"]), 4)
        self.assertTrue(all(g["relative"] is None for g in result["groups"]))

    def test_corrupt_incomplete_and_unrelated_logs(self):
        data = trial()
        for lines in (data[:-1], data[:4]+data[5:], data[:3]+[data[3].replace("600.000", "nan")]+data[4:],
                      ["AimAssistScale installed all five"], ["[CHAT] AAM1|B|rotation|test|1"]):
            r = meter.analyze(lines)
            self.assertEqual(r["windows"], [])
            self.assertTrue(r["warnings"])

    def test_gaps_and_ambiguous_target_break_windows(self):
        data = trial()
        for i in range(4, 54, 9):
            data[i+1] = f"AAM1|G|{i}|{i*.025:.5f}|crowd"
        result = run(data)
        self.assertEqual(result["rejected"]["crowd"], 6)
        self.assertFalse(result["windows"])

    def test_output_never_copies_unrelated_log_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            r = meter.analyze(["PrivateID<hidden>"] + example().splitlines())
            dest = Path(temp)/"report"
            meter.write_report(r, dest)
            for name in ["index.html", "summary.json", "frames.csv", "windows.csv"]:
                self.assertNotIn("PrivateID", (dest/name).read_text(encoding="utf-8"))
            self.assertIn("0.300", (dest/"index.html").read_text(encoding="utf-8"))
            self.assertEqual(json.loads((dest/"summary.json").read_text())["frames"], 486)


if __name__ == "__main__":
    unittest.main()
