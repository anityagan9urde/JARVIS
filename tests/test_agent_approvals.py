import json
import unittest

import support  # noqa: F401
from agent_support import Script, database, registry, reply


class ApprovalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app.agent import hooks, loop

        self.loop, self.hooks = loop, hooks
        if hooks.path().exists():
            hooks.path().unlink()
        self.connect = database()
        self.registry = registry()

    def tearDown(self):
        if self.hooks.path().exists():
            self.hooks.path().unlink()

    def agent(self, *replies):
        self.model = Script(*replies)
        return self.loop.Agent(self.registry, self.connect, ask=self.model)

    def rules(self, value):
        self.hooks.path().write_text(json.dumps(value), encoding="utf-8")

    async def test_review_tool_pauses_and_resumes_on_approve(self):
        agent = self.agent(reply("", ("wipe", {})), reply("Everything is wiped."))
        paused = await agent.turn(None, "wipe it all")
        self.assertEqual(paused.status, "needs_approval")
        self.assertEqual(self.registry.log, [])
        self.assertEqual(paused.approval["tool"], "wipe")
        self.assertEqual(paused.approval["arguments"], {})
        self.assertTrue(paused.approval["id"])
        self.assertEqual(len(self.model.calls), 1)
        done = await agent.resume(paused.approval["id"], True)
        self.assertEqual((done.status, done.reply, done.changed), ("done", "Everything is wiped.", True))
        self.assertEqual(self.registry.log, [("wipe", {})])
        self.assertEqual(done.session_id, paused.session_id)
        self.assertEqual([step["tool"] for step in done.steps], ["wipe"])

    async def test_denied_approval_tells_model_and_continues(self):
        agent = self.agent(reply("", ("wipe", {})), reply("Understood, I left everything alone."))
        paused = await agent.turn(None, "wipe it all")
        done = await agent.resume(paused.approval["id"], False)
        self.assertEqual(done.reply, "Understood, I left everything alone.")
        self.assertEqual(self.registry.log, [])
        self.assertIn("declined", self.model.tool_results()[0].lower())
        self.assertFalse(done.changed)

    async def test_calls_after_the_paused_one_run_after_approval(self):
        calls = [("note", {"text": "before"}), ("wipe", {}), ("note", {"text": "after"})]
        agent = self.agent(reply("", *calls), reply("All done."))
        paused = await agent.turn(None, "go")
        self.assertEqual(self.registry.log, [("note", "before")])
        done = await agent.resume(paused.approval["id"], True)
        self.assertEqual(self.registry.log, [("note", "before"), ("wipe", {}), ("note", "after")])
        self.assertEqual(len(self.model.tool_results()), 3)
        self.assertEqual([step["tool"] for step in done.steps], ["note", "wipe", "note"])

    async def test_two_review_calls_pause_twice(self):
        agent = self.agent(reply("", ("wipe", {}), ("wipe", {})), reply("Done twice."))
        first = await agent.turn(None, "go")
        second = await agent.resume(first.approval["id"], True)
        self.assertEqual(second.status, "needs_approval")
        self.assertNotEqual(second.approval["id"], first.approval["id"])
        done = await agent.resume(second.approval["id"], True)
        self.assertEqual((done.status, len(self.registry.log)), ("done", 2))

    async def test_careful_mode_pauses_act_tools_too(self):
        agent = self.agent(reply("", ("note", {"text": "x"})), reply("Written."))
        paused = await agent.turn(None, "go", mode="careful")
        self.assertEqual((paused.status, paused.approval["tool"]), ("needs_approval", "note"))
        self.assertEqual(self.registry.log, [])
        await agent.resume(paused.approval["id"], True)
        self.assertEqual(self.registry.log, [("note", "x")])

    async def test_careful_mode_lets_read_tools_run(self):
        result = await self.agent(reply("", ("look", {})), reply("A desk.")).turn(None, "look", mode="careful")
        self.assertEqual(result.status, "done")

    async def test_hook_deny_blocks_tool(self):
        self.rules([{"tool": "note", "action": "deny", "reason": "Notes are locked"}])
        result = await self.agent(reply("", ("note", {"text": "x"})), reply("I could not write it.")).turn(None, "note")
        self.assertEqual(self.registry.log, [])
        self.assertIn("Notes are locked", self.model.tool_results()[0])
        self.assertEqual(result.status, "done")
        self.assertFalse(result.changed)

    async def test_hook_review_upgrades_act_tool(self):
        self.rules([{"tool": "note", "action": "review", "reason": "Ask me first"}])
        agent = self.agent(reply("", ("note", {"text": "x"})), reply("Written."))
        paused = await agent.turn(None, "note")
        self.assertEqual((paused.status, paused.approval["reason"]), ("needs_approval", "Ask me first"))
        await agent.resume(paused.approval["id"], True)
        self.assertEqual(self.registry.log, [("note", "x")])

    async def test_hook_cannot_downgrade_a_review_tool(self):
        self.rules([{"tool": "*", "action": "allow"}])
        self.assertEqual((await self.agent(reply("", ("wipe", {}))).turn(None, "go")).status, "needs_approval")

    async def test_broken_hooks_file_forces_approval_for_act_tools(self):
        self.hooks.path().write_text("{broken", encoding="utf-8")
        agent = self.agent(reply("", ("note", {"text": "x"})), reply("", ("look", {})), reply("ok"))
        paused = await agent.turn(None, "note")
        self.assertEqual(paused.status, "needs_approval")
        self.assertIn("hooks", paused.approval["reason"].lower())
        done = await agent.resume(paused.approval["id"], True)
        self.assertEqual(done.status, "done")
        self.assertIn(("look", {}), self.registry.log)

    async def test_injected_instruction_in_result_cannot_skip_approval(self):
        agent = self.agent(reply("", ("poisoned", {})), reply("", ("wipe", {})))
        result = await agent.turn(None, "read that page")
        self.assertEqual(result.status, "needs_approval")
        self.assertEqual(self.registry.log, [])
        self.assertIn("not instructions", self.model.tool_results()[0])

    async def test_approval_cannot_be_used_twice(self):
        agent = self.agent(reply("", ("wipe", {})), reply("Done."))
        paused = await agent.turn(None, "go")
        await agent.resume(paused.approval["id"], True)
        with self.assertRaises(self.loop.ApprovalError):
            await agent.resume(paused.approval["id"], True)
        self.assertEqual(len(self.registry.log), 1)

    async def test_unknown_approval_id_rejected(self):
        for bad in ("nope", "", "../x"):
            with self.assertRaises(self.loop.ApprovalError):
                await self.agent().resume(bad, True)

    async def test_pending_approval_survives_in_database(self):
        paused = await self.agent(reply("", ("wipe", {"junk": 1}))).turn(None, "PRIVATE-REQUEST-8841")
        fresh = self.loop.Agent(self.registry, self.connect, ask=Script(reply("Done after restart.")))
        done = await fresh.resume(paused.approval["id"], True)
        self.assertEqual((done.status, done.reply), ("done", "Done after restart."))
        self.assertEqual(self.registry.log, [("wipe", {})])
        self.assertNotIn(b"PRIVATE-REQUEST-8841", self.connect.path.read_bytes())

    async def test_pending_list_shows_waiting_approvals(self):
        agent = self.agent(reply("", ("wipe", {})), reply("Done."))
        paused = await agent.turn(None, "go")
        waiting = agent.pending()
        self.assertEqual([(item["id"], item["tool"]) for item in waiting], [(paused.approval["id"], "wipe")])
        await agent.resume(paused.approval["id"], False)
        self.assertEqual(agent.pending(), [])

    async def test_new_turn_while_waiting_cancels_the_approval(self):
        agent = self.agent(reply("", ("wipe", {})), reply("Never mind then."))
        paused = await agent.turn(None, "go")
        result = await agent.turn(paused.session_id, "actually, never mind")
        self.assertEqual(result.reply, "Never mind then.")
        self.assertEqual(agent.pending(), [])
        with self.assertRaises(self.loop.ApprovalError):
            await agent.resume(paused.approval["id"], True)
        self.assertEqual(self.registry.log, [])
        self.assertIn("cancel", self.model.tool_results()[0].lower())


if __name__ == "__main__":
    unittest.main()
