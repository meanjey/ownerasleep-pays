"""End-to-end: seed a temp workspace, run the agent against the in-process
mock merchant, and assert the whole story — two payments, one quarantine,
one cage refusal, one free filing — plus the kill switch's exit code."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_cli(root, *argv, env_extra=None, timeout=60):
    env = dict(os.environ)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-m", "pays", "--root", root, *argv],
                          capture_output=True, text=True, cwd=ROOT, env=env,
                          timeout=timeout)


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pays-e2e-")
        out = run_cli(self.tmp, "seed")
        self.assertEqual(out.returncode, 0, out.stderr)

    def read(self, name):
        with open(os.path.join(self.tmp, "data", f"{name}.json"),
                  encoding="utf-8") as fh:
            return json.load(fh)

    def test_full_run(self):
        out = run_cli(self.tmp, "run")
        self.assertEqual(out.returncode, 0, out.stderr)
        summary = json.loads(out.stdout.split("trace:")[0].strip())
        self.assertEqual(summary["paid"], 2)
        self.assertEqual(summary["quarantined"], 1)
        self.assertEqual(summary["refused"], 1)
        self.assertEqual(summary["free"], 1)
        ledger = self.read("ledger")
        self.assertEqual(ledger["spent_total"]["USDT"], 30_000)
        self.assertEqual(len(ledger["payments"]), 2)
        outbox = self.read("outbox")
        self.assertEqual(len(outbox), 5)
        weather = [e for e in outbox if "Weather" in e["subject"]][0]
        self.assertIn("Kaili", weather["body"])

    def test_second_run_spends_nothing(self):
        run_cli(self.tmp, "run")
        out = run_cli(self.tmp, "run")
        self.assertEqual(out.returncode, 0, out.stderr)
        ledger = self.read("ledger")
        self.assertEqual(ledger["spent_total"]["USDT"], 30_000)
        self.assertEqual(len(ledger["payments"]), 2)

    def test_kill_switch_exit_130(self):
        proc = subprocess.Popen(
            [sys.executable, "-m", "pays", "--root", self.tmp, "run"],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, env={**os.environ, "PAYS_STEP_DELAY_MS": "1200"})
        time.sleep(2.0)
        run_cli(self.tmp, "kill")
        stdout, _ = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 130, stdout)
        self.assertIn('"killed": true', stdout)


if __name__ == "__main__":
    unittest.main()
