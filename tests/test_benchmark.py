import sqlite3
import unittest
from unittest.mock import patch

import httpx

import support


def ollama_reply(content="", tool_calls=None, eval_count=20):
    message = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    return {"model": "m", "message": message, "eval_count": eval_count, "eval_duration": 500_000_000}


class LlmTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app import egress, llm

        self.llm = llm
        self.egress = egress

    def serve(self, handler):
        real = self.egress.client
        return patch.object(self.egress, "client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))

    async def test_chat_parses_tool_calls_and_string_arguments(self):
        calls = [
            {"function": {"name": "create_task", "arguments": {"title": "Buy milk"}}},
            {"function": {"name": "speak", "arguments": '{"text": "done"}'}},
        ]
        seen = {}

        def handler(request):
            seen["body"] = request.content
            return httpx.Response(200, json=ollama_reply("ok", calls, 42))

        with self.serve(handler):
            result = await self.llm.chat([{"role": "user", "content": "hi"}], model="m", tools=[{"type": "function"}])
        self.assertEqual(result.text, "ok")
        self.assertEqual(result.tool_calls, [
            {"name": "create_task", "arguments": {"title": "Buy milk"}},
            {"name": "speak", "arguments": {"text": "done"}},
        ])
        self.assertEqual(result.eval_tokens, 42)
        self.assertEqual(result.model, "m")
        self.assertGreaterEqual(result.seconds, 0)
        self.assertIn(b'"tools"', seen["body"])

    async def test_chat_bad_arguments_become_empty(self):
        calls = [
            {"function": {"name": "a", "arguments": "{not json"}},
            {"function": {"name": "b", "arguments": [1, 2]}},
            {"function": {"name": "c"}},
            {"function": {"arguments": {}}},
            "nonsense",
        ]
        with self.serve(lambda r: httpx.Response(200, json=ollama_reply("", calls))):
            result = await self.llm.chat([{"role": "user", "content": "hi"}], model="m")
        self.assertEqual(result.tool_calls, [
            {"name": "a", "arguments": {}},
            {"name": "b", "arguments": {}},
            {"name": "c", "arguments": {}},
        ])

    async def test_chat_attaches_images_to_last_user_message(self):
        seen = {}

        def handler(request):
            import json

            seen["messages"] = json.loads(request.content)["messages"]
            return httpx.Response(200, json=ollama_reply("a cat"))

        with self.serve(handler):
            await self.llm.chat([{"role": "system", "content": "s"}, {"role": "user", "content": "what?"}], model="m", images=["QUJD"])
        self.assertEqual(seen["messages"][-1]["images"], ["QUJD"])
        self.assertNotIn("images", seen["messages"][0])

    async def test_chat_raises_model_unavailable(self):
        def refuse(request):
            raise httpx.ConnectError("down")

        for handler in (
            refuse,
            lambda r: httpx.Response(500, text="boom"),
            lambda r: httpx.Response(200, text="not json"),
            lambda r: httpx.Response(200, json={"unexpected": True}),
        ):
            with self.serve(handler):
                with self.assertRaises(self.llm.ModelUnavailable):
                    await self.llm.chat([{"role": "user", "content": "hi"}], model="m")


class BenchmarkTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app import benchmark, llm, metrics

        self.benchmark = benchmark
        self.llm = llm
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        metrics.setup(self.connection)
        benchmark.setup(self.connection)

    def result(self, text="", tool_calls=None):
        return self.llm.ChatResult(text=text, tool_calls=tool_calls or [], eval_tokens=10, seconds=0.5, model="m")

    def test_check_contains_regex_tool(self):
        check = self.benchmark.check
        self.assertTrue(check("contains", "paris", self.result("The capital is Paris.")))
        self.assertFalse(check("contains", "berlin", self.result("The capital is Paris.")))
        self.assertTrue(check("regex", r"\b42\b", self.result("It is 42.")))
        self.assertFalse(check("regex", r"\b42\b", self.result("It is 142.")))
        self.assertTrue(check("tool", "create_task", self.result(tool_calls=[{"name": "create_task", "arguments": {}}])))
        self.assertFalse(check("tool", "create_task", self.result("I created the task.")))
        self.assertFalse(check("unknown", "x", self.result("x")))

    def test_check_tool_with_arguments(self):
        calls = [{"name": "play_music", "arguments": {"action": "Pause", "extra": 1}}]
        check = self.benchmark.check
        self.assertTrue(check("tool", 'play_music:{"action": "pause"}', self.result(tool_calls=calls)))
        self.assertFalse(check("tool", 'play_music:{"action": "skip"}', self.result(tool_calls=calls)))
        self.assertFalse(check("tool", 'play_music:{"mood": "calm"}', self.result(tool_calls=calls)))
        self.assertFalse(check("tool", "play_music:{broken", self.result(tool_calls=calls)))

    def test_add_task_rejects_bad_kind_and_bad_regex(self):
        add = self.benchmark.add_task
        with self.assertRaises(ValueError):
            add(self.connection, "q", "vibes", "x")
        with self.assertRaises(ValueError):
            add(self.connection, "q", "regex", "(unclosed")
        with self.assertRaises(ValueError):
            add(self.connection, "q", "tool", 'name:{broken')
        with self.assertRaises(ValueError):
            add(self.connection, "  ", "contains", "x")
        task = add(self.connection, "Capital of France?", "contains", "Paris")
        self.assertEqual(task["approved_for_cloud"], 0)
        self.assertEqual(len(self.benchmark.tasks(self.connection)), 1)

    async def test_run_scores_and_survives_failing_model(self):
        add = self.benchmark.add_task
        add(self.connection, "Capital of France?", "contains", "Paris")
        add(self.connection, "Capital of Japan?", "contains", "Tokyo")
        add(self.connection, "explode", "contains", "x")

        async def ask(messages, **kwargs):
            prompt = messages[-1]["content"]
            if "France" in prompt:
                return self.result("Paris")
            if "explode" in prompt:
                raise self.llm.ModelUnavailable("down")
            return self.result("Kyoto")

        summary = await self.benchmark.run(self.connection, "m", ask=ask)
        self.assertEqual((summary["tasks"], summary["passed"]), (3, 1))
        self.assertEqual(summary["model"], "m")
        self.assertAlmostEqual(summary["seconds"], 1.0)
        self.assertAlmostEqual(summary["passed_per_gpu_minute"], 60.0)
        rows = self.connection.execute("SELECT passed FROM bench_results ORDER BY id").fetchall()
        self.assertEqual([row["passed"] for row in rows], [1, 0, 0])
        latest = self.benchmark.summary(self.connection)
        self.assertEqual(latest[0]["passed"], 1)
        self.assertEqual(latest[0]["tasks"], 3)

    async def test_run_with_no_tasks(self):
        summary = await self.benchmark.run(self.connection, "m", ask=None)
        self.assertEqual((summary["tasks"], summary["passed"], summary["passed_per_gpu_minute"]), (0, 0, 0.0))

    def test_bench_endpoints(self):
        client = support.client()
        bad = client.post("/bench/tasks", headers=support.HEADERS, json={"prompt": "q", "check_kind": "regex", "check_value": "("})
        self.assertEqual(bad.status_code, 422)
        made = client.post("/bench/tasks", headers=support.HEADERS, json={"prompt": "Capital of France?", "check_kind": "contains", "check_value": "Paris"})
        self.assertEqual(made.status_code, 200)
        listed = client.get("/bench/tasks", headers=support.HEADERS).json()
        self.assertTrue(any(item["id"] == made.json()["id"] for item in listed))
        self.assertEqual(client.get("/bench/summary", headers=support.HEADERS).status_code, 200)


if __name__ == "__main__":
    unittest.main()
