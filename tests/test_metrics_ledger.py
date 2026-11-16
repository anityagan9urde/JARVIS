import sqlite3
import subprocess
import unittest
from datetime import datetime, timedelta, timezone

import support

SMI = "NVIDIA GeForce RTX 4070 SUPER, 12282, 1008, 8, 41, 23.51\n"


def fake_run(text):
    def run(*args, **kwargs):
        return subprocess.CompletedProcess(args, 0, stdout=text, stderr="")

    return run


class MetricsLedgerTests(unittest.TestCase):
    def setUp(self):
        from app import ledger, metrics

        self.metrics = metrics
        self.ledger = ledger
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        metrics.setup(self.connection)

    def test_record_and_series(self):
        self.metrics.record(self.connection, "gpu.util", 8, source="test")
        self.metrics.record(self.connection, "gpu.util", 12.5)
        self.metrics.record(self.connection, "cpu.percent", 3)
        rows = self.metrics.series(self.connection, "gpu.util")
        self.assertEqual([row["value"] for row in rows], [8.0, 12.5])
        self.assertEqual(rows[0]["tags"], {"source": "test"})
        self.assertEqual(rows[1]["tags"], {})
        future = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
        self.assertEqual(self.metrics.series(self.connection, "gpu.util", since=future), [])
        self.assertEqual(len(self.metrics.series(self.connection, "gpu.util", limit=1)), 1)

    def test_record_rejects_non_finite(self):
        for bad in (float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                self.metrics.record(self.connection, "x", bad)

    def test_prune_removes_old_rows(self):
        old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
        self.connection.execute("INSERT INTO metrics (ts, name, value, tags) VALUES (?, 'old', 1, '{}')", (old,))
        self.metrics.record(self.connection, "new", 1)
        self.assertEqual(self.metrics.prune(self.connection, keep_days=30), 1)
        self.assertEqual(self.metrics.series(self.connection, "old"), [])
        self.assertEqual(len(self.metrics.series(self.connection, "new")), 1)

    def test_parse_nvidia_smi_line(self):
        gpu = self.ledger.parse_nvidia_smi(SMI)
        self.assertEqual(gpu["name"], "NVIDIA GeForce RTX 4070 SUPER")
        self.assertEqual(gpu["vram_total_mb"], 12282)
        self.assertEqual(gpu["vram_used_mb"], 1008)
        self.assertEqual(gpu["util"], 8)
        self.assertEqual(gpu["temp_c"], 41)
        self.assertAlmostEqual(gpu["power_w"], 23.51)

    def test_parse_nvidia_smi_garbage_returns_none(self):
        for text in ("", "\n", "not, enough", "a, b, c, d, e, f", "GPU, [N/A], 10, 1, 2, 3"):
            self.assertIsNone(self.ledger.parse_nvidia_smi(text), text)

    def test_parse_tolerates_unsupported_power(self):
        gpu = self.ledger.parse_nvidia_smi("Some GPU, 8192, 100, 3, 40, [N/A]")
        self.assertEqual(gpu["vram_used_mb"], 100)
        self.assertIsNone(gpu["power_w"])

    def test_sample_with_gpu(self):
        sample = self.ledger.sample(run=fake_run(SMI))
        self.assertEqual(sample["gpu"]["vram_used_mb"], 1008)
        for field in ("ts", "cpu_percent", "ram_used_mb", "ram_total_mb", "disk_free_gb", "worker_cpu_percent", "worker_rss_mb"):
            self.assertIn(field, sample)
        self.assertGreater(sample["ram_total_mb"], 0)

    def test_sample_survives_missing_nvidia_smi(self):
        def missing(*args, **kwargs):
            raise FileNotFoundError("nvidia-smi")

        def slow(*args, **kwargs):
            raise subprocess.TimeoutExpired("nvidia-smi", 5)

        for run in (missing, slow, fake_run("garbage")):
            sample = self.ledger.sample(run=run)
            self.assertIsNone(sample["gpu"])
            self.assertGreater(sample["ram_used_mb"], 0)

    def test_record_sample_writes_metrics(self):
        self.ledger.record(self.connection, self.ledger.sample(run=fake_run(SMI)))
        self.assertEqual(self.metrics.series(self.connection, "gpu.vram_used_mb")[0]["value"], 1008.0)
        self.assertEqual(len(self.metrics.series(self.connection, "cpu.percent")), 1)
        self.ledger.record(self.connection, self.ledger.sample(run=fake_run("")))
        self.assertEqual(len(self.metrics.series(self.connection, "gpu.vram_used_mb")), 1)
        self.assertEqual(len(self.metrics.series(self.connection, "cpu.percent")), 2)

    def test_budget_fits_the_card(self):
        self.assertLessEqual(sum(self.ledger.BUDGET["vram_mb"].values()), 12282)
        self.assertEqual(self.ledger.BUDGET["cpu_percent_avg"], 5.0)

    def test_ledger_endpoint(self):
        body = support.client().get("/ledger", headers=support.HEADERS).json()
        self.assertIn("cpu_percent", body["sample"])
        self.assertEqual(body["budget"], self.ledger.BUDGET)


if __name__ == "__main__":
    unittest.main()
