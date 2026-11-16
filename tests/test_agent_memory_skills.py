import sqlite3
import unittest

import support


class MemoryTests(unittest.TestCase):
    def setUp(self):
        from app import vault
        from app.agent import memory

        self.memory = memory
        self.path = support.temp_path(f"memory-{self.id()}.sqlite3")
        self.connection = sqlite3.connect(self.path)
        vault.setup(self.connection)

    def tearDown(self):
        self.connection.close()

    def test_remember_recall_forget(self):
        fact = self.memory.remember(self.connection, "  Allergic to peanuts  ")
        self.assertEqual(fact["fact"], "Allergic to peanuts")
        self.assertTrue(fact["id"] and fact["created_at"])
        found = self.memory.recall(self.connection, "what are my allergies? peanuts?")
        self.assertEqual([item["id"] for item in found], [fact["id"]])
        self.assertEqual(self.memory.recall(self.connection, "favourite colour"), [])
        self.assertTrue(self.memory.forget(self.connection, fact["id"]))
        self.assertFalse(self.memory.forget(self.connection, fact["id"]))
        self.assertEqual(self.memory.recall(self.connection, "peanuts"), [])

    def test_empty_fact_rejected(self):
        for bad in ("", "   "):
            with self.assertRaises(ValueError):
                self.memory.remember(self.connection, bad)

    def test_duplicate_fact_not_stored_twice(self):
        first = self.memory.remember(self.connection, "Prefers tea over coffee")
        second = self.memory.remember(self.connection, "prefers TEA over coffee ")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(self.memory.all_facts(self.connection)), 1)

    def test_recall_ranks_by_overlap(self):
        self.memory.remember(self.connection, "Sister Priya lives in Pune")
        best = self.memory.remember(self.connection, "Sister Priya's birthday is 3 March")
        self.memory.remember(self.connection, "Dentist appointment every six months")
        found = self.memory.recall(self.connection, "When is my sister's birthday?")
        self.assertEqual(found[0]["id"], best["id"])
        self.assertEqual(len(found), 2)
        self.assertEqual(len(self.memory.recall(self.connection, "sister", limit=1)), 1)

    def test_digest_respects_limit(self):
        for number in range(40):
            self.memory.remember(self.connection, f"Fact number {number} about the owner's routine")
        digest = self.memory.digest(self.connection, max_chars=300)
        self.assertLessEqual(len(digest), 300)
        self.assertIn("Fact number 39", digest)
        self.assertNotIn("Fact number 0 ", digest)
        self.assertEqual(self.memory.digest(sqlite3.connect(":memory:") if False else self._empty()), "")

    def _empty(self):
        from app import vault

        connection = sqlite3.connect(":memory:")
        vault.setup(connection)
        return connection

    def test_memory_not_plaintext_in_database(self):
        self.memory.remember(self.connection, "SECRET-MARKER-7731 is the gate code")
        self.connection.commit()
        self.connection.close()
        self.assertNotIn(b"SECRET-MARKER-7731", self.path.read_bytes())
        self.connection = sqlite3.connect(self.path)


class SkillTests(unittest.TestCase):
    def setUp(self):
        from app.agent import skills

        self.skills = skills
        self.folder = skills.directory()
        for old in self.folder.glob("*.md"):
            old.unlink()

    def write(self, filename, text):
        (self.folder / filename).write_text(text, encoding="utf-8")

    def test_skill_index_and_load(self):
        self.write("morning-brief.md", "---\nname: morning-brief\ndescription: How to give the morning briefing\n---\n\n1. Check tasks.\n2. Check weather.\n")
        self.write("weekly-review.md", "---\nname: weekly-review\ndescription: Weekly review steps\n---\nBody")
        self.assertEqual(self.skills.index(), [
            {"name": "morning-brief", "description": "How to give the morning briefing"},
            {"name": "weekly-review", "description": "Weekly review steps"},
        ])
        self.assertEqual(self.skills.load("morning-brief"), "1. Check tasks.\n2. Check weather.")

    def test_skill_traversal_refused(self):
        self.write("ok.md", "---\nname: ok\ndescription: fine\n---\nBody")
        for bad in ("../ok", "..\\ok", "ok.md", "/etc/passwd", "OK", "", "a" * 80, "ok/../ok"):
            with self.assertRaises(self.skills.SkillNotFound, msg=bad):
                self.skills.load(bad)
        with self.assertRaises(self.skills.SkillNotFound):
            self.skills.load("missing")

    def test_malformed_skill_file_skipped(self):
        self.write("good.md", "---\nname: good\ndescription: fine\n---\nBody")
        self.write("no-front-matter.md", "Just text")
        self.write("wrong-name.md", "---\nname: other\ndescription: name does not match the file\n---\nBody")
        self.write("no-description.md", "---\nname: no-description\n---\nBody")
        self.write("Bad Name.md", "---\nname: Bad Name\ndescription: x\n---\nBody")
        self.assertEqual([item["name"] for item in self.skills.index()], ["good"])
        with self.assertRaises(self.skills.SkillNotFound):
            self.skills.load("wrong-name")

    def test_save_skill_roundtrip(self):
        self.skills.save("stand-up", "Remind the owner to stand", "Say it kindly.")
        self.assertEqual(self.skills.load("stand-up"), "Say it kindly.")
        with self.assertRaises(ValueError):
            self.skills.save("../x", "d", "b")
        with self.assertRaises(ValueError):
            self.skills.save("x", "line one\nline two", "b")


if __name__ == "__main__":
    unittest.main()
