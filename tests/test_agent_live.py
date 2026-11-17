import json
import unittest
from unittest.mock import patch

import httpx

import support
from agent_support import Script, database, registry, reply


def lines(*chunks):
    return "\n".join(json.dumps(chunk) for chunk in chunks) + "\n"


class StreamTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app import egress, llm

        self.llm, self.egress = llm, egress

    def serve(self, handler):
        real = self.egress.client
        return patch.object(self.egress, "client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))

    async def test_stream_delivers_fragments_and_same_result(self):
        seen = {}

        def handler(request):
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, text=lines(
                {"message": {"content": "Good "}, "done": False},
                {"message": {"content": "evening"}, "done": False},
                {"message": {"content": "."}, "done": True, "eval_count": 7, "prompt_eval_count": 30},
            ))

        fragments = []
        with self.serve(handler):
            result = await self.llm.chat([{"role": "user", "content": "hi"}], model="m", on_text=fragments.append)
        self.assertEqual(fragments, ["Good ", "evening", "."])
        self.assertEqual((result.text, result.eval_tokens, result.prompt_tokens, result.tool_calls), ("Good evening.", 7, 30, []))
        self.assertTrue(seen["body"]["stream"])

    async def test_without_callback_the_request_does_not_stream(self):
        seen = {}

        def handler(request):
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={"message": {"content": "ok"}})

        with self.serve(handler):
            await self.llm.chat([{"role": "user", "content": "hi"}], model="m")
        self.assertFalse(seen["body"]["stream"])

    async def test_stream_collects_tool_calls(self):
        call = {"function": {"name": "create_task", "arguments": {"title": "x"}}}
        body = lines(
            {"message": {"content": ""}, "done": False},
            {"message": {"content": "", "tool_calls": [call]}, "done": False},
            {"message": {"content": ""}, "done": True, "eval_count": 4},
        )
        fragments = []
        with self.serve(lambda request: httpx.Response(200, text=body)):
            result = await self.llm.chat([{"role": "user", "content": "x"}], model="m", tools=[{"type": "function"}], on_text=fragments.append)
        self.assertEqual(result.tool_calls, [{"name": "create_task", "arguments": {"title": "x"}}])
        self.assertEqual(fragments, [])

    async def test_stream_parse_error_is_malformed_tool_call(self):
        error = {"error": "XML syntax error on line 8: element <function> closed by </parameter>"}
        for response in (httpx.Response(500, json=error), httpx.Response(200, text=lines({"message": {"content": "a"}}, error))):
            with self.serve(lambda request, response=response: response):
                with self.assertRaises(self.llm.MalformedToolCall):
                    await self.llm.chat([{"role": "user", "content": "x"}], model="m", on_text=lambda text: None)

    async def test_stream_failures_are_model_unavailable(self):
        def refuse(request):
            raise httpx.ConnectError("down")

        for handler in (refuse, lambda r: httpx.Response(500, text="boom"), lambda r: httpx.Response(200, text="not json\n"),
                        lambda r: httpx.Response(200, text=lines({"error": "model crashed"})), lambda r: httpx.Response(200, text="")):
            with self.serve(handler):
                with self.assertRaises(self.llm.ModelUnavailable) as caught:
                    await self.llm.chat([{"role": "user", "content": "x"}], model="m", on_text=lambda text: None)
                self.assertNotIsInstance(caught.exception, self.llm.MalformedToolCall)


class LiveTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app import llm
        from app.agent import hooks, loop

        self.loop, self.llm = loop, llm
        if hooks.path().exists():
            hooks.path().unlink()
        self.connect = database()
        self.registry = registry()

    async def test_live_reports_text_steps_and_phase(self):
        snapshots = []
        calls = []

        async def model(messages, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                snapshots.append(("asking", agent.live(session)))
                return reply("", ("note", {"text": "a"}))
            kwargs["on_text"]("Done")
            kwargs["on_text"](" it.")
            snapshots.append(("streaming", agent.live(session)))
            return reply("Done it.")

        agent = self.loop.Agent(self.registry, self.connect, ask=model)
        session = agent.new_session()
        self.assertEqual(agent.live(session), {"busy": False, "text": "", "steps": [], "phase": "idle", "tool": None})
        result = await agent.turn(session, "do it")
        self.assertEqual(result.reply, "Done it.")
        asking, streaming = snapshots[0][1], snapshots[1][1]
        self.assertEqual((asking["busy"], asking["phase"], asking["text"], asking["steps"]), (True, "thinking", "", []))
        self.assertEqual((streaming["busy"], streaming["text"]), (True, "Done it."))
        self.assertEqual([step["tool"] for step in streaming["steps"]], ["note"])

    async def test_live_shows_the_running_tool(self):
        seen = {}
        from app.agent.tools import Tool

        async def peek(ctx):
            seen["live"] = ctx.agent.live(ctx.session_id)
            return "ok"

        self.registry.add(Tool("peek", "Look at live state", {"type": "object", "properties": {}}, "read", peek))
        agent = self.loop.Agent(self.registry, self.connect, ask=Script(reply("", ("peek", {})), reply("ok")))
        session = agent.new_session()
        await agent.turn(session, "peek")
        self.assertEqual((seen["live"]["phase"], seen["live"]["tool"]), ("tool", "peek"))

    async def test_live_text_resets_between_model_calls(self):
        texts = []

        async def model(messages, **kwargs):
            texts.append(agent.live(session)["text"])
            kwargs["on_text"]("thinking aloud")
            return reply("thinking aloud", ("look", {})) if len(texts) == 1 else reply("final")

        agent = self.loop.Agent(self.registry, self.connect, ask=model)
        session = agent.new_session()
        await agent.turn(session, "x")
        self.assertEqual(texts, ["", ""])

    async def test_live_clears_when_turn_ends(self):
        agent = self.loop.Agent(self.registry, self.connect, ask=Script(reply("", ("note", {"text": "a"})), reply("Done.")))
        session = agent.new_session()
        await agent.turn(session, "x")
        self.assertEqual(agent.live(session), {"busy": False, "text": "", "steps": [], "phase": "idle", "tool": None})
        self.assertEqual(agent.live("unknown")["busy"], False)

    async def test_live_survives_model_failure(self):
        agent = self.loop.Agent(self.registry, self.connect, ask=Script(self.llm.ModelUnavailable("down")))
        session = agent.new_session()
        result = await agent.turn(session, "x")
        self.assertEqual(result.status, "stopped")
        self.assertFalse(agent.live(session)["busy"])

    async def test_live_stays_busy_while_waiting_for_approval(self):
        agent = self.loop.Agent(self.registry, self.connect, ask=Script(reply("", ("wipe", {})), reply("Done.")))
        session = agent.new_session()
        paused = await agent.turn(session, "wipe")
        self.assertEqual((agent.live(session)["busy"], agent.live(session)["phase"]), (False, "approval"))
        await agent.resume(paused.approval["id"], True)
        self.assertEqual(agent.live(session)["phase"], "idle")


class LiveApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        cls.client = support.client()

    def setUp(self):
        self.agent = self.worker.agent()
        self._real = self.agent.ask

    def tearDown(self):
        self.agent.ask = self._real

    def test_create_session_endpoint(self):
        made = self.client.post("/agent/sessions", headers=support.HEADERS)
        self.assertEqual(made.status_code, 200)
        session = made.json()["id"]
        self.agent.ask = Script(reply("Hello."))
        body = self.client.post("/agent/turn", headers=support.HEADERS, json={"text": "hi", "session_id": session}).json()
        self.assertEqual((body["session_id"], body["reply"]), (session, "Hello."))
        self.assertEqual(self.client.post("/agent/sessions").status_code, 401)

    def test_live_endpoint(self):
        session = self.client.post("/agent/sessions", headers=support.HEADERS).json()["id"]
        body = self.client.get(f"/agent/sessions/{session}/live", headers=support.HEADERS).json()
        self.assertEqual(body, {"busy": False, "text": "", "steps": [], "phase": "idle", "tool": None})
        self.assertEqual(self.client.get(f"/agent/sessions/{session}/live").status_code, 401)

    def test_show_tool_is_a_client_action(self):
        self.agent.ask = Script(reply("", ("show", {"view": "TASKS"})), reply("Here are your tasks."))
        body = self.client.post("/agent/turn", headers=support.HEADERS, json={"text": "show my tasks"}).json()
        self.assertEqual(body["client_actions"], [{"name": "show", "arguments": {"view": "tasks"}}])
        self.agent.ask = Script(reply("", ("show", {"view": "garden"})), reply("I cannot show that yet."))
        body = self.client.post("/agent/turn", headers=support.HEADERS, json={"text": "show my garden"}).json()
        self.assertEqual(body["client_actions"], [])


if __name__ == "__main__":
    unittest.main()
