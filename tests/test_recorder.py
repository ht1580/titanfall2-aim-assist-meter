"""Check the manifest, loader calling convention and wire format without a game VM."""
import json
from pathlib import Path
import re
import unittest
import meter

ROOT = Path(__file__).resolve().parents[1] / "recorder"
MANIFEST = json.loads((ROOT / "mod.json").read_text(encoding="utf-8"))
SCRIPT = (ROOT/"mod"/"scripts"/"vscripts"/MANIFEST["Scripts"][0]["Path"]).read_text(encoding="utf-8")


class Contract(unittest.TestCase):
    def test_auto_arm_after_client_initialization(self):
        cfg = MANIFEST["Scripts"][0]
        self.assertEqual(cfg["RunOn"], "CLIENT && MP")
        self.assertEqual(cfg["ClientCallback"]["After"], "AAM_Init")
        self.assertIn("global function AAM_Init", SCRIPT)
        self.assertIn("if ( !file.mapStarted )", SCRIPT)
        self.assertEqual(SCRIPT.count("AAM1|M|start"), 1)
        self.assertIn("AddCallback_OnClientScriptInit( AAM_Attach )", SCRIPT)
        self.assertIn('player.EndSignal( "OnDestroy" )', SCRIPT)
        self.assertIn('GetMapName() == "mp_lobby"', SCRIPT)
        self.assertIn('bool autoEnabled = true', SCRIPT)
        self.assertIn('AAM1|B|auto|test|1', SCRIPT)
        self.assertIn('file.autoEnabled = false', SCRIPT)
        self.assertIn('while ( file.autoBusy || file.writing )', SCRIPT)

    def test_controller_gate_before_sampling(self):
        body = SCRIPT.split("string function AAM_Sample(", 1)[1].split("void function AAM_Record(", 1)[0]
        gate = re.search(r'if\s*\(\s*!IsControllerModeActive\(\)\s*\)\s*return AAM_Gap\( index, elapsed, "controller" \)', body)
        self.assertIsNotNone(gate)
        for start in ("GetLocalClientPlayer()", "GetViewVector()", "InputGetAxis(", "TraceLine("):
            self.assertLess(gate.end(), body.index(start))
        self.assertIn("controller", meter.REASONS)

    def test_client_command_arity(self):
        self.assertFalse(MANIFEST["RequiredOnClient"])
        for command in MANIFEST["ConCommands"]:
            self.assertEqual(command["Context"], "CLIENT")
            fn = re.escape(command["Function"])
            self.assertRegex(SCRIPT, rf"global function {fn}\b")
            params = re.search(rf"void function {fn}\s*\(([^)]*)\)", SCRIPT)[1]
            # Northstar passes no arguments for a bare command, otherwise one array.
            required = sum(bool(p.strip()) and "=" not in p for p in params.split(","))
            self.assertEqual(required, 0, command["Name"])
            self.assertEqual(len(params.split(",")), 1)

    def test_recorder_layout_decodes_as_real_nslog(self):
        formats = re.findall(r'format\(\s*"([^"]+)"', SCRIPT)
        header, sticks, angles = next(formats[i:i+3] for i, x in enumerate(formats) if x.startswith("AAM1|F|"))
        gap = next(x for x in formats if x.startswith("AAM1|G|"))
        end = next(x for x in formats if x.startswith("AAM1|E|"))
        lines = ["AAM1|B|rotation|test|1"]
        for i in range(31):
            lines.append(header % (i, i*.02, 1, "mp_weapon_car", "pilot", 1, 0, 0)
                         + sticks % (0, 0, .7, 0) + angles % (i*.1, 0, i*.1, 0, 500))
        lines += [gap % (31, .62, "occluded"), end % 32]
        results = meter.analyze("[2026-12-11] [09:31:14] [SCRIPT CL] [info] "+s for s in lines)
        self.assertEqual(results["frames"], 31)
        self.assertEqual(results["rejected"]["occluded"], 1)
        self.assertAlmostEqual(results["groups"][0]["score"], .5)


if __name__ == "__main__":
    unittest.main()
