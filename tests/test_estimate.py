import unittest
import tempfile
from pathlib import Path
import meter
from signals import trial

def motion(k, direction=1, seq=1, count=121, drift=0.0):
    rows = ["AAM1|B|auto|test|1"]
    for i in range(count):
        t = i / 120
        dx = direction * 8 * (t - .5)
        yaw = k * dx + drift*t
        rows.append(f"AAM1|F|{i}|{t:.5f}|{seq}|car|pilot|1|0|0|0|0|0.7|0|{yaw:.6f}|0|{dx-yaw:.6f}|0|500")
    return rows + [f"AAM1|E|{count}"]

class EstimateTests(unittest.TestCase):
    def test_known_unknowns(self):
        for k in (0,.1,.3,.6,.85,1):
            r = meter.analyze(motion(k) + motion(k, -1))
            est = r["estimate"]
            self.assertAlmostEqual(est["value"], k, places=4)
            self.assertGreaterEqual(est["n"], 10)
            self.assertEqual(est["directions"], 2)
            self.assertAlmostEqual(r["sample_hz"],120,delta=1)
            self.assertAlmostEqual(est["q75"], k, places=4)
            with tempfile.TemporaryDirectory() as t:
                meter.write_report(r, Path(t)/"report")
                html = (Path(t)/"report/index.html").read_text(encoding="utf8")
                self.assertIn("实测旋转跟随系数",html)
                self.assertIn(f"{k:.3f}",html)
    def test_balances_both_directions_and_ignores_outlier(self):
        rows = motion(.3,1,drift=.8)*3 + motion(.3,-1,drift=.8) + motion(.9,1)
        self.assertAlmostEqual(meter.analyze(rows)["estimate"]["value"],.3,places=4)
    def test_baseline_and_incompatible_groups(self):
        manual = trial(value=.4) + trial(phase="off",value=.1)
        est = meter.analyze(manual)["estimate"]
        self.assertAlmostEqual(est["value"],.3,places=4)
        self.assertAlmostEqual(est["offset"],.1,places=4)
        other = [s.replace("|car|","|other|") for s in motion(.8)]
        est = meter.analyze(manual+motion(.1)*2+other)["estimate"]
        self.assertEqual(est["gun"],"car")
        self.assertAlmostEqual(est["value"],.1,places=4)
        self.assertIsNone(est["offset"])

    def test_no_imputed_default(self):
        for rows in ([],trial('ads'),trial('slowdown',value=15),trial(pad=0),motion(.6,count=12)):
            self.assertIsNone(meter.analyze(rows)["estimate"])
    def test_high_rate_manual_and_partial_chunk(self):
        rows=motion(.6,count=3600)
        rows[0]="AAM1|B|rotation|test|1"
        self.assertEqual(meter.analyze(rows)["frames"],3600)
        self.assertEqual(meter.analyze(motion(.1)+motion(.9)[:-1])["frames"],121)
    def test_rate_schedule(self):
        for fps in (60,90,120,144,190,240):
            samples = []
            due = 0
            for f in range(fps*4):
                t = f/fps
                if t+0.00001 >= due:
                    samples.append(t)
                    due = max(t, due+1/120)
            self.assertLessEqual(abs(len(samples)/4-min(120,fps)),1)
        script = (Path(__file__).parents[1]/'recorder/mod/scripts/vscripts/aa_meter.nut').read_text(encoding='utf8')
        self.assertIn("1.0 / 120.0",script)
        self.assertNotIn("wait 0.020",script)
        self.assertEqual(script.count("AAM_NextSample( elapsed, due )"),2)
