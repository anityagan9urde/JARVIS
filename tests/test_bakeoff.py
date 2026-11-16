import importlib.util
import json
import unittest

import support

spec = importlib.util.spec_from_file_location("bakeoff", support.ROOT / "scripts" / "bakeoff.py")
bakeoff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bakeoff)


def call(name, **arguments):
    return {"name": name, "arguments": arguments}


class BakeoffTests(unittest.TestCase):
    def test_score_exact(self):
        case = {"expect": {"tool": "play_music", "args": {"action": "pause"}}}
        self.assertTrue(bakeoff.score(case, [call("play_music", action="pause")]))

    def test_score_wrong_tool(self):
        case = {"expect": {"tool": "play_music"}}
        self.assertFalse(bakeoff.score(case, [call("speak", text="paused")]))
        self.assertFalse(bakeoff.score(case, []))

    def test_score_no_tool_expected(self):
        case = {"expect": {"tool": None}}
        self.assertTrue(bakeoff.score(case, []))
        self.assertFalse(bakeoff.score(case, [call("speak", text="hello")]))

    def test_score_argument_subset_case_insensitive(self):
        case = {"expect": {"tool": "move_camera", "args": {"direction": "left"}}}
        self.assertTrue(bakeoff.score(case, [call("move_camera", direction=" LEFT ", speed=2)]))
        self.assertFalse(bakeoff.score(case, [call("move_camera", direction="right")]))
        self.assertFalse(bakeoff.score(case, [call("move_camera")]))
        numeric = {"expect": {"tool": "create_task", "args": {"priority": 1}}}
        self.assertTrue(bakeoff.score(numeric, [call("create_task", priority="1")]))
        boolean = {"expect": {"tool": "set_alarm_mode", "args": {"enabled": True}}}
        self.assertTrue(bakeoff.score(boolean, [call("set_alarm_mode", enabled="true")]))
        self.assertFalse(bakeoff.score(boolean, [call("set_alarm_mode", enabled=False)]))

    def test_score_args_contain(self):
        case = {"expect": {"tool": "create_task", "args_contain": {"title": "milk"}}}
        self.assertTrue(bakeoff.score(case, [call("create_task", title="Buy Milk tomorrow")]))
        self.assertFalse(bakeoff.score(case, [call("create_task", title="Buy bread")]))

    def test_score_also_requires_second_tool(self):
        case = {"expect": {"tool": "create_task", "also": ["speak"]}}
        self.assertTrue(bakeoff.score(case, [call("speak", text="ok"), call("create_task", title="x")]))
        self.assertFalse(bakeoff.score(case, [call("create_task", title="x")]))

    def test_score_count_requires_that_many_calls(self):
        case = {"expect": {"tool": "create_task", "count": 2}}
        self.assertTrue(bakeoff.score(case, [call("create_task", title="a"), call("create_task", title="b")]))
        self.assertFalse(bakeoff.score(case, [call("create_task", title="a and b")]))

    def test_score_malformed_calls_fail(self):
        case = {"expect": {"tool": "speak"}}
        for calls in (None, "speak", [None], [{"name": "speak"}], [{"arguments": {}}], [{"name": "speak", "arguments": "text"}]):
            self.assertFalse(bakeoff.score(case, calls), calls)

    def test_converse_feeds_results_back_until_the_model_stops(self):
        def reply(*names):
            calls = [{"function": {"name": name, "arguments": {}}} for name in names]
            return {"message": {"content": "" if names else "done", "tool_calls": calls}, "eval_count": 5, "eval_duration": 1_000_000_000}

        script = [reply("play_music"), reply("move_camera", "get_weather"), reply()]
        seen = []

        def ask(history):
            seen.append(len(history))
            return script[len(seen) - 1]

        calls, text, tokens, seconds = bakeoff.converse(ask)
        self.assertEqual([item["name"] for item in calls], ["play_music", "move_camera", "get_weather"])
        self.assertEqual(text, "done")
        self.assertEqual((tokens, seconds), (15, 3.0))
        self.assertEqual(seen, [0, 2, 5])

    def test_converse_stops_a_model_that_never_stops(self):
        turns = []

        def ask(history):
            turns.append(1)
            return {"message": {"content": "", "tool_calls": [{"function": {"name": "speak", "arguments": {}}}]}}

        calls, _, _, _ = bakeoff.converse(ask)
        self.assertEqual(len(turns), bakeoff.MAX_TURNS)
        self.assertEqual(len(calls), bakeoff.MAX_TURNS)

    def test_cases_file_is_valid(self):
        data = json.loads((support.ROOT / "backend" / "bakeoff_cases.json").read_text(encoding="utf-8"))
        names = {tool["function"]["name"] for tool in data["tools"]}
        ids = [case["id"] for case in data["cases"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 24)
        self.assertGreaterEqual(sum(1 for case in data["cases"] if case["expect"]["tool"] is None), 4)
        for case in data["cases"]:
            expected = case["expect"]
            for name in [expected["tool"], *expected.get("also", [])]:
                if name is not None:
                    self.assertIn(name, names, case["id"])
            if expected["tool"] is not None:
                schema = next(tool for tool in data["tools"] if tool["function"]["name"] == expected["tool"])
                properties = schema["function"]["parameters"]["properties"]
                for argument in {**expected.get("args", {}), **expected.get("args_contain", {})}:
                    self.assertIn(argument, properties, case["id"])

    def test_report_handles_a_model_that_failed_to_run(self):
        results = [
            {"model": "good", "error": None, "passed": 2, "total": 3, "tokens_per_second": 40.0, "load_seconds": 3.0,
             "vram_mb": 7400, "gpu_percent": 100, "mean_seconds": 0.8, "failed": ["case-3"]},
            {"model": "missing", "error": "model not found"},
        ]
        text = bakeoff.report(results, "2026-11-16")
        self.assertIn("good", text)
        self.assertIn("model not found", text)
        self.assertIn("case-3", text)


if __name__ == "__main__":
    unittest.main()
