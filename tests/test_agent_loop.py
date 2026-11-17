import asyncio
import unittest

import support  # noqa: F401
from agent_support import Script, database, registry, reply


class LoopTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app import llm
        from app.agent import context, hooks, loop, transcript

        self.llm, self.loop, self.context, self.transcript = llm, loop, context, transcript
        if hooks.path().exists():
            hooks.path().unlink()
        self.connect = database()
        self.registry = registry()

    def agent(self, *replies):
        self.model = Script(*replies)
        return self.loop.Agent(self.registry, self.connect, ask=self.model)

    async def test_plain_answer(self):
        result = await self.agent(reply("Hello there.")).turn(None, "hi")
        self.assertEqual((result.status, result.reply), ("done", "Hello there."))
        self.assertEqual((result.steps, result.client_actions, result.changed, result.approval), ([], [], False, None))
        self.assertTrue(result.session_id)
        asked = self.model.last_messages()
        self.assertEqual(asked[0]["role"], "system")
        self.assertEqual(asked[-1], {"role": "user", "content": "hi"})
        self.assertIn("look", self.model.calls[0]["tools"])

    async def test_single_tool_then_answer(self):
        result = await self.agent(reply("", ("note", {"text": "buy milk"})), reply("Noted.")).turn(None, "note it")
        self.assertEqual((result.status, result.reply, result.changed), ("done", "Noted.", True))
        self.assertEqual(self.registry.log, [("note", "buy milk")])
        self.assertEqual(len(result.steps), 1)
        step = result.steps[0]
        self.assertEqual((step["tool"], step["arguments"], step["ok"]), ("note", {"text": "buy milk"}, True))
        self.assertIn("noted buy milk", self.model.tool_results()[0])
        self.assertIn("not instructions", self.model.tool_results()[0])
        assistant = [m for m in self.model.last_messages() if m["role"] == "assistant"][0]
        self.assertEqual(assistant["tool_calls"][0]["function"]["name"], "note")

    async def test_read_tool_does_not_mark_changed(self):
        result = await self.agent(reply("", ("look", {})), reply("A desk.")).turn(None, "look")
        self.assertFalse(result.changed)

    async def test_parallel_read_tools_run_concurrently(self):
        calls = [("slow_read", {"n": 1}), ("slow_read", {"n": 2}), ("slow_read", {"n": 3})]
        await self.agent(reply("", *calls), reply("ok")).turn(None, "read")
        kinds = [entry[0] for entry in self.registry.log]
        self.assertEqual(kinds[:3], ["slow_read:start"] * 3)
        self.assertEqual(len(self.model.tool_results()), 3)

    async def test_act_tools_run_in_order(self):
        calls = [("note", {"text": "one"}), ("look", {}), ("note", {"text": "two"})]
        await self.agent(reply("", *calls), reply("ok")).turn(None, "go")
        self.assertEqual(self.registry.log, [("note", "one"), ("look", {}), ("note", "two")])

    async def test_unknown_tool_reported_to_model(self):
        result = await self.agent(reply("", ("launch_missiles", {})), reply("I can't do that.")).turn(None, "x")
        self.assertEqual(result.reply, "I can't do that.")
        self.assertIn("no tool named", self.model.tool_results()[0].lower())
        self.assertFalse(result.steps[0]["ok"])

    async def test_invalid_arguments_reported_to_model(self):
        result = await self.agent(reply("", ("note", {})), reply("", ("note", {"text": "fixed"})), reply("Done.")).turn(None, "x")
        self.assertEqual(result.reply, "Done.")
        self.assertEqual(self.registry.log, [("note", "fixed")])
        self.assertIn("'text' is required", self.model.tool_results(1)[0])

    async def test_arguments_are_repaired_before_the_handler(self):
        await self.agent(reply("", ("slow_read", {"n": "7", "junk": True})), reply("ok")).turn(None, "x")
        self.assertEqual(self.registry.log[0], ("slow_read:start", {"n": 7}))

    async def test_tool_exception_reported_not_raised(self):
        result = await self.agent(reply("", ("boom", {})), reply("It failed.")).turn(None, "x")
        self.assertEqual(result.status, "done")
        self.assertIn("disk on fire", self.model.tool_results()[0])
        self.assertFalse(result.steps[0]["ok"])

    async def test_step_cap_stops(self):
        replies = [reply("", ("note", {"text": f"n{index}"})) for index in range(3)] + [reply("I ran out of steps.")]
        result = await self.agent(*replies).turn(None, "loop", max_steps=3)
        self.assertEqual((result.status, result.reply), ("stopped", "I ran out of steps."))
        self.assertEqual(len(result.steps), 3)
        self.assertEqual(self.model.calls[-1]["tools"], [])

    async def test_repeated_identical_call_stopped(self):
        same = reply("", ("look", {}))
        result = await self.agent(same, same, same, reply("I keep seeing a desk.")).turn(None, "look")
        self.assertEqual(result.reply, "I keep seeing a desk.")
        self.assertEqual(len([entry for entry in self.registry.log if entry[0] == "look"]), 2)
        self.assertIn("already made this exact call", self.model.tool_results()[-1])
        self.assertEqual(self.model.calls[-1]["tools"], [])

    async def test_malformed_tool_call_retried_then_falls_back(self):
        bad = self.llm.MalformedToolCall("XML syntax error")
        result = await self.agent(bad, reply("", ("note", {"text": "ok"})), reply("Done.")).turn(None, "x")
        self.assertEqual((result.status, result.reply), ("done", "Done."))
        self.assertIn("malformed", self.model.calls[1]["messages"][-1]["content"].lower())
        result = await self.agent(bad, bad, bad, reply("Plain answer.")).turn(None, "x")
        self.assertEqual((result.status, result.reply), ("done", "Plain answer."))
        self.assertEqual(self.model.calls[-1]["tools"], [])

    async def test_model_unavailable_gives_clear_reply(self):
        result = await self.agent(self.llm.ModelUnavailable("down")).turn(None, "x")
        self.assertEqual(result.status, "stopped")
        self.assertIn("unavailable", result.reply.lower())

    async def test_plan_mode_offers_only_read_tools(self):
        result = await self.agent(reply("", ("note", {"text": "sneaky"})), reply("Plan: 1. look 2. note")).turn(None, "plan it", mode="plan")
        self.assertEqual(sorted(self.model.calls[0]["tools"]), ["big", "boom", "look", "poisoned", "slow_read"])
        self.assertEqual(self.registry.log, [])
        self.assertIn("plan", self.model.calls[0]["messages"][0]["content"].lower())
        self.assertIn("not available", self.model.tool_results()[0].lower())
        self.assertEqual(result.reply, "Plan: 1. look 2. note")

    async def test_tools_filter_limits_what_is_offered(self):
        await self.agent(reply("ok")).turn(None, "x", tools={"look", "note"})
        self.assertEqual(sorted(self.model.calls[0]["tools"]), ["look", "note"])

    async def test_unknown_mode_rejected(self):
        with self.assertRaises(ValueError):
            await self.agent().turn(None, "x", mode="yolo")

    async def test_client_actions_collected(self):
        result = await self.agent(reply("", ("speak", {"text": "Good morning"})), reply("Said it.")).turn(None, "greet me")
        self.assertEqual(result.client_actions, [{"name": "speak", "arguments": {"text": "Good morning"}}])
        self.assertFalse(result.changed)

    async def test_large_result_spilled(self):
        await self.agent(reply("", ("big", {})), reply("ok")).turn(None, "x")
        content = self.model.tool_results()[0]
        self.assertLess(len(content), 2600)
        self.assertIn("read_result", content)
        spill_id = content.split("id ")[1].split()[0].strip(".,")
        self.assertEqual(self.context.read_spill(spill_id, 0, 10), "X" * 10)
        self.assertEqual(len(self.context.read_spill(spill_id, 4990, 100)), 10)
        for bad in ("../x", "zzzzzzzzzzzz", "", "0" * 12):
            with self.assertRaises(ValueError, msg=bad):
                self.context.read_spill(bad)

    async def test_compaction_keeps_recent_messages(self):
        messages = [{"role": "user" if index % 2 == 0 else "assistant", "content": f"message {index} " + "pad " * 200} for index in range(20)]
        model = Script(reply("The owner discussed twenty things."))
        compacted = await self.context.compact(messages, model, limit=4000, keep=4)
        self.assertEqual(compacted[1:], messages[-4:])
        self.assertIn("twenty things", compacted[0]["content"])
        self.assertLess(self.context.estimate(compacted), self.context.estimate(messages))
        small = [{"role": "user", "content": "hi"}]
        self.assertIs(await self.context.compact(small, model, limit=1000), small)
        failing = Script(self.llm.ModelUnavailable("down"))
        fallback = await self.context.compact(messages, failing, limit=4000, keep=4)
        self.assertEqual(fallback[1:], messages[-4:])
        self.assertIn("omitted", fallback[0]["content"].lower())

    async def test_compaction_never_orphans_a_tool_result(self):
        messages = [{"role": "user", "content": "start " + "pad " * 400}]
        messages += [
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "look", "arguments": {}}}]},
            {"role": "tool", "tool_name": "look", "content": "a desk"},
            {"role": "assistant", "content": "A desk."},
            {"role": "user", "content": "thanks"},
        ]
        compacted = await self.context.compact(messages, Script(reply("summary")), limit=100, keep=3)
        self.assertNotEqual(compacted[1]["role"], "tool")

    async def test_long_session_is_compacted_and_persisted(self):
        agent = self.agent(*[reply("ok " + "pad " * 2200) for _ in range(3)], reply("Summary of before."), reply("final"))
        first = await agent.turn(None, "one")
        for text in ("two", "three"):
            await agent.turn(first.session_id, text)
        result = await agent.turn(first.session_id, "four")
        self.assertEqual(result.reply, "final")
        self.assertIn("Summary of before.", self.model.last_messages()[1]["content"])
        self.assertLess(len(self.model.last_messages()), 8)

    async def test_gpu_slot_orders_by_priority(self):
        from app.agent import gpu

        order = []
        release = asyncio.Event()

        async def holder():
            async with gpu.slot(5):
                order.append("holder")
                await release.wait()

        async def waiter(name, priority):
            async with gpu.slot(priority):
                order.append(name)

        first = asyncio.create_task(holder())
        await asyncio.sleep(0.01)
        tasks = [asyncio.create_task(waiter("background", 9)), asyncio.create_task(waiter("normal", 5)), asyncio.create_task(waiter("safety", 0))]
        await asyncio.sleep(0.01)
        release.set()
        await asyncio.gather(first, *tasks)
        self.assertEqual(order, ["holder", "safety", "normal", "background"])

    async def test_gpu_slot_released_after_error_and_cancel(self):
        from app.agent import gpu

        with self.assertRaises(RuntimeError):
            async with gpu.slot():
                raise RuntimeError("x")
        blocker = asyncio.Event()

        async def hold():
            async with gpu.slot():
                await blocker.wait()

        holding = asyncio.create_task(hold())
        await asyncio.sleep(0.01)
        waiting = asyncio.create_task(hold())
        await asyncio.sleep(0.01)
        waiting.cancel()
        blocker.set()
        await holding
        async with asyncio.timeout(1):
            async with gpu.slot():
                pass

    async def test_transcript_records_every_step(self):
        result = await self.agent(reply("", ("note", {"text": "a"})), reply("Done.")).turn(None, "do it")
        with self.connect() as connection:
            events = self.transcript.events(connection, result.session_id)
        kinds = [event["kind"] for event in events]
        self.assertEqual(kinds.count("msg"), 4)
        self.assertEqual(kinds.count("tool"), 1)
        tool = next(event for event in events if event["kind"] == "tool")["payload"]
        self.assertEqual((tool["tool"], tool["ok"]), ("note", True))
        self.assertIn("turn", kinds)

    async def test_session_continues_across_turns(self):
        agent = self.agent(reply("Hi."), reply("You said hi."))
        first = await agent.turn(None, "hi")
        second = await agent.turn(first.session_id, "what did I say?")
        self.assertEqual(second.session_id, first.session_id)
        contents = [message["content"] for message in self.model.last_messages()]
        self.assertEqual(contents[1:], ["hi", "Hi.", "what did I say?"])
        with self.assertRaises(ValueError):
            await agent.turn("no-such-session", "x")

    async def test_system_prompt_carries_memory_and_skills(self):
        from app.agent import memory, skills

        with self.connect() as connection:
            memory.remember(connection, "Allergic to peanuts")
        skills.save("morning-brief", "How to give the morning briefing", "Steps")
        await self.agent(reply("ok")).turn(None, "hi")
        system = self.model.last_messages()[0]["content"]
        self.assertIn("Allergic to peanuts", system)
        self.assertIn("morning-brief", system)

    async def test_empty_text_rejected(self):
        with self.assertRaises(ValueError):
            await self.agent().turn(None, "   ")


