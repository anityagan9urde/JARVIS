import unittest
from unittest.mock import patch

import support
from agent_support import Script, reply


class FakeHead:
    """Stands in for the ONVIF camera: records moves and tracks where it points."""

    def __init__(self, host, username, password, **kwargs):
        self.host, self.username, self.password = host, username, password
        self.moves = []
        self.at = [0.0, 0.0]

    def profile(self):
        if self.password != "Calm2026river":
            from app.room.onvif import CameraError

            raise CameraError("The camera refused the Camera Account name or password.")
        return "profile_1"

    def move(self, pan, tilt, seconds):
        self.moves.append((pan, tilt, seconds))
        self.at = [self.at[0] + pan * seconds, self.at[1] + tilt * seconds]

    def position(self):
        return tuple(self.at)

    def go_to(self, target):
        self.at = list(target)


class RoomApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        cls.client = support.client()

    def setUp(self):
        self.room = self.worker.room
        self.room.camera_factory = FakeHead
        self.room.reset_for_tests()

    def get(self, path):
        return self.client.get(path, headers=support.HEADERS)

    def post(self, path, body=None):
        return self.client.post(path, headers=support.HEADERS, json=body or {})

    def connect_camera(self):
        answer = self.post("/room/settings", {"host": "192.168.1.13", "username": "jarvis", "password": "Calm2026river"})
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def test_starts_unconfigured_and_never_shows_the_password(self):
        status = self.get("/room").json()
        self.assertFalse(status["configured"])
        state = self.connect_camera()
        self.assertTrue(state["configured"])
        self.assertTrue(state["has_password"])
        self.assertNotIn("Calm2026river", str(state))
        self.assertNotIn("Calm2026river", self.get("/room").text)

    def test_only_a_local_address_is_accepted(self):
        answer = self.post("/room/settings", {"host": "8.8.8.8", "username": "a", "password": "b"})
        self.assertEqual(answer.status_code, 422)
        self.assertIn("local", answer.json()["detail"].lower())

    def test_a_password_with_symbols_gets_a_warning(self):
        state = self.post("/room/settings", {"host": "192.168.1.13", "username": "jarvis", "password": "p@ss!"}).json()
        self.assertIn("letters and numbers", state["password_warning"])

    def test_checking_the_connection(self):
        self.connect_camera()
        self.assertTrue(self.post("/room/test").json()["ok"])
        self.post("/room/settings", {"password": "wrong"})
        result = self.post("/room/test").json()
        self.assertFalse(result["ok"])
        self.assertIn("password", result["detail"].lower())

    def test_moving_needs_a_camera(self):
        self.assertEqual(self.post("/room/move", {"pan": 0.3, "tilt": 0, "seconds": 0.2}).status_code, 409)

    def test_moves_gestures_and_the_motor_budget(self):
        self.connect_camera()
        self.assertEqual(self.post("/room/move", {"pan": 0.3, "tilt": 0, "seconds": 0.2}).status_code, 200)
        self.assertEqual(self.post("/room/move", {"pan": 3, "tilt": 0, "seconds": 0.2}).status_code, 422)
        self.assertEqual(self.post("/room/gesture", {"feeling": "yes"}).status_code, 200)
        self.assertEqual(self.post("/room/gesture", {"feeling": "no"}).status_code, 429)  # too soon after the last one
        self.assertEqual(self.post("/room/gesture", {"feeling": "dance"}).status_code, 422)

    def test_saved_views(self):
        self.connect_camera()
        self.room.camera().at = [0.4, -0.1]
        self.assertEqual(self.post("/room/views/window").status_code, 200)
        self.room.camera().at = [0.0, 0.0]
        self.assertEqual(self.post("/room/views/desk").status_code, 200)
        self.assertEqual(self.post("/room/views/window/go").status_code, 200)
        self.assertEqual(self.room.camera().at, [0.4, -0.1])
        self.assertEqual(sorted(self.get("/room").json()["views"]), ["desk", "window"])
        self.assertEqual(self.post("/room/views/attic/go").status_code, 404)
        self.assertEqual(self.post("/room/views/" + "x" * 40).status_code, 422)

    def test_search_reports_cameras(self):
        with patch("app.room.tapo.search", lambda: [{"host": "192.168.1.13", "ready": False}]):
            found = self.post("/room/search").json()
        self.assertEqual(found["cameras"], [{"host": "192.168.1.13", "ready": False}])

    def test_room_events_reach_the_health_module(self):
        self.worker.health._room_face = False
        for listener in self.worker.room_perception.listeners:
            listener("presence", {"kind": "presence", "face": True, "faces": 1})
        self.assertTrue(self.worker.health._room_face)

    def test_routes_require_the_token(self):
        for method, path in (("GET", "/room"), ("POST", "/room/settings"), ("POST", "/room/move"), ("POST", "/room/gesture"),
                             ("POST", "/room/search"), ("POST", "/room/views/desk")):
            self.assertEqual(self.client.request(method, path).status_code, 401, path)


class RoomToolTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        support.client()

    def setUp(self):
        from app.agent import builtin, loop

        self.registry = builtin.registry(self.worker)
        self.loop = loop
        self.worker.room.camera_factory = FakeHead
        self.worker.room.reset_for_tests()

    async def run_tool(self, name, arguments):
        model = Script(reply("", (name, arguments)), reply("ok"))
        agent = self.loop.Agent(self.registry, self.worker.db_session, ask=model)
        result = await agent.turn(None, "go")
        return model.tool_results()[0], result

    async def test_express_without_a_camera_still_shows_on_screen(self):
        text, result = await self.run_tool("express", {"feeling": "yes"})
        self.assertIn("express", [action["name"] for action in result.client_actions])
        self.assertIn("not set up", text.lower())

    async def test_express_moves_the_head(self):
        self.worker.room.save({"host": "192.168.1.13", "username": "jarvis", "password": "Calm2026river"})
        text, _ = await self.run_tool("express", {"feeling": "greeting"})
        self.assertTrue(self.worker.room.camera().moves)
        self.assertIn("greeting", text.lower())

    async def test_turn_camera_to_a_saved_view(self):
        self.worker.room.save({"host": "192.168.1.13", "username": "jarvis", "password": "Calm2026river"})
        text, _ = await self.run_tool("turn_camera", {"view": "window"})
        self.assertIn("no view called", text.lower())

    async def test_look_at_the_room_when_it_is_off(self):
        text, _ = await self.run_tool("look", {"camera": "room"})
        self.assertIn("room camera", text.lower())

    async def test_steering_by_words(self):
        self.worker.room.save({"host": "192.168.1.13", "username": "jarvis", "password": "Calm2026river"})
        text, _ = await self.run_tool("move_camera", {"direction": "left", "amount": "a little"})
        head = self.worker.room.camera()
        self.assertEqual(len(head.moves), 1)
        self.assertLess(head.moves[0][0], 0)  # left is a negative pan
        self.assertIn("left", text.lower())

    async def test_saving_a_view_and_reading_the_camera_state(self):
        self.worker.room.save({"host": "192.168.1.13", "username": "jarvis", "password": "Calm2026river"})
        self.worker.room.camera().at = [0.2, 0.1]
        text, _ = await self.run_tool("save_camera_view", {"name": "door"})
        self.assertIn("door", text)
        state, _ = await self.run_tool("camera_status", {})
        self.assertIn("door", state)
        self.assertNotIn("Calm2026river", state)

    async def test_watching_the_room_needs_the_camera_set_up(self):
        text, _ = await self.run_tool("watch_room", {"on": True})
        self.assertIn("not set up", text.lower())

    def test_tool_tiers(self):
        self.assertEqual(self.registry.get("move_camera").tier, "act")
        self.assertEqual(self.registry.get("save_camera_view").tier, "act")
        self.assertEqual(self.registry.get("watch_room").tier, "act")
        self.assertEqual(self.registry.get("camera_status").tier, "read")
        self.assertEqual(self.registry.get("express").tier, "act")
        self.assertEqual(self.registry.get("turn_camera").tier, "act")
        self.assertEqual(self.registry.get("room_notes").tier, "read")
        self.assertIn("room", self.registry.get("look").parameters["properties"]["camera"]["enum"])
        self.assertIn("room", self.registry.get("show").parameters["properties"]["view"]["enum"])
