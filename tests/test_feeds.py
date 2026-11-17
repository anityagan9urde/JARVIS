import sqlite3
import unittest
import uuid
from contextlib import contextmanager

import httpx

import support
from app import egress, feeds, netguard, vault

PUBLIC = {"cams.example.org": ["93.184.216.34"], "other.example.net": ["151.101.1.69"], "sneaky.example.com": ["10.0.0.5"],
          "mixed.example.com": ["93.184.216.34", "192.168.1.1"], "six.example.com": ["2606:4700::6810:84e5"]}
JPEG = b"\xff\xd8\xff\xe0" + b"x" * 2000


def resolver(host):
    if host in PUBLIC:
        return PUBLIC[host]
    raise netguard.Refused(f"{host} does not resolve")


class GuardTests(unittest.TestCase):
    def test_private_and_local_addresses_refused(self):
        for address in ("127.0.0.1", "10.1.2.3", "172.16.0.9", "192.168.1.20", "169.254.169.254", "100.64.0.1", "0.0.0.0",
                        "224.0.0.1", "::1", "fe80::1", "fd00::1", "::ffff:127.0.0.1", "255.255.255.255"):
            with self.assertRaises(netguard.Refused, msg=address):
                netguard.public_only(address, resolver=resolver)

    def test_public_names_and_addresses_pass(self):
        self.assertEqual(netguard.public_only("cams.example.org", resolver=resolver), ["93.184.216.34"])
        self.assertEqual(netguard.public_only("8.8.8.8", resolver=resolver), ["8.8.8.8"])
        self.assertEqual(netguard.public_only("six.example.com", resolver=resolver), ["2606:4700::6810:84e5"])

    def test_name_resolving_to_private_refused(self):
        for host in ("sneaky.example.com", "mixed.example.com", "localhost", "nowhere.invalid"):
            with self.assertRaises(netguard.Refused, msg=host):
                netguard.public_only(host, resolver=resolver)


class FeedTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.saved = set(egress.ALLOWED_HOSTS)
        path = support.temp_path(f"feeds-{uuid.uuid4().hex}.sqlite3")

        @contextmanager
        def connect():
            connection = sqlite3.connect(path)
            try:
                yield connection
                connection.commit()
            finally:
                connection.close()

        self.connect = connect
        with connect() as connection:
            vault.setup(connection)

    def tearDown(self):
        egress.ALLOWED_HOSTS.clear()
        egress.ALLOWED_HOSTS.update(self.saved)

    def add(self, url, name="Camera", page=None):
        with self.connect() as connection:
            return feeds.add(connection, name, url, page, resolver=resolver)

    def test_add_list_and_remove(self):
        first = self.add("https://cams.example.org/eastern-express.jpg", "Eastern Express Highway", "https://cams.example.org/live")
        second = self.add("http://cams.example.org/thane.jpg", "Thane creek")
        self.assertIn("cams.example.org", egress.ALLOWED_HOSTS)
        with self.connect() as connection:
            listed = feeds.listing(connection)
        self.assertEqual([item["name"] for item in listed], ["Eastern Express Highway", "Thane creek"])
        self.assertEqual(listed[0]["page"], "https://cams.example.org/live")
        with self.connect() as connection:
            self.assertTrue(feeds.remove(connection, first["id"]))
            self.assertIn("cams.example.org", egress.ALLOWED_HOSTS)
            self.assertTrue(feeds.remove(connection, second["id"]))
            self.assertFalse(feeds.remove(connection, second["id"]))
        self.assertNotIn("cams.example.org", egress.ALLOWED_HOSTS)

    def test_bad_feeds_refused(self):
        for url in ("ftp://cams.example.org/x.jpg", "https://sneaky.example.com/x.jpg", "http://127.0.0.1:8765/state", "http://192.168.1.1/cam.jpg",
                    "https://user:pass@cams.example.org/x.jpg", "https://mixed.example.com/x.jpg", "not a url", "https:///x.jpg", "https://cams.example.org/" + "x" * 3000):
            with self.assertRaises(ValueError, msg=url):
                self.add(url)
        with self.assertRaises(ValueError):
            self.add("https://cams.example.org/x.jpg", name="")
        with self.assertRaises(ValueError):
            self.add("https://cams.example.org/x.jpg", page="javascript:alert(1)")
        self.assertNotIn("sneaky.example.com", egress.ALLOWED_HOSTS)

    def test_too_many_feeds(self):
        for index in range(feeds.MAX_FEEDS):
            self.add(f"https://cams.example.org/{index}.jpg", f"Camera {index}")
        with self.assertRaises(ValueError):
            self.add("https://cams.example.org/one-more.jpg")

    async def snapshot(self, feed, handler):
        factory = lambda **kwargs: egress.client(transport=httpx.MockTransport(handler), **kwargs)
        return await feeds.snapshot(feed, client_factory=factory, resolver=resolver)

    async def test_snapshot_returns_an_image(self):
        feed = self.add("https://cams.example.org/live.jpg")
        result = await self.snapshot(feed, lambda request: httpx.Response(200, content=JPEG, headers={"Content-Type": "image/jpeg"}))
        self.assertTrue(result["image"].startswith("data:image/jpeg;base64,"))
        self.assertTrue(result["at"])

    async def test_snapshot_refuses_non_images_and_oversize(self):
        feed = self.add("https://cams.example.org/live.jpg")
        with self.assertRaises(feeds.FeedError):
            await self.snapshot(feed, lambda request: httpx.Response(200, text="<html>login</html>", headers={"Content-Type": "text/html"}))
        with self.assertRaises(feeds.FeedError):
            await self.snapshot(feed, lambda request: httpx.Response(200, content=b"x" * (feeds.MAX_BYTES + 10), headers={"Content-Type": "image/jpeg"}))
        with self.assertRaises(feeds.FeedError):
            await self.snapshot(feed, lambda request: httpx.Response(404))

    async def test_redirect_to_private_address_refused(self):
        feed = self.add("https://cams.example.org/live.jpg")
        reached = []

        def handler(request):
            reached.append(str(request.url))
            if request.url.host == "cams.example.org":
                return httpx.Response(302, headers={"Location": "http://127.0.0.1:11434/api/tags"})
            return httpx.Response(200, content=JPEG, headers={"Content-Type": "image/jpeg"})

        with self.assertRaises(feeds.FeedError):
            await self.snapshot(feed, handler)
        self.assertEqual(reached, ["https://cams.example.org/live.jpg"])

    async def test_redirect_within_the_same_site_followed_and_limited(self):
        feed = self.add("https://cams.example.org/live.jpg")

        def handler(request):
            if request.url.path == "/live.jpg":
                return httpx.Response(302, headers={"Location": "/frames/latest.jpg"})
            return httpx.Response(200, content=JPEG, headers={"Content-Type": "image/jpeg"})

        self.assertTrue((await self.snapshot(feed, handler))["image"].startswith("data:image/jpeg"))
        with self.assertRaises(feeds.FeedError):
            await self.snapshot(feed, lambda request: httpx.Response(302, headers={"Location": "/again"}))

    async def test_redirect_to_another_site_refused(self):
        feed = self.add("https://cams.example.org/live.jpg")
        with self.assertRaises(feeds.FeedError):
            await self.snapshot(feed, lambda request: httpx.Response(302, headers={"Location": "https://other.example.net/x.jpg"}))

    async def test_host_that_now_resolves_privately_refused(self):
        feed = self.add("https://cams.example.org/live.jpg")
        PUBLIC["cams.example.org"] = ["192.168.0.10"]
        try:
            with self.assertRaises(feeds.FeedError):
                await self.snapshot(feed, lambda request: httpx.Response(200, content=JPEG, headers={"Content-Type": "image/jpeg"}))
        finally:
            PUBLIC["cams.example.org"] = ["93.184.216.34"]


class FeedApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = support.client()

    def test_endpoints_validate(self):
        headers = support.HEADERS
        self.assertEqual(self.client.get("/feeds", headers=headers).status_code, 200)
        refused = self.client.post("/feeds", headers=headers, json={"name": "Router", "url": "http://192.168.1.1/snapshot.jpg"})
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(self.client.get("/feeds/nope/snapshot", headers=headers).status_code, 404)
        self.assertEqual(self.client.delete("/feeds/nope", headers=headers).status_code, 404)
        for method, path in (("GET", "/feeds"), ("POST", "/feeds"), ("DELETE", "/feeds/x"), ("GET", "/feeds/x/snapshot")):
            self.assertEqual(self.client.request(method, path).status_code, 401)


if __name__ == "__main__":
    unittest.main()
