import unittest

import support
from agent_support import Script, reply


class SubtaskApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        cls.client = support.client()

    def post(self, path, body):
        return self.client.post(path, headers=support.HEADERS, json=body)

    def task(self, task_id):
        return next((item for item in self.worker.state()["tasks"] if item["id"] == task_id), None)

    def test_a_subtask_belongs_to_its_parent(self):
        parent = self.post("/tasks", {"title": "Subtask test: move house"}).json()
        self.assertIsNone(parent["parent_id"])
        child = self.post("/tasks", {"title": "Subtask test: book a van", "parent_id": parent["id"]})
        self.assertEqual(child.status_code, 200, child.text)
        self.assertEqual(child.json()["parent_id"], parent["id"])

    def test_one_level_only(self):
        parent = self.post("/tasks", {"title": "Subtask test: level one"}).json()
        child = self.post("/tasks", {"title": "Subtask test: level two", "parent_id": parent["id"]}).json()
        grandchild = self.post("/tasks", {"title": "Subtask test: level three", "parent_id": child["id"]})
        self.assertEqual(grandchild.status_code, 422)
        self.assertIn("subtask", grandchild.json()["detail"].lower())

    def test_parent_must_exist(self):
        self.assertEqual(self.post("/tasks", {"title": "Subtask test: orphan", "parent_id": "nope"}).status_code, 404)

    def test_finishing_a_task_finishes_its_open_steps(self):
        parent = self.post("/tasks", {"title": "Subtask test: finish me"}).json()
        child = self.post("/tasks", {"title": "Subtask test: a step", "parent_id": parent["id"]}).json()
        self.client.patch(f"/tasks/{parent['id']}", headers=support.HEADERS, json={"status": "done"})
        self.assertEqual(self.task(child["id"])["status"], "done")

    def test_deleting_a_task_deletes_its_steps(self):
        parent = self.post("/tasks", {"title": "Subtask test: delete me"}).json()
        child = self.post("/tasks", {"title": "Subtask test: a doomed step", "parent_id": parent["id"]}).json()
        self.assertEqual(self.client.delete(f"/tasks/{parent['id']}", headers=support.HEADERS).status_code, 200)
        self.assertIsNone(self.task(child["id"]))

    def test_a_task_cannot_become_its_own_parent_by_patch(self):
        parent = self.post("/tasks", {"title": "Subtask test: patch parent"}).json()
        other = self.post("/tasks", {"title": "Subtask test: patch child"}).json()
        moved = self.client.patch(f"/tasks/{other['id']}", headers=support.HEADERS, json={"parent_id": parent["id"]})
        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual(moved.json()["parent_id"], parent["id"])
        self.assertEqual(self.client.patch(f"/tasks/{parent['id']}", headers=support.HEADERS, json={"parent_id": parent["id"]}).status_code, 422)
        self.assertEqual(self.client.patch(f"/tasks/{parent['id']}", headers=support.HEADERS, json={"parent_id": other["id"]}).status_code, 422)
        detached = self.client.patch(f"/tasks/{other['id']}", headers=support.HEADERS, json={"parent_id": None})
        self.assertIsNone(detached.json()["parent_id"])


class SubtaskToolTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        support.client()

    def setUp(self):
        from app.agent import builtin, loop

        self.registry = builtin.registry(self.worker)
        self.loop = loop

    def agent(self, *replies):
        self.model = Script(*replies)
        return self.loop.Agent(self.registry, self.worker.db_session, ask=self.model)

    async def test_the_model_breaks_a_task_into_steps(self):
        self.worker.create_task(self.worker.TaskCreate(title="Tool subtask: find a 22 LPA job", priority=1))
        agent = self.agent(
            reply("", ("create_task", {"title": "Update the resume", "parent": "22 LPA job"})),
            reply("", ("create_task", {"title": "List target companies", "parent": "22 LPA job"})),
            reply("", ("list_tasks", {})),
            reply("Added two steps."),
        )
        await agent.turn(None, "break it down")
        tasks = self.worker.state()["tasks"]
        parent = next(item for item in tasks if item["title"] == "Tool subtask: find a 22 LPA job")
        steps = [item["title"] for item in tasks if item["parent_id"] == parent["id"]]
        self.assertCountEqual(steps, ["Update the resume", "List target companies"])
        results = self.model.tool_results()
        self.assertIn("step of", results[0].lower())
        listed = results[2]
        self.assertIn('"title": "Tool subtask: find a 22 LPA job", "priority": 1, "due": null, "steps": '
                      '[{"title": "Update the resume", "due": null}, {"title": "List target companies", "due": null}]', listed)
        self.assertNotIn('"title": "Update the resume", "priority"', listed)  # steps are nested, not repeated at the top

    async def test_unknown_parent_is_explained(self):
        agent = self.agent(reply("", ("create_task", {"title": "A step", "parent": "no such task anywhere"})), reply("Could not."))
        await agent.turn(None, "add it")
        self.assertIn("no open task", self.model.tool_results()[0].lower())

    async def test_completing_a_step_by_title(self):
        parent = self.worker.create_task(self.worker.TaskCreate(title="Tool subtask: plan a trip"))
        self.worker.create_task(self.worker.TaskCreate(title="Tool subtask: book the train", parent_id=parent["id"]))
        agent = self.agent(reply("", ("complete_task", {"title": "book the train"})), reply("Done."))
        await agent.turn(None, "done")
        step = next(item for item in self.worker.state()["tasks"] if item["title"] == "Tool subtask: book the train")
        self.assertEqual(step["status"], "done")
        parent_now = next(item for item in self.worker.state()["tasks"] if item["id"] == parent["id"])
        self.assertEqual(parent_now["status"], "open")
