import unittest
from datetime import datetime, timedelta

import support
from agent_support import Script, database, registry, reply


class HelperTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app.agent import helpers, hooks, loop, transcript

        self.helpers, self.loop, self.transcript = helpers, loop, transcript
        if hooks.path().exists():
            hooks.path().unlink()
        self.connect = database()
        self.registry = registry()

    async def test_helper_gets_fresh_context_and_restricted_tools(self):
        model = Script(reply("Parent answer."), reply("", ("look", {})), reply("Helper report: a desk."))
        agent = self.loop.Agent(self.registry, self.connect, ask=model)
        parent = await agent.turn(None, "PARENT-ONLY-SECRET")
        report = await self.helpers.run(agent, parent.session_id, "Describe the room")
        self.assertEqual(report, "Helper report: a desk.")
        helper_call = model.calls[1]
        self.assertEqual(sorted(helper_call["tools"]), ["big", "boom", "look", "note", "poisoned", "slow_read"])
        text = " ".join(str(message.get("content")) for message in helper_call["messages"])
        self.assertNotIn("PARENT-ONLY-SECRET", text)
        self.assertIn("Describe the room", text)
        with self.connect() as connection:
            sessions = self.transcript.sessions(connection)
        self.assertEqual((sessions[0]["kind"], sessions[0]["parent_id"]), ("helper", parent.session_id))

    async def test_helper_tool_filter(self):
        model = Script(reply("x"), reply("done"))
        agent = self.loop.Agent(self.registry, self.connect, ask=model)
        parent = await agent.turn(None, "hi")
        await self.helpers.run(agent, parent.session_id, "job", tools={"look", "wipe", "speak"})
        self.assertEqual(model.calls[1]["tools"], ["look"])

    async def test_helper_report_truncated(self):
        model = Script(reply("x"), reply("R" * 9000))
        agent = self.loop.Agent(self.registry, self.connect, ask=model)
        parent = await agent.turn(None, "hi")
        report = await self.helpers.run(agent, parent.session_id, "job")
        self.assertLessEqual(len(report), 4000)

    async def test_helper_that_needs_approval_stops_and_says_so(self):
        import json

        from app.agent import hooks

        hooks.path().write_text(json.dumps([{"tool": "note", "action": "review"}]), encoding="utf-8")
        try:
            model = Script(reply("x"), reply("", ("note", {"text": "y"})))
            agent = self.loop.Agent(self.registry, self.connect, ask=model)
            parent = await agent.turn(None, "hi")
            report = await self.helpers.run(agent, parent.session_id, "job")
            self.assertIn("approval", report.lower())
            self.assertEqual(agent.pending(), [])
            self.assertEqual(self.registry.log, [])
        finally:
            hooks.path().unlink()

    async def test_empty_brief_rejected(self):
        agent = self.loop.Agent(self.registry, self.connect, ask=Script())
        with self.assertRaises(ValueError):
            await self.helpers.run(agent, "x", "  ")


class DeliberateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app import llm
        from app.agent import deliberate

        self.deliberate, self.llm = deliberate, llm
        self.prompt = [{"role": "system", "content": "s"}, {"role": "user", "content": "Which is heavier?"}]

    async def test_deliberate_picks_judged_draft(self):
        model = Script(reply("Draft A"), reply("Draft B"), reply("Draft C"), reply("The best is 2."))
        self.assertEqual(await self.deliberate.best(self.prompt, model), "Draft B")
        self.assertEqual(model.calls[0]["options"]["temperature"], 0.7)
        judge = model.calls[3]
        self.assertEqual(judge["options"]["temperature"], 0)
        self.assertIn("Draft C", judge["messages"][-1]["content"])
        self.assertIn("Which is heavier?", judge["messages"][-1]["content"])

    async def test_first_draft_can_be_supplied(self):
        model = Script(reply("Draft B"), reply("Draft C"), reply("3"))
        self.assertEqual(await self.deliberate.best(self.prompt, model, first="Draft A"), "Draft C")
        self.assertEqual(len(model.calls), 3)

    async def test_deliberate_survives_bad_judge(self):
        for verdict in (reply("I like them all"), reply("7"), reply("0"), self.llm.ModelUnavailable("down")):
            model = Script(reply("Draft A"), reply("Draft B"), reply("Draft C"), verdict)
            self.assertEqual(await self.deliberate.best(self.prompt, model), "Draft A")

    async def test_identical_drafts_skip_the_judge(self):
        model = Script(reply("Same"), reply(" Same "), reply("Same"))
        self.assertEqual(await self.deliberate.best(self.prompt, model), "Same")
        self.assertEqual(len(model.calls), 3)

    async def test_failed_drafts_are_skipped(self):
        model = Script(reply("Draft A"), self.llm.ModelUnavailable("down"), reply("Draft C"), reply("2"))
        self.assertEqual(await self.deliberate.best(self.prompt, model), "Draft C")
        with self.assertRaises(self.llm.ModelUnavailable):
            await self.deliberate.best(self.prompt, Script(*[self.llm.ModelUnavailable("down")] * 3))


class BuiltinTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        support.client()

    def setUp(self):
        from app.agent import builtin, hooks, loop

        self.builtin, self.loop = builtin, loop
        if hooks.path().exists():
            hooks.path().unlink()
        self.registry = builtin.registry(self.worker)

    def agent(self, *replies):
        self.model = Script(*replies)
        return self.loop.Agent(self.registry, self.worker.db_session, ask=self.model)

    def tasks(self):
        return self.worker.state()["tasks"]

    async def test_every_builtin_has_valid_schema(self):
        from app.agent.tools import TIERS

        expected = {
            "list_tasks": "read", "create_task": "act", "complete_task": "act", "delete_task": "review", "create_goal": "act",
            "schedule_mission": "act", "remember": "act", "recall": "read", "forget": "review", "list_skills": "read",
            "load_skill": "read", "read_result": "read", "system_stats": "read", "update_todos": "act",
            "spawn_helper": "act", "speak": "client", "set_output_device": "client", "show": "client", "get_weather": "read", "look": "read", "music_status": "read", "control_music": "act", "play_music": "act", "mood_music": "act", "health_status": "read", "keep_me_awake": "act", "express": "act", "turn_camera": "act", "room_notes": "read", "move_camera": "act", "save_camera_view": "act", "watch_room": "act", "camera_status": "read",
        }
        self.assertEqual({name: self.registry.get(name).tier for name in self.registry.names()}, expected)
        for schema in self.registry.schemas():
            function = schema["function"]
            self.assertGreater(len(function["description"]), 15, function["name"])
            self.assertEqual(function["parameters"]["type"], "object")
            for required in function["parameters"].get("required", []):
                self.assertIn(required, function["parameters"]["properties"], function["name"])
        self.assertTrue(all(self.registry.get(name).tier in TIERS for name in self.registry.names()))

    async def test_task_tools_change_state(self):
        due = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT09:00")
        agent = self.agent(
            reply("", ("create_task", {"title": "Builtin test: renew passport", "priority": "1", "due": due})),
            reply("", ("list_tasks", {})),
            reply("Added."),
        )
        result = await agent.turn(None, "add it")
        self.assertTrue(result.changed)
        task = next(item for item in self.tasks() if item["title"] == "Builtin test: renew passport")
        self.assertEqual((task["priority"], task["status"]), (1, "open"))
        self.assertTrue(task["due_at"])
        self.assertIn("renew passport", self.model.tool_results()[1])

    async def test_bad_due_date_reported(self):
        agent = self.agent(reply("", ("create_task", {"title": "Builtin test: bad date", "due": "next Friday-ish"})), reply("Could not."))
        await agent.turn(None, "add it")
        self.assertIn("date", self.model.tool_results()[0].lower())
        self.assertFalse(any(item["title"] == "Builtin test: bad date" for item in self.tasks()))

    async def test_complete_task_matches_by_title(self):
        for title in ("Builtin test: file taxes", "Builtin test: file nails", "Builtin test: water plants"):
            self.worker.create_task(self.worker.TaskCreate(title=title))
        agent = self.agent(
            reply("", ("complete_task", {"title": "water PLANTS"})),
            reply("", ("complete_task", {"title": "Builtin test: file"})),
            reply("", ("complete_task", {"title": "no such thing at all"})),
            reply("Done."),
        )
        await agent.turn(None, "tick them")
        by_title = {item["title"]: item["status"] for item in self.tasks()}
        self.assertEqual(by_title["Builtin test: water plants"], "done")
        self.assertEqual(by_title["Builtin test: file taxes"], "open")
        results = [message["content"] for message in self.model.last_messages() if message.get("role") == "tool"]
        self.assertIn("more than one", results[1].lower())
        self.assertIn("file taxes", results[1])
        self.assertIn("no open task", results[2].lower())

    async def test_delete_task_is_review_tier(self):
        self.worker.create_task(self.worker.TaskCreate(title="Builtin test: delete me"))
        agent = self.agent(reply("", ("delete_task", {"title": "delete me"})), reply("Deleted."))
        paused = await agent.turn(None, "delete it")
        self.assertEqual(paused.status, "needs_approval")
        self.assertTrue(any(item["title"] == "Builtin test: delete me" for item in self.tasks()))
        await agent.resume(paused.approval["id"], True)
        self.assertFalse(any(item["title"] == "Builtin test: delete me" for item in self.tasks()))

    async def test_goal_and_mission_tools(self):
        when = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT08:00")
        agent = self.agent(
            reply("", ("create_goal", {"title": "Builtin test: run a marathon"}), ("schedule_mission", {"kind": "briefing", "when": when, "repeat": "DAILY"})),
            reply("", ("schedule_mission", {"kind": "briefing", "when": "soonish"})),
            reply("Set."),
        )
        await agent.turn(None, "set up")
        state = self.worker.state()
        self.assertTrue(any(goal["title"] == "Builtin test: run a marathon" for goal in state["goals"]))
        mission = next(item for item in state["missions"] if item["kind"] == "briefing" and item["repeat"] == "daily")
        self.assertTrue(mission["scheduled_at"])
        self.assertIn("date", self.model.tool_results()[-1].lower())

    async def test_memory_tools(self):
        agent = self.agent(
            reply("", ("remember", {"fact": "Builtin test: the gate code is 4411"})),
            reply("", ("recall", {"query": "gate code"})),
            reply("4411."),
        )
        await agent.turn(None, "remember then recall")
        self.assertIn("4411", self.model.tool_results()[1])
        self.assertIn("gate code is 4411", self.model.last_messages()[0]["content"])

    async def test_forget_needs_approval(self):
        from app.agent import memory

        with self.worker.db_session() as connection:
            fact = memory.remember(connection, "Builtin test: forget this fact")
        agent = self.agent(reply("", ("forget", {"fact_id": fact["id"]})), reply("Forgotten."))
        paused = await agent.turn(None, "forget it")
        self.assertEqual(paused.status, "needs_approval")
        await agent.resume(paused.approval["id"], True)
        with self.worker.db_session() as connection:
            self.assertFalse(any(item["id"] == fact["id"] for item in memory.all_facts(connection)))

    async def test_skill_tools(self):
        from app.agent import skills

        skills.save("builtin-test-skill", "A test skill", "Step one. Step two.")
        agent = self.agent(reply("", ("list_skills", {})), reply("", ("load_skill", {"name": "builtin-test-skill"})), reply("", ("load_skill", {"name": "../hooks"})), reply("ok"))
        await agent.turn(None, "skills")
        results = [message["content"] for message in self.model.last_messages() if message.get("role") == "tool"]
        self.assertIn("builtin-test-skill", results[0])
        self.assertIn("Step one. Step two.", results[1])
        self.assertIn("no skill", results[2].lower())

    async def test_read_result_refuses_traversal(self):
        from app.agent import context

        preview = context.spill("Z" * 3000)
        spill_id = preview.split("id ")[1].split()[0]
        agent = self.agent(reply("", ("read_result", {"id": spill_id, "offset": 2990})), reply("", ("read_result", {"id": "../../jarvis.sqlite3"})), reply("ok"))
        await agent.turn(None, "read")
        results = [message["content"] for message in self.model.last_messages() if message.get("role") == "tool"]
        self.assertTrue(results[0].endswith("Z" * 10))
        self.assertIn("unknown result id", results[1].lower())

    async def test_update_todos_validates_status(self):
        good = [{"title": "Gather notes", "status": "done"}, {"title": "Write report", "status": "in_progress"}]
        agent = self.agent(
            reply("", ("update_todos", {"todos": good})),
            reply("", ("update_todos", {"todos": [{"title": "x", "status": "exploded"}]})),
            reply("", ("update_todos", {"todos": [{"status": "done"}]})),
            reply("ok"),
        )
        await agent.turn(None, "plan")
        results = [message["content"] for message in self.model.last_messages() if message.get("role") == "tool"]
        self.assertIn("2", results[0])
        self.assertIn("status", results[1].lower())
        self.assertIn("title", results[2].lower())
        self.assertIn("[in_progress] Write report", self.model.last_messages()[0]["content"])

    async def test_system_stats(self):
        agent = self.agent(reply("", ("system_stats", {})), reply("ok"))
        await agent.turn(None, "stats")
        self.assertIn("ram", self.model.tool_results()[0].lower())

    async def test_spawn_helper_runs_a_helper(self):
        agent = self.agent(reply("", ("spawn_helper", {"brief": "Count the open tasks"})), reply("Helper says: 3 tasks."), reply("You have 3 open tasks."))
        result = await agent.turn(None, "how many tasks?")
        self.assertEqual(result.reply, "You have 3 open tasks.")
        self.assertNotIn("spawn_helper", self.model.calls[1]["tools"])
        self.assertNotIn("speak", self.model.calls[1]["tools"])
        self.assertNotIn("delete_task", self.model.calls[1]["tools"])
        self.assertIn("Helper says: 3 tasks.", self.model.tool_results()[0])

    async def test_client_tools_become_actions(self):
        agent = self.agent(reply("", ("speak", {"text": "Hello"}), ("set_output_device", {"device": "USB speakers"})), reply("ok"))
        result = await agent.turn(None, "say hello on usb")
        self.assertEqual([action["name"] for action in result.client_actions], ["speak", "set_output_device"])


if __name__ == "__main__":
    unittest.main()
