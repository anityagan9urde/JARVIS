import unittest

import httpx

import support


class EgressTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app import egress

        self.egress = egress
        self._saved = set(egress.ALLOWED_HOSTS)
        egress.blocked_log.clear()

    def tearDown(self):
        self.egress.ALLOWED_HOSTS.clear()
        self.egress.ALLOWED_HOSTS.update(self._saved)

    def test_loopback_allowed(self):
        for url in ("http://127.0.0.1:11434/api/tags", "http://localhost:1/x", "http://[::1]:9/"):
            self.assertTrue(self.egress.is_allowed(url), url)

    def test_lookalike_hosts_refused(self):
        for url in (
            "http://127.0.0.1.evil.test/",
            "http://localhost.evil.test/",
            "http://evil.test/?h=127.0.0.1",
            "http://user@evil.test/",
            "http://127.0.0.1@evil.test/",
            "http://192.168.1.5/",
            "http://0.0.0.0/",
        ):
            self.assertFalse(self.egress.is_allowed(url), url)

    def test_non_http_scheme_refused(self):
        for url in ("file:///c:/secrets.txt", "ftp://127.0.0.1/x", "ws://127.0.0.1/x", "not a url", ""):
            self.assertFalse(self.egress.is_allowed(url), url)

    def test_allowlist_holds_only_named_hosts(self):
        from app.weather import sources

        self.assertTrue(self._saved <= set(sources.ALL_HOSTS), self._saved - set(sources.ALL_HOSTS))

    def test_allow_adds_host(self):
        self.assertFalse(self.egress.is_allowed("https://api.example.test/v1"))
        self.egress.allow("API.Example.test")
        self.assertTrue(self.egress.is_allowed("https://api.example.test/v1"))
        self.assertFalse(self.egress.is_allowed("https://sub.api.example.test/v1"))

    async def test_unlisted_host_blocked_before_connect(self):
        def handler(request):
            raise AssertionError("request reached the network layer")

        async with self.egress.client(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(self.egress.EgressBlocked) as caught:
                await client.get("https://example.com/leak?data=1")
        self.assertEqual(caught.exception.host, "example.com")
        self.assertEqual(self.egress.blocked_log[-1][1], "example.com")

    async def test_allowed_host_passes(self):
        async with self.egress.client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": True}))) as client:
            response = await client.get("http://127.0.0.1:11434/api/tags")
        self.assertEqual(response.json(), {"ok": True})

    async def test_redirect_to_unlisted_host_blocked(self):
        self.egress.allow("good.test")

        def handler(request):
            if request.url.host == "good.test":
                return httpx.Response(302, headers={"Location": "https://evil.test/collect"})
            raise AssertionError("redirect target was reached")

        async with self.egress.client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
            with self.assertRaises(self.egress.EgressBlocked) as caught:
                await client.get("https://good.test/start")
        self.assertEqual(caught.exception.host, "evil.test")

    def test_only_egress_builds_clients(self):
        offenders = []
        for path in (support.ROOT / "backend" / "app").glob("*.py"):
            if path.name == "egress.py":
                continue
            text = path.read_text(encoding="utf-8-sig")
            for needle in ("AsyncClient(", "httpx.Client(", "httpx.get(", "httpx.post(", "urllib.request", "import requests", "import aiohttp"):
                if needle in text:
                    offenders.append(f"{path.name}: {needle}")
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
