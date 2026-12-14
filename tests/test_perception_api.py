import unittest
from unittest.mock import patch

import support
from agent_support import Script, reply


class PerceptionApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        cls.client = support.client()

    def get(self, path):
        return self.client.get(path, headers=support.HEADERS)

    def post(self, path, body=None):
        return self.client.post(path, headers=support.HEADERS, json=body or {})

    def test_watching_is_off_by_default(self):
        body = self.get("/perception").json()
        self.assertFalse(body["settings"]["enabled"])
        self.assertFalse(body["running"])
        self.assertEqual(body["camera"], "off")

    def test_requests_that_need_the_camera_explain_when_it_is_off(self):
        self.assertEqual(self.get("/perception/frame").status_code, 409)
        answer = self.post("/perception/enroll", {"seconds": 1})
        self.assertEqual(answer.status_code, 409)
        self.assertIn("off", answer.json()["detail"].lower())
        self.assertEqual(self.post("/perception/calibrate").status_code, 409)

    def test_settings_start_and_stop(self):
        calls = []
        with patch.object(self.worker.perception, "start", lambda: calls.append("start")), patch.object(self.worker.perception, "stop", lambda: calls.append("stop")):
            on = self.post("/perception/settings", {"enabled": True, "camera_index": 0})
            self.assertEqual(on.status_code, 200, on.text)
            self.assertTrue(on.json()["settings"]["enabled"])
            self.assertEqual(on.json()["settings"]["camera_index"], 0)
            self.post("/perception/settings", {"enabled": False})
        self.assertIn("start", calls)
        self.assertEqual(calls[-1], "stop")
        self.assertEqual(self.post("/perception/settings", {"camera_index": 9}).status_code, 422)

    def test_gestures_setting_is_off_by_default_remembered_and_needs_no_restart(self):
        self.assertFalse(self.get("/perception").json()["settings"]["gestures"])
        calls = []
        with patch.object(self.worker.perception, "start", lambda: calls.append("start")), \
                patch.object(self.worker.perception, "stop", lambda: calls.append("stop")), \
                patch.object(self.worker.perception, "_send", lambda *command: calls.append(command) or True):
            on = self.post("/perception/settings", {"gestures": True})
            self.assertEqual(on.status_code, 200, on.text)
            self.assertTrue(on.json()["settings"]["gestures"])
            self.assertTrue(self.get("/perception").json()["settings"]["gestures"])
            self.post("/perception/settings", {"gestures": False})
        self.assertNotIn("stop", calls)
        self.assertIn(("gestures", True), calls)
        self.assertIn(("gestures", False), calls)
        self.assertFalse(self.get("/perception").json()["settings"]["gestures"])

    def test_the_gesture_gate_does_not_read_the_vault(self):         # review finding 7
        def no_database():
            raise AssertionError("the gesture gate opened the database")
        perception = self.worker.perception
        with patch.object(perception, "snapshot", lambda: {"running": True, "paused": False}), \
                patch.object(self.worker, "db_session", no_database), patch.object(perception, "gestures_on", True):
            self.assertTrue(self.worker._gestures_wanted())

    def test_greeting_ack_and_toggle(self):
        self.assertEqual(self.post("/perception/greeting/nope/ack").status_code, 200)
        self.assertEqual(self.post("/perception/toggle").status_code, 200)

    def test_music_endpoints_when_off(self):
        body = self.get("/music").json()
        self.assertFalse(body["enabled"])
        self.assertEqual(self.post("/music/control", {"action": "skip"}).status_code, 409)
        self.assertEqual(self.post("/music/control", {"action": "explode"}).status_code, 422)
        self.assertEqual(self.post("/music/settings", {"mode": "sideways"}).status_code, 422)

    def test_shutdown_stops_the_camera_and_music_cleanly(self):
        calls = []
        with patch.object(self.worker, "stop_senses", lambda: calls.append("stopped")):
            answer = self.post("/system/shutdown")
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertEqual(calls, ["stopped"])

    def test_routes_require_the_token(self):
        self.assertEqual(self.client.post("/system/shutdown").status_code, 401)
        for method, path in (("GET", "/perception"), ("POST", "/perception/settings"), ("GET", "/perception/frame"), ("POST", "/perception/enroll"),
                             ("GET", "/music"), ("POST", "/music/control"), ("POST", "/music/login")):
            self.assertEqual(self.client.request(method, path).status_code, 401, path)


class PerceptionToolTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        support.client()

    def setUp(self):
        from app.agent import builtin, loop

        self.registry = builtin.registry(self.worker)
        self.loop = loop
        from app import egress

        hosts = set(egress.ALLOWED_HOSTS)
        self.addCleanup(lambda: (egress.ALLOWED_HOSTS.clear(), egress.ALLOWED_HOSTS.update(hosts)))
        self.worker.music.player.reset()

    async def run_tool(self, name, arguments, answer="ok"):
        model = Script(reply("", (name, arguments)), reply(answer))
        agent = self.loop.Agent(self.registry, self.worker.db_session, ask=model)
        await agent.turn(None, "go")
        return model.tool_results()[0]

    async def test_look_when_watching_is_off(self):
        self.assertIn("off", (await self.run_tool("look", {})).lower())

    async def test_look_describes_the_frame(self):
        seen = {}

        async def describe(messages, **kwargs):
            from app import llm

            seen["images"] = kwargs.get("images")
            return llm.ChatResult(text="A person at a desk with a lamp on the left.")

        with patch.object(self.worker.perception, "frame", lambda timeout=3.0: b"\xff\xd8jpeg"), patch("app.llm.chat", describe):
            result = await self.run_tool("look", {"question": "What is on the desk?"})
        self.assertIn("lamp", result)
        self.assertEqual(len(seen["images"]), 1)

    async def test_music_tools_when_off(self):
        self.assertIn("off", (await self.run_tool("music_status", {})).lower())
        # With no Spotify app set up, the player says so plainly instead of pretending it worked.
        self.assertIn("spotify app", (await self.run_tool("control_music", {"action": "pause"})).lower())

    def test_new_views_and_tools(self):
        views = self.registry.get("show").parameters["properties"]["view"]["enum"]
        self.assertIn("watching", views)
        self.assertIn("music", views)
        self.assertEqual(self.registry.get("look").tier, "read")
        self.assertEqual(self.registry.get("music_status").tier, "read")
        self.assertEqual(self.registry.get("control_music").tier, "act")
        self.assertEqual(self.registry.get("play_music").tier, "act")
        self.assertEqual(self.registry.get("mood_music").tier, "act")


if __name__ == "__main__":
    unittest.main()
