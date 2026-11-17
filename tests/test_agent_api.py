import unittest

import support
from agent_support import Script, reply


class AgentApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        cls.client = support.client()

    def setUp(self):
        from app.agent import hooks

        if hooks.path().exists():
            hooks.path().unlink()
        self.agent = self.worker.agent()
        self._real = self.agent.ask

    def tearDown(self):
        self.agent.ask = self._real

    def script(self, *replies):
        self.model = Script(*replies)
        self.agent.ask = self.model

    def post(self, path, body):
        return self.client.post(path, headers=support.HEADERS, json=body)

    def get(self, path):
        return self.client.get(path, headers=support.HEADERS)

    def test_turn_endpoint_with_fake_model(self):
        self.script(reply("", ("create_task", {"title": "API test: book flights"})), reply("Added it."))
        response = self.post("/agent/turn", {"text": "add a task to book flights"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual((body["status"], body["reply"], body["changed"]), ("done", "Added it.", True))
        self.assertEqual(body["steps"][0]["tool"], "create_task")
        self.assertTrue(any(task["title"] == "API test: book flights" for task in self.get("/state").json()["tasks"]))
        self.script(reply("You asked me to book flights."))
        again = self.post("/agent/turn", {"text": "what did I ask?", "session_id": body["session_id"]}).json()
        self.assertEqual(again["session_id"], body["session_id"])
        self.assertIn("add a task to book flights", [m["content"] for m in self.model.last_messages()])

    def test_turn_validation(self):
        self.assertEqual(self.post("/agent/turn", {"text": ""}).status_code, 422)
        self.assertEqual(self.post("/agent/turn", {"text": "x", "mode": "yolo"}).status_code, 422)
        self.assertEqual(self.post("/agent/turn", {"text": "x", "session_id": "nope"}).status_code, 404)

    def test_plan_mode_through_endpoint(self):
        self.script(reply("1. Look. 2. Decide."))
        body = self.post("/agent/turn", {"text": "plan my week", "mode": "plan"}).json()
        self.assertEqual(body["reply"], "1. Look. 2. Decide.")
        self.assertNotIn("create_task", self.model.calls[0]["tools"])
        self.assertIn("list_tasks", self.model.calls[0]["tools"])

    def test_high_effort_drafts_and_judges(self):
        self.script(reply("Draft one"), reply("Draft two"), reply("Draft three"), reply("2"))
        body = self.post("/agent/turn", {"text": "a hard question", "effort": "high"}).json()
        self.assertEqual(body["reply"], "Draft two")
        self.assertEqual(len(self.model.calls), 4)
        events = self.get(f"/agent/sessions/{body['session_id']}/events").json()
        final = [event for event in events if event["kind"] == "msg"][-1]
        self.assertEqual(final["payload"]["content"], "Draft two")

    def test_approval_endpoint_flow(self):
        self.worker.create_task(self.worker.TaskCreate(title="API test: delete me"))
        self.script(reply("", ("delete_task", {"title": "API test: delete me"})), reply("Deleted."))
        paused = self.post("/agent/turn", {"text": "delete that task"}).json()
        self.assertEqual(paused["status"], "needs_approval")
        approval_id = paused["approval"]["id"]
        self.assertIn(approval_id, [item["id"] for item in self.get("/agent/approvals").json()])
        done = self.post(f"/agent/approvals/{approval_id}", {"approve": True})
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(done.json()["reply"], "Deleted.")
        self.assertFalse(any(task["title"] == "API test: delete me" for task in self.get("/state").json()["tasks"]))
        self.assertEqual(self.post(f"/agent/approvals/{approval_id}", {"approve": True}).status_code, 404)
        self.assertEqual(self.post("/agent/approvals/not-an-id", {"approve": True}).status_code, 404)

    def test_events_endpoint(self):
        self.script(reply("", ("list_tasks", {})), reply("Here they are."))
        body = self.post("/agent/turn", {"text": "list tasks"}).json()
        events = self.get(f"/agent/sessions/{body['session_id']}/events").json()
        kinds = [event["kind"] for event in events]
        self.assertEqual(kinds.count("tool"), 1)
        self.assertIn("turn", kinds)
        later = self.get(f"/agent/sessions/{body['session_id']}/events?after={events[1]['id']}").json()
        self.assertEqual(len(later), len(events) - 2)
        self.assertEqual(self.get("/agent/sessions/nope/events").json(), [])
        self.assertIn(body["session_id"], [item["id"] for item in self.get("/agent/sessions").json()])

    def test_command_fast_path_still_instant(self):
        self.script()  # any model call would fail the test
        body = self.post("/command", {"text": "Add task API test: fast path"}).json()
        self.assertTrue(body["changed"])
        self.assertEqual(self.model.calls, [])

    def test_command_uses_the_agent(self):
        self.script(reply("", ("create_goal", {"title": "API test: learn Japanese"})), reply("Goal created."))
        body = self.post("/command", {"text": "I want a long-term goal to learn Japanese"}).json()
        self.assertEqual((body["reply"], body["changed"]), ("Goal created.", True))
        self.assertTrue(body["session_id"])
        self.assertEqual(body["steps"][0]["tool"], "create_goal")

    def test_command_reports_unavailable_model(self):
        from app import llm

        self.script(llm.ModelUnavailable("down"))
        body = self.post("/command", {"text": "tell me something"}).json()
        self.assertIn("unavailable", body["reply"].lower())

    def test_command_with_a_stale_session_starts_a_new_one(self):
        self.script(reply("Fresh start."))
        body = self.post("/command", {"text": "hello again", "session_id": "0" * 32}).json()
        self.assertEqual(body["reply"], "Fresh start.")
        self.assertNotEqual(body["session_id"], "0" * 32)

    def test_security_reports_broken_hooks(self):
        from app.agent import hooks

        self.assertIsNone(self.get("/security").json()["hooks_error"])
        hooks.path().write_text("{broken", encoding="utf-8")
        try:
            self.assertTrue(self.get("/security").json()["hooks_error"])
        finally:
            hooks.path().unlink()

    def test_voice_prepare_starts_missing_downloads(self):
        import asyncio
        from unittest.mock import patch

        from app import models

        started = []

        async def fake_ensure(name, **kwargs):
            started.append(name)
            await asyncio.sleep(0)
            return models.directory(name)

        with patch.object(models, "present", lambda name, manifest=None: name == "kokoro-v1"), patch.object(models, "ensure", fake_ensure):
            body = self.post("/voice/prepare", {}).json()
            self.assertEqual(body["models"], {"whisper-small-en": "downloading", "kokoro-v1": "ready"})
            status = self.get("/voice").json()
        self.assertEqual(started, ["whisper-small-en"])
        self.assertIn(status["models"]["whisper-small-en"], ("downloading", "missing", "ready"))
        self.assertEqual(self.client.post("/voice/prepare").status_code, 401)

    def test_agent_routes_require_token(self):
        for method, path in (("POST", "/agent/turn"), ("GET", "/agent/approvals"), ("POST", "/agent/approvals/x"), ("GET", "/agent/sessions"), ("GET", "/agent/sessions/x/events")):
            self.assertEqual(self.client.request(method, path).status_code, 401, path)


if __name__ == "__main__":
    unittest.main()
