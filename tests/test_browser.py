"""The browser-only page must send exactly what watchdcf.py sends. Needs node for the comparison."""
import json
import random
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build_site
import watchdcf as w

T0, YEARS = 1767225600, 8                                # from 2026-01-01
NODE = shutil.which("node")
SCRIPT = """
const fs = require('fs');
eval(fs.readFileSync(process.argv[1], 'utf8'));
const jobs = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify(jobs.map(([p, m, o]) => [WatchCode.frame(p, m, o).join(''), WatchCode.stationOffset(p, m, o)])));
"""


class Browser(unittest.TestCase):
    def tearDown(self):
        w.set_offset(None)

    @unittest.skipUnless(NODE, "node is not installed")
    def test_same_signal_as_python(self):
        r = random.Random(2)
        special = [w._utc(y, mo, d, h) + 60 * k
                   for y in range(2026, 2034)
                   for mo, d, h in ((1, 1, 0), (2, 28, 23), (3, 1, 0), (12, 31, 15),
                                    (3, w._nth_sunday(y, 3, -1).day, 1), (10, w._nth_sunday(y, 10, -1).day, 1),
                                    (3, w._nth_sunday(y, 3, 1).day, 0), (11, w._nth_sunday(y, 11, 0).day, 0))
                   for k in (-62, -61, -60, -59, -2, -1, 0, 1)]
        jobs = [(p, int(m), o) for o in (None, 8, -3.5, 5.75) for p in w.PROTOCOLS
                for m in special + [T0 + 60 * r.randrange(525600 * YEARS) for _ in range(500)]]
        out = subprocess.run([NODE, "-e", SCRIPT, str(ROOT / "ui/web/protocol.js")], input=json.dumps(jobs),
                             capture_output=True, text=True, check=True, timeout=120)
        offset = "unset"
        for (p, m, o), (frame, station) in zip(jobs, json.loads(out.stdout), strict=True):
            if o != offset:
                offset = o
                w.set_offset(o)
            self.assertEqual(("".join(w.frame_tenths(p, m)), w.station_offset(p, m)), (frame, station), (p, m, o))

    def test_site_is_up_to_date(self):
        self.assertEqual((ROOT / "docs/index.html").read_text("utf-8"), build_site.page(),
                         "run: python build_site.py")


if __name__ == "__main__":
    unittest.main()
