import json
import sqlite3
import unittest

import support


class HookTests(unittest.TestCase):
    def setUp(self):
        from app.agent import hooks

        self.hooks = hooks
        self.file = hooks.path()
        if self.file.exists():
            self.file.unlink()

    def tearDown(self):
        if self.file.exists():
            self.file.unlink()

    def write(self, value):
        self.file.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")

    def test_no_file_allows(self):
        rules = self.hooks.load()
        self.assertIsNone(rules.error)
        self.assertEqual(rules.decide("create_task")[0], "allow")

    def test_first_match_wins_with_globs(self):
        self.write([
            {"tool": "delete_*", "action": "deny", "reason": "No deleting"},
            {"tool": "create_task", "action": "review", "reason": "Ask me first"},
            {"tool": "*", "action": "allow"},
            {"tool": "create_task", "action": "deny", "reason": "never reached"},
        ])
        rules = self.hooks.load()
        self.assertIsNone(rules.error)
        self.assertEqual(rules.decide("delete_task"), ("deny", "No deleting"))
        self.assertEqual(rules.decide("create_task"), ("review", "Ask me first"))
        self.assertEqual(rules.decide("recall")[0], "allow")

    def test_malformed_file_forces_review(self):
        for bad in ("{not json", '{"tool": "x"}', "[1, 2]", '[{"tool": 5, "action": "deny"}]', '[{"action": "deny"}]'):
            self.write(bad)
            rules = self.hooks.load()
            self.assertTrue(rules.error, bad)
            decision, reason = rules.decide("create_task")
            self.assertEqual(decision, "review", bad)
            self.assertIn("hooks", reason.lower())

    def test_unknown_action_is_malformed(self):
        self.write([{"tool": "*", "action": "obliterate"}])
        rules = self.hooks.load()
        self.assertTrue(rules.error)
        self.assertEqual(rules.decide("anything")[0], "review")


class TranscriptTests(unittest.TestCase):
    def setUp(self):
        from app.agent import transcript

        self.transcript = transcript
        self.path = support.temp_path(f"transcript-{self.id()}.sqlite3")
        self.connection = sqlite3.connect(self.path)
        transcript.setup(self.connection)

    def tearDown(self):
        self.connection.close()

    def test_transcript_roundtrip_and_after(self):
        session = self.transcript.start(self.connection)
        first = self.transcript.append(self.connection, session, "user", {"text": "hello"})
        second = self.transcript.append(self.connection, session, "tool", {"name": "recall", "arguments": {"query": "x"}, "seconds": 0.2})
        other = self.transcript.start(self.connection)
        self.transcript.append(self.connection, other, "user", {"text": "elsewhere"})
        events = self.transcript.events(self.connection, session)
        self.assertEqual([(event["id"], event["kind"]) for event in events], [(first, "user"), (second, "tool")])
        self.assertEqual(events[0]["payload"], {"text": "hello"})
        self.assertTrue(events[0]["created_at"])
        self.assertEqual([event["id"] for event in self.transcript.events(self.connection, session, after=first)], [second])
        self.assertEqual(self.transcript.events(self.connection, "no-such-session"), [])

    def test_append_to_unknown_session_rejected(self):
        with self.assertRaises(ValueError):
            self.transcript.append(self.connection, "nope", "user", {})

    def test_transcript_payload_not_plaintext(self):
        session = self.transcript.start(self.connection)
        self.transcript.append(self.connection, session, "user", {"text": "PRIVATE-MARKER-5512"})
        self.connection.commit()
        self.connection.close()
        self.assertNotIn(b"PRIVATE-MARKER-5512", self.path.read_bytes())
        self.connection = sqlite3.connect(self.path)

    def test_sessions_listed_newest_first(self):
        first = self.transcript.start(self.connection)
        helper = self.transcript.start(self.connection, parent_id=first, kind="helper")
        third = self.transcript.start(self.connection)
        listed = self.transcript.sessions(self.connection)
        self.assertEqual([item["id"] for item in listed], [third, helper, first])
        self.assertEqual(listed[1]["parent_id"], first)
        self.assertEqual(listed[1]["kind"], "helper")
        self.assertEqual(len(self.transcript.sessions(self.connection, limit=1)), 1)


if __name__ == "__main__":
    unittest.main()
