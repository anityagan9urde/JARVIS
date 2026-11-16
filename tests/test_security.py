import asyncio
import os
import re
import socket
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

import support


class SecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        cls.client = support.client()
        from app import security

        cls.security = security

    def test_require_token_rejects_missing_and_empty(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JARVIS_AUTH_TOKEN", None)
            with self.assertRaises(RuntimeError):
                self.security.require_token()
            os.environ["JARVIS_AUTH_TOKEN"] = ""
            with self.assertRaises(RuntimeError):
                self.security.require_token()
        self.assertEqual(self.security.require_token(), support.TOKEN)

    def test_token_ok_matches_only_exact(self):
        self.assertTrue(self.security.token_ok(support.TOKEN))
        for wrong in (None, "", "test-toke", "test-token ", "TEST-TOKEN"):
            self.assertFalse(self.security.token_ok(wrong), wrong)
        with patch.dict(os.environ, {"JARVIS_AUTH_TOKEN": ""}):
            self.assertFalse(self.security.token_ok(""))
            self.assertFalse(self.security.token_ok(None))

    def test_every_route_requires_token(self):
        checked = 0
        for route in self.worker.app.routes:
            path = re.sub(r"\{[^}]+\}", "x", route.path)
            for method in getattr(route, "methods", None) or ():
                if method in ("HEAD", "OPTIONS"):
                    continue
                response = self.client.request(method, path)
                self.assertEqual(response.status_code, 401, f"{method} {route.path}")
                wrong = self.client.request(method, path, headers={"X-Jarvis-Token": "nope"})
                self.assertEqual(wrong.status_code, 401, f"{method} {route.path}")
                checked += 1
        self.assertGreater(checked, 10)

    def test_no_unauthenticated_docs(self):
        for path in ("/docs", "/redoc", "/openapi.json"):
            self.assertIn(self.client.get(path).status_code, (401, 404), path)

    def test_lifespan_refuses_without_token(self):
        async def start():
            async with self.worker.lifespan(self.worker.app):
                pass

        with patch.dict(os.environ, {"JARVIS_AUTH_TOKEN": ""}):
            with self.assertRaises(RuntimeError):
                asyncio.run(start())

    def test_status_flags_remote_ollama(self):
        self.assertTrue(self.security.status()["token_required"])
        self.assertTrue(self.security.status()["ollama_loopback"])
        with patch.dict(os.environ, {"OLLAMA_HOST": "0.0.0.0:11434"}):
            self.assertFalse(self.security.status()["ollama_loopback"])
        with patch.dict(os.environ, {"JARVIS_OLLAMA_URL": "http://192.168.1.20:11434"}):
            self.assertFalse(self.security.status()["ollama_loopback"])
        with patch.dict(os.environ, {"OLLAMA_HOST": "127.0.0.1:11434"}):
            self.assertTrue(self.security.status()["ollama_loopback"])

    def test_security_endpoint(self):
        body = self.client.get("/security", headers=support.HEADERS).json()
        self.assertTrue(body["token_required"])
        self.assertIn("ollama_loopback", body)
        self.assertIn("egress_allowed_hosts", body)


def lan_address():
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))
        address = probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()
    return None if address.startswith("127.") else address


class LoopbackOnlyTests(unittest.TestCase):
    def test_worker_not_reachable_off_loopback(self):
        address = lan_address()
        if address is None:
            self.skipTest("This machine has no LAN address")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
            cwd=support.ROOT / "backend", env=dict(os.environ), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 30
            ready = False
            while time.monotonic() < deadline and not ready:
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                        ready = True
                except OSError:
                    time.sleep(0.2)
            self.assertTrue(ready, "worker did not start on loopback")
            with self.assertRaises(OSError):
                socket.create_connection((address, port), timeout=2).close()
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()
