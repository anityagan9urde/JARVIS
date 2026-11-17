import hashlib
import shutil
import unittest

import httpx

import support  # noqa: F401

GOOD = b"model-bytes " * 1000
GOOD_SHA = hashlib.sha256(GOOD).hexdigest()


def entry(**overrides):
    item = {"path": "model.bin", "url": "https://models.test/repo/model.bin", "sha256": GOOD_SHA, "size": len(GOOD)}
    item.update(overrides)
    return {"demo": {"hosts": ["models.test"], "files": [item]}}


class ModelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app import egress, models

        self.models, self.egress = models, egress
        self.before = set(egress.ALLOWED_HOSTS)
        shutil.rmtree(models.directory("demo"), ignore_errors=True)
        self.requests = []

    def tearDown(self):
        self.egress.ALLOWED_HOSTS.clear()
        self.egress.ALLOWED_HOSTS.update(self.before)

    def client(self, handler=None):
        def serve(request):
            self.requests.append(str(request.url))
            return (handler or (lambda r: httpx.Response(200, content=GOOD)))(request)

        return lambda **kwargs: self.egress.client(transport=httpx.MockTransport(serve), **kwargs)

    async def test_download_verifies_checksum(self):
        folder = await self.models.ensure("demo", client=self.client(), manifest=entry())
        self.assertEqual((folder / "model.bin").read_bytes(), GOOD)
        self.assertEqual(folder, self.models.directory("demo"))
        self.assertTrue(self.models.present("demo", manifest=entry()))
        self.assertEqual(list(folder.glob("*.part")), [])

    async def test_mismatch_deletes_and_raises(self):
        with self.assertRaises(self.models.ModelError) as caught:
            await self.models.ensure("demo", client=self.client(lambda r: httpx.Response(200, content=b"tampered " * 1335)), manifest=entry(size=None))
        self.assertIn("checksum", str(caught.exception).lower())
        folder = self.models.directory("demo")
        self.assertEqual([item.name for item in folder.iterdir()], [])
        self.assertFalse(self.models.present("demo", manifest=entry()))

    async def test_wrong_size_raises(self):
        with self.assertRaises(self.models.ModelError):
            await self.models.ensure("demo", client=self.client(), manifest=entry(size=len(GOOD) + 1))
        self.assertEqual(list(self.models.directory("demo").iterdir()), [])

    async def test_http_error_raises(self):
        with self.assertRaises(self.models.ModelError):
            await self.models.ensure("demo", client=self.client(lambda r: httpx.Response(404)), manifest=entry())

    async def test_hosts_removed_after_download(self):
        await self.models.ensure("demo", client=self.client(), manifest=entry())
        self.assertNotIn("models.test", self.egress.ALLOWED_HOSTS)
        shutil.rmtree(self.models.directory("demo"))
        with self.assertRaises(self.models.ModelError):
            await self.models.ensure("demo", client=self.client(lambda r: httpx.Response(500)), manifest=entry())
        self.assertNotIn("models.test", self.egress.ALLOWED_HOSTS)
        self.egress.allow("models.test")
        shutil.rmtree(self.models.directory("demo"), ignore_errors=True)
        await self.models.ensure("demo", client=self.client(), manifest=entry())
        self.assertIn("models.test", self.egress.ALLOWED_HOSTS)

    async def test_existing_verified_file_not_downloaded_again(self):
        await self.models.ensure("demo", client=self.client(), manifest=entry())
        await self.models.ensure("demo", client=self.client(), manifest=entry())
        self.assertEqual(len(self.requests), 1)

    async def test_changed_file_is_downloaded_again(self):
        folder = await self.models.ensure("demo", client=self.client(), manifest=entry())
        (folder / "model.bin").write_bytes(b"corrupted")
        await self.models.ensure("demo", client=self.client(), manifest=entry())
        self.assertEqual((folder / "model.bin").read_bytes(), GOOD)
        self.assertEqual(len(self.requests), 2)

    async def test_redirect_only_to_listed_hosts(self):
        def redirecting(target):
            def handler(request):
                if request.url.host == "models.test":
                    return httpx.Response(302, headers={"Location": target})
                return httpx.Response(200, content=GOOD)
            return handler

        manifest = entry()
        manifest["demo"]["hosts"].append("cdn.models.test")
        folder = await self.models.ensure("demo", client=self.client(redirecting("https://cdn.models.test/blob")), manifest=manifest)
        self.assertEqual((folder / "model.bin").read_bytes(), GOOD)
        shutil.rmtree(folder)
        with self.assertRaises(self.models.ModelError):
            await self.models.ensure("demo", client=self.client(redirecting("https://evil.test/blob")), manifest=manifest)
        self.assertFalse(any("evil.test" in url for url in self.requests))

    async def test_unknown_model_raises(self):
        with self.assertRaises(self.models.ModelError):
            await self.models.ensure("nope", client=self.client(), manifest=entry())
        with self.assertRaises(self.models.ModelError):
            self.models.directory("../outside")

    async def test_manifest_path_traversal_refused(self):
        for bad in ("../escape.bin", "sub/../../escape.bin", "/abs.bin", "C:\\abs.bin", ""):
            with self.assertRaises(self.models.ModelError, msg=bad):
                await self.models.ensure("demo", client=self.client(), manifest=entry(path=bad))
        self.assertEqual(self.requests, [])

    async def test_missing_checksum_refused(self):
        for bad in (None, "", "abc"):
            with self.assertRaises(self.models.ModelError):
                await self.models.ensure("demo", client=self.client(), manifest=entry(sha256=bad))
        self.assertEqual(self.requests, [])

    def test_shipped_manifest_is_complete(self):
        manifest = self.models.manifest()
        self.assertIn("whisper-small-en", manifest)
        self.assertIn("kokoro-v1", manifest)
        for name in ("face-landmarker", "emotion-enet-b0", "face-identity", "pose-landmarker"):
            self.assertIn(name, manifest)
        for name, model in manifest.items():
            self.assertTrue(model["hosts"], name)
            for item in model["files"]:
                self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$", f"{name}/{item['path']}")
                self.assertGreater(item["size"], 0)
                self.assertTrue(item["url"].startswith("https://"))
                self.assertIn(httpx.URL(item["url"]).host, model["hosts"])


if __name__ == "__main__":
    unittest.main()
