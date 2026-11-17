import unittest

import support  # noqa: F401  (sets up paths and environment)


def make(name="move", tier="act", parameters=None):
    from app.agent.tools import Tool

    async def handler(**arguments):
        return arguments

    return Tool(
        name=name,
        description="Test tool",
        parameters=parameters or {
            "type": "object",
            "properties": {
                "direction": {"type": "string", "enum": ["left", "right", "home"]},
                "steps": {"type": "integer"},
                "fast": {"type": "boolean"},
                "note": {"type": "string"},
                "ratio": {"type": "number"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["direction"],
        },
        tier=tier,
        handler=handler,
    )


class RegistryTests(unittest.TestCase):
    def setUp(self):
        from app.agent import tools

        self.tools = tools

    def test_schema_export_filters_by_tier_and_name(self):
        registry = self.tools.Registry()
        registry.add(make("look", "read"))
        registry.add(make("move", "act"))
        registry.add(make("wipe", "review"))
        registry.add(make("speak", "client"))
        self.assertEqual(registry.names(), ["look", "move", "speak", "wipe"])
        everything = registry.schemas()
        self.assertEqual([item["function"]["name"] for item in everything], ["look", "move", "speak", "wipe"])
        self.assertEqual(everything[0]["type"], "function")
        self.assertIn("parameters", everything[0]["function"])
        self.assertEqual([i["function"]["name"] for i in registry.schemas(tiers={"read"})], ["look"])
        self.assertEqual([i["function"]["name"] for i in registry.schemas(names={"move", "wipe", "nope"})], ["move", "wipe"])
        self.assertEqual([i["function"]["name"] for i in registry.schemas(tiers={"read", "act"}, names={"move", "wipe"})], ["move"])
        self.assertIsNone(registry.get("nope"))
        self.assertEqual(registry.get("wipe").tier, "review")

    def test_duplicate_or_bad_tier_rejected(self):
        registry = self.tools.Registry()
        registry.add(make("move"))
        with self.assertRaises(ValueError):
            registry.add(make("move"))
        with self.assertRaises(ValueError):
            make("x", tier="godmode")
        with self.assertRaises(ValueError):
            make("Bad Name")
        with self.assertRaises(ValueError):
            make("x", parameters={"type": "array"})

    def test_coerces_integer_boolean_string(self):
        validate = self.tools.validate
        clean, errors = validate(make(), {"direction": "left", "steps": "3", "fast": "true", "note": 42, "ratio": "0.5"})
        self.assertEqual(errors, [])
        self.assertEqual(clean, {"direction": "left", "steps": 3, "fast": True, "note": "42", "ratio": 0.5})
        clean, errors = validate(make(), {"direction": "left", "steps": 4.0, "fast": "No", "ratio": 2})
        self.assertEqual((clean["steps"], clean["fast"], clean["ratio"]), (4, False, 2))
        self.assertEqual(errors, [])
        clean, errors = validate(make(), {"direction": "left", "tags": "one"})
        self.assertEqual(clean["tags"], ["one"])
        clean, errors = validate(make(), {"direction": "left", "tags": ["a", 2]})
        self.assertEqual((clean["tags"], errors), (["a", "2"], []))

    def test_enum_case_and_whitespace_repaired(self):
        clean, errors = self.tools.validate(make(), {"direction": "  LEFT "})
        self.assertEqual((clean, errors), ({"direction": "left"}, []))

    def test_unknown_keys_dropped(self):
        clean, errors = self.tools.validate(make(), {"direction": "home", "speed": 9, "": 1})
        self.assertEqual((clean, errors), ({"direction": "home"}, []))

    def test_missing_required_reported(self):
        clean, errors = self.tools.validate(make(), {"steps": 2})
        self.assertEqual(clean, {"steps": 2})
        self.assertEqual(len(errors), 1)
        self.assertIn("direction", errors[0])
        _, errors = self.tools.validate(make(), {"direction": "   "})
        self.assertTrue(errors)
        _, errors = self.tools.validate(make(), {"direction": None})
        self.assertTrue(errors)

    def test_unrepairable_value_reported(self):
        _, errors = self.tools.validate(make(), {"direction": "sideways"})
        self.assertIn("left", errors[0])
        _, errors = self.tools.validate(make(), {"direction": "left", "steps": "many"})
        self.assertIn("steps", errors[0])
        _, errors = self.tools.validate(make(), {"direction": "left", "steps": 2.5})
        self.assertIn("steps", errors[0])
        _, errors = self.tools.validate(make(), {"direction": "left", "fast": "perhaps"})
        self.assertIn("fast", errors[0])
        _, errors = self.tools.validate(make(), {"direction": "left", "steps": True})
        self.assertIn("steps", errors[0])
        _, errors = self.tools.validate(make(), {"direction": {"nested": 1}})
        self.assertTrue(errors)

    def test_non_dict_arguments_reported(self):
        for bad in (None, "left", ["left"], 3):
            clean, errors = self.tools.validate(make(), bad)
            self.assertEqual(clean, {})
            self.assertTrue(errors, bad)

    def test_tool_without_parameters(self):
        from app.agent.tools import Tool

        tool = Tool(name="ping", description="x", parameters={"type": "object", "properties": {}}, tier="read", handler=None)
        self.assertEqual(self.tools.validate(tool, {"anything": 1}), ({}, []))


if __name__ == "__main__":
    unittest.main()
