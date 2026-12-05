import unittest
from unittest.mock import patch

import support
from agent_support import Script, reply


def body(**values):
    base = {"kind": "body", "face": True, "eyes_closed_s": 0.0, "still_s": 0.0, "perclos": 0.0, "yawns": 0, "long_closures": 0,
            "blink_rate": 15.0, "gaze_on": 0.0, "away_hold_s": 0.0, "brow": 0.0, "press": 0.0, "pitch": 0.0}
    base.update(values)
    return base


class HealthApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        cls.client = support.client()

    def setUp(self):
        self.health = self.worker.health
        self.health.wipe()
        self.health.stop_alarm()
        with self.worker.db_session() as connection:
            self.health.save_settings(connection, {"keep_awake": False, "schedule": None, "checks": {"vitals": False, "sitting": True}})

    def get(self, path):
        return self.client.get(path, headers=support.HEADERS)

    def post(self, path, body=None):
        return self.client.post(path, headers=support.HEADERS, json=body or {})

    def test_overview_lists_every_check_and_the_trend(self):
        view = self.get("/wellbeing").json()
        names = [check["name"] for check in view["checks"]]
        for name in ("asleep", "fall", "sitting", "posture", "eyestrain", "drowsy", "stress", "air", "rhythm", "vitals"):
            self.assertIn(name, names)
        vitals = next(check for check in view["checks"] if check["name"] == "vitals")
        self.assertFalse(vitals["on"])
        self.assertTrue(vitals["experimental"])
        self.assertEqual(len(view["trends"]), 14)
        self.assertIn("watching", view)

    def test_settings_switches_and_schedule(self):
        saved = self.post("/wellbeing/settings", {"checks": {"posture": False}, "keep_awake": True})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertTrue(saved.json()["keep_awake"])
        self.assertFalse(next(c for c in saved.json()["checks"] if c["name"] == "posture")["on"])
        self.assertEqual(self.post("/wellbeing/settings", {"schedule": {"start": "25:00", "end": "07:00"}}).status_code, 422)
        self.assertEqual(self.post("/wellbeing/settings", {"schedule": {"start": "23:30", "end": "07:00"}}).status_code, 200)
        self.assertEqual(self.post("/wellbeing/settings", {"checks": {"nonsense": True}}).status_code, 422)

    def test_alarm_shows_and_stops(self):
        self.post("/wellbeing/settings", {"keep_awake": True})
        self.health.on_perception("body", body(eyes_closed_s=40, still_s=20))
        self.assertEqual(self.get("/wellbeing").json()["alarm"]["reason"], "asleep")
        self.assertEqual(self.post("/wellbeing/alarm/stop").status_code, 200)
        self.assertIsNone(self.get("/wellbeing").json()["alarm"])

    def test_fall_question_answered_by_text(self):
        from app.health.base import Signal

        with patch.object(self.health, "confirm_fall", lambda source="desk": True), patch.object(self.health, "run", lambda work: work()):
            self.health._signal("fall", Signal("fall", "test"), self.health.clock())
        self.assertEqual(self.get("/wellbeing").json()["fall"]["stage"], "asking")
        self.assertFalse(self.post("/wellbeing/reply", {"text": "set a timer"}).json()["answered"])
        self.assertTrue(self.post("/wellbeing/reply", {"text": "yes I'm fine"}).json()["answered"])
        self.assertIsNone(self.get("/wellbeing").json()["fall"])

    def test_rehearsal_investigates_without_alerting(self):
        from app.health import investigate

        worker = support.worker()
        seen = []

        def fake(source="desk", rehearse=False):
            seen.append((source, rehearse))
            return investigate.Finding(False, ["The room camera turned to the desk and saw you sitting or standing normally."])

        with patch.object(worker, "confirm_fall", fake):
            reply = self.post("/wellbeing/fall/rehearse").json()
        self.assertEqual(seen, [("desk", True)])
        self.assertEqual(reply["verdict"], "fine")
        self.assertIn("you just clicked", reply["trail"][0])
        self.assertIsNone(self.get("/wellbeing").json()["fall"])

    def test_nudge_ack(self):
        self.health.on_perception("body", body())
        from app.health.base import Signal

        self.health._last_nudge = 0
        self.health._signal("sitting", Signal("nudge", "Stand up."), self.health.clock())
        nudge = self.get("/wellbeing").json()["nudges"][0]
        self.assertEqual(self.post(f"/wellbeing/nudges/{nudge['id']}/ack").status_code, 200)
        self.assertEqual(self.get("/wellbeing").json()["nudges"], [])

    def test_camera_actions_explain_when_watching_is_off(self):
        answer = self.post("/wellbeing/posture/learn")
        self.assertEqual(answer.status_code, 409)
        self.assertIn("off", answer.json()["detail"].lower())
        self.assertEqual(self.post("/wellbeing/pulse").status_code, 409)

    def test_export_and_wipe(self):
        self.health.on_perception("body", body())
        from app.health.base import Signal

        self.health._last_nudge = 0
        self.health._signal("sitting", Signal("nudge", "Stand up."), self.health.clock())
        exported = self.get("/wellbeing/export")
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(len(exported.json()["events"]), 1)
        self.assertEqual(self.client.delete("/wellbeing/data", headers=support.HEADERS).status_code, 200)
        self.assertEqual(self.get("/wellbeing/export").json()["events"], [])

    def test_live_view_keeps_the_heart_rate_running(self):
        calls = []
        with patch.object(self.health, "live_pulse", calls.append):
            self.health._live_on = False
            answer = self.post("/wellbeing/live")
        self.assertEqual(answer.status_code, 200, answer.text)
        body = answer.json()
        for key in ("live", "averages", "watching"):
            self.assertIn(key, body)
        for key in ("heart", "mood", "body", "posture", "eyes", "attention", "tension"):
            self.assertIn(key, body["live"])
        self.assertEqual(calls, [True])
        self.assertIn("live", self.get("/wellbeing").json())

    def test_routes_require_the_token(self):
        for method, path in (("POST", "/wellbeing/live"), ("GET", "/wellbeing"), ("POST", "/wellbeing/settings"), ("POST", "/wellbeing/alarm/stop"),
                             ("GET", "/wellbeing/export"), ("DELETE", "/wellbeing/data"), ("POST", "/wellbeing/pulse")):
            self.assertEqual(self.client.request(method, path).status_code, 401, path)


class HealthToolTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        support.client()

    def setUp(self):
        from app.agent import builtin, loop

        self.registry = builtin.registry(self.worker)
        self.loop = loop

    async def run_tool(self, name, arguments, answer="ok"):
        model = Script(reply("", (name, arguments)), reply(answer))
        agent = self.loop.Agent(self.registry, self.worker.db_session, ask=model)
        await agent.turn(None, "go")
        return model.tool_results()[0]

    async def test_health_status_mentions_watching(self):
        result = await self.run_tool("health_status", {})
        self.assertIn("watching", result.lower())

    async def test_health_status_gives_the_latest_and_the_averages(self):
        health = self.worker.health
        now = health.clock()
        for offset in range(0, 20, 2):
            health.heart.add(now - 20 + offset, 74.0, 0.8)
            health.recent.add("heart", now - 20 + offset, 74.0)
        health.recent.add("blink", now - 5, 11.0)
        health.recent.add("mood", now - 5, "Focused")
        result = await self.run_tool("health_status", {})
        self.assertIn("74", result)
        self.assertIn("last 10 minutes", result.lower())
        self.assertIn("focused", result.lower())
        self.assertIn("rough", result.lower())

    async def test_keep_me_awake_switches(self):
        self.assertIn("on", (await self.run_tool("keep_me_awake", {"on": True})).lower())
        self.assertTrue(self.worker.health.snapshot()["keep_awake"])
        await self.run_tool("keep_me_awake", {"on": False})
        self.assertFalse(self.worker.health.snapshot()["keep_awake"])

    def test_tools_and_view(self):
        self.assertEqual(self.registry.get("health_status").tier, "read")
        self.assertEqual(self.registry.get("keep_me_awake").tier, "act")
        self.assertIn("health", self.registry.get("show").parameters["properties"]["view"]["enum"])


if __name__ == "__main__":
    unittest.main()