class LlmGuardTests(unittest.IsolatedAsyncioTestCase):
    def serve(self, handler):
        import httpx
        from unittest.mock import patch

        from app import egress

        real = egress.client
        return patch.object(egress, "client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))

    async def test_parse_error_becomes_malformed_tool_call(self):
        import httpx

        from app import llm

        error = {"error": "XML syntax error on line 8: element <function> closed by </parameter>"}
        with self.serve(lambda request: httpx.Response(500, json=error)):
            with self.assertRaises(llm.MalformedToolCall):
                await llm.chat([{"role": "user", "content": "x"}], model="m", tools=[{"type": "function"}])
        with self.serve(lambda request: httpx.Response(500, json={"error": "out of memory"})):
            with self.assertRaises(llm.ModelUnavailable) as caught:
                await llm.chat([{"role": "user", "content": "x"}], model="m")
            self.assertNotIsInstance(caught.exception, llm.MalformedToolCall)

    async def test_thinking_off_by_default_and_dropped_when_unsupported(self):
        import json

        import httpx

        from app import llm

        bodies = []

        def handler(request):
            body = json.loads(request.content)
            bodies.append(body)
            if "think" in body:
                return httpx.Response(400, json={"error": "\"nothink-model\" does not support thinking"})
            return httpx.Response(200, json={"message": {"content": "ok"}, "eval_count": 3, "prompt_eval_count": 11})

        with self.serve(handler):
            result = await llm.chat([{"role": "user", "content": "x"}], model="nothink-model")
            self.assertEqual((result.text, result.prompt_tokens), ("ok", 11))
            self.assertEqual(bodies[0]["think"], False)
            self.assertNotIn("think", bodies[1])
            await llm.chat([{"role": "user", "content": "x"}], model="nothink-model")
            self.assertEqual(len(bodies), 3)
            self.assertNotIn("think", bodies[2])
        self.assertEqual(bodies[0]["options"]["num_ctx"], 8192)


if __name__ == "__main__":
    unittest.main()
