import unittest
from unittest.mock import patch

import requests

import support  # noqa: F401
from app import egress


class RequestsGuardTests(unittest.TestCase):
    def setUp(self):
        self.saved = set(egress.ALLOWED_HOSTS)
        egress.guard_requests()

    def tearDown(self):
        egress.ALLOWED_HOSTS.clear()
        egress.ALLOWED_HOSTS.update(self.saved)

    def test_unlisted_host_blocked_before_connecting(self):
        with patch("urllib3.connectionpool.HTTPConnectionPool.urlopen", side_effect=AssertionError("reached the network")):
            with self.assertRaises(requests.exceptions.ConnectionError) as caught:
                requests.get("https://api.spotify.com/v1/me/player", timeout=2)
        self.assertIsInstance(caught.exception, egress.EgressBlocked)
        self.assertEqual(egress.blocked_log[-1][1], "api.spotify.com")

    def test_allowed_host_passes_to_the_network_layer(self):
        egress.allow("api.spotify.com")
        with patch("urllib3.connectionpool.HTTPConnectionPool.urlopen", side_effect=RuntimeError("network layer reached")):
            with self.assertRaises(RuntimeError):
                requests.get("https://api.spotify.com/v1/me/player", timeout=2)

    def test_guard_installs_once(self):
        egress.guard_requests()
        egress.guard_requests()
        import requests.adapters

        self.assertTrue(getattr(requests.adapters.HTTPAdapter.send, "_jarvis_guard", False))
        self.assertFalse(getattr(requests.adapters.HTTPAdapter.send.__wrapped__, "_jarvis_guard", False))


if __name__ == "__main__":
    unittest.main()
