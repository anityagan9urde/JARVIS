import base64
import hashlib
import re
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import support  # noqa: F401  (puts the worker on the path)

from app import egress
from app.room import onvif, tapo

USER, PASSWORD = "jarvis", "Calm2026river"
PROFILE = "profile_1"


class FakeCamera(BaseHTTPRequestHandler):
    """Answers like a Tapo C200's ONVIF service, and checks the WS-Security digest on every call."""

    calls: list = []
    position = [0.0, 0.0]
    status_supported = True

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        nonce = base64.b64decode(re.search(r"<Nonce[^>]*>([^<]+)<", body).group(1))
        created = re.search(r"<Created[^>]*>([^<]+)<", body).group(1)
        digest = re.search(r"<Password[^>]*>([^<]+)<", body).group(1)
        expected = base64.b64encode(hashlib.sha1(nonce + created.encode() + PASSWORD.encode()).digest()).decode()
        user = re.search(r"<Username>([^<]+)<", body).group(1)
        if digest != expected or user != USER:
            return self.reply(400, "<s:Fault><s:Reason><s:Text>Sender not authorized</s:Text></s:Reason></s:Fault>")
        action = re.search(r"<s:Body>\s*<(?:\w+:)?(\w+)", body).group(1)
        FakeCamera.calls.append((action, body))
        if action == "GetProfiles":
            return self.reply(200, f'<trt:GetProfilesResponse><trt:Profiles token="{PROFILE}"><tt:Name>mainStream</tt:Name></trt:Profiles></trt:GetProfilesResponse>')
        if action == "GetStatus":
            if not FakeCamera.status_supported:
                return self.reply(500, "<s:Fault><s:Reason><s:Text>Action not supported</s:Text></s:Reason></s:Fault>")
            x, y = FakeCamera.position
            return self.reply(200, f'<tptz:GetStatusResponse><tptz:PTZStatus><tt:Position><tt:PanTilt x="{x}" y="{y}"/></tt:Position></tptz:PTZStatus></tptz:GetStatusResponse>')
        if action == "RelativeMove":
            dx = float(re.search(r'PanTilt x="([-0-9.]+)"', body).group(1))
            dy = float(re.search(r'y="([-0-9.]+)"', body).group(1))
            # Like the real C200: a move smaller than its step on any moving axis, or no move at all, is refused.
            if (dx == 0 and dy == 0) or (0 < abs(dx) < 0.012) or (0 < abs(dy) < 0.012):
                return self.reply(400, "<s:Fault><s:Code><s:Value>s:Sender</s:Value><s:Subcode><s:Value>ter:InvalidArgVal</s:Value></s:Subcode></s:Code><s:Reason><s:Text></s:Text></s:Reason></s:Fault>")
            FakeCamera.position = [FakeCamera.position[0] + dx, FakeCamera.position[1] + dy]
        return self.reply(200, f"<tptz:{action}Response/>")

    def reply(self, code, inner):
        envelope = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
                    'xmlns:trt="http://www.onvif.org/ver10/media/wsdl" xmlns:tt="http://www.onvif.org/ver10/schema" '
                    f'xmlns:tptz="http://www.onvif.org/ver20/ptz/wsdl"><s:Body>{inner}</s:Body></s:Envelope>').encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/soap+xml")
        self.send_header("Content-Length", str(len(envelope)))
        self.end_headers()
        self.wfile.write(envelope)


class OnvifTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeCamera)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        FakeCamera.calls = []
        FakeCamera.position = [0.0, 0.0]
        FakeCamera.status_supported = True
        self.camera = onvif.Camera("127.0.0.1", USER, PASSWORD, port=self.port, locked=False)

    def test_finds_the_profile_with_a_valid_digest(self):
        self.assertEqual(self.camera.profile(), PROFILE)

    def test_a_wrong_password_is_a_clear_error(self):
        wrong = onvif.Camera("127.0.0.1", USER, "nope", port=self.port, locked=False)
        with self.assertRaises(onvif.CameraError) as caught:
            wrong.profile()
        self.assertIn("password", str(caught.exception).lower())

    def test_move_sends_continuous_move_then_stop(self):
        self.camera.move(0.4, -0.2, seconds=0.05)
        actions = [action for action, _ in FakeCamera.calls]
        self.assertEqual(actions[-2:], ["ContinuousMove", "Stop"])
        body = FakeCamera.calls[-2][1]
        self.assertIn('x="0.4"', body)
        self.assertIn('y="-0.2"', body)

    def test_speeds_are_clamped(self):
        self.camera.move(5, -9, seconds=0.01)
        body = next(body for action, body in FakeCamera.calls if action == "ContinuousMove")
        self.assertIn('x="1.0"', body)
        self.assertIn('y="-1.0"', body)

    def test_position_and_going_back_to_it(self):
        self.camera.relative(0.3, 0.1)
        saved = self.camera.position()
        self.camera.relative(-0.5, -0.2)
        self.camera.go_to(saved)
        self.assertAlmostEqual(FakeCamera.position[0], 0.3, places=3)
        self.assertAlmostEqual(FakeCamera.position[1], 0.1, places=3)

    def test_moves_smaller_than_the_step_are_not_sent(self):
        self.camera.relative(0.004, 0.0)
        self.camera.relative(0.0, 0.0)
        self.assertNotIn("RelativeMove", [action for action, _ in FakeCamera.calls])

    def test_a_tiny_axis_is_dropped_from_a_real_move(self):
        self.camera.relative(0.3, 0.003)
        self.assertAlmostEqual(FakeCamera.position[0], 0.3, places=3)
        self.assertEqual(FakeCamera.position[1], 0.0)

    def test_already_there_means_no_move(self):
        FakeCamera.position = [0.2, 0.1]
        self.camera.go_to((0.205, 0.1))
        self.assertNotIn("RelativeMove", [action for action, _ in FakeCamera.calls])

    def test_a_rejected_argument_is_not_called_a_password_problem(self):
        with self.assertRaises(onvif.CameraError) as caught:
            self.camera.call(f'<RelativeMove xmlns="{onvif.PTZ}"><ProfileToken>{PROFILE}</ProfileToken><Translation>'
                             f'<PanTilt x="0.005" y="0" xmlns="{onvif.SCHEMA}"/></Translation></RelativeMove>')
        self.assertNotIn("password", str(caught.exception).lower())
        self.assertIn("invalid", str(caught.exception).lower())

    def test_no_position_support_is_reported(self):
        FakeCamera.status_supported = False
        self.assertIsNone(self.camera.position())


class LockTests(unittest.TestCase):
    """A camera fixed in place, such as the entrance camera: nothing that would turn it ever reaches it."""

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeCamera)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        FakeCamera.calls = []
        FakeCamera.position = [0.0, 0.0]
        FakeCamera.status_supported = True

    def test_a_camera_is_locked_unless_told_otherwise(self):
        self.assertTrue(onvif.Camera("127.0.0.1", USER, PASSWORD, port=self.port).locked)

    def test_a_locked_camera_sends_no_move_at_all(self):
        camera = onvif.Camera("127.0.0.1", USER, PASSWORD, port=self.port)
        for attempt in (lambda: camera.move(0.4, 0.3, 0.05), lambda: camera.relative(0.3, 0.1), lambda: camera.go_to((0.5, 0.5))):
            with self.assertRaises(onvif.CameraLocked):
                attempt()
        self.assertEqual(FakeCamera.position, [0.0, 0.0])
        sent = [action for action, _ in FakeCamera.calls]
        for action in ("ContinuousMove", "RelativeMove", "AbsoluteMove", "Stop"):
            self.assertNotIn(action, sent)

    def test_a_locked_camera_can_still_be_checked(self):
        camera = onvif.Camera("127.0.0.1", USER, PASSWORD, port=self.port)
        self.assertEqual(camera.profile(), PROFILE)
        self.assertEqual(camera.position(), (0.0, 0.0))


class SafetyTests(unittest.TestCase):
    def test_only_local_addresses(self):
        for host in ("192.168.1.13", "10.0.0.4", "172.16.2.9", "127.0.0.1"):
            self.assertEqual(tapo.check_host(host), host)
        for host in ("8.8.8.8", "example.com", "192.168.1.13:554", "", "fe80::1"):
            with self.assertRaises(ValueError, msg=host):
                tapo.check_host(host)

    def test_stream_address_quotes_the_password_and_logs_redact_it(self):
        url = tapo.stream_url("192.168.1.13", "jarvis", "p@ss:word/1", quality="low")
        self.assertEqual(url, "rtsp://jarvis:p%40ss%3Aword%2F1@192.168.1.13:554/stream2")
        self.assertNotIn("p%40ss", tapo.redact(url))
        self.assertIn("192.168.1.13", tapo.redact(url))
        self.assertTrue(tapo.stream_url("192.168.1.13", "a", "b", quality="high").endswith("/stream1"))

    def test_password_warning_for_characters_the_camera_mishandles(self):
        self.assertIsNone(tapo.password_warning("Calm2026river"))
        self.assertIn("letters and numbers", tapo.password_warning("p@ss!word"))

    def test_the_sync_client_obeys_the_allowlist(self):
        with egress.sync_client() as client:
            with self.assertRaises(egress.EgressBlocked):
                client.get("http://203.0.113.9/")


class DiscoveryTests(unittest.TestCase):
    def test_a_tapo_certificate_marks_a_camera(self):
        found = tapo.find_cameras(["192.168.1.2", "192.168.1.13"], probe=lambda ip: "CN=TPRI-DEVICE,O=TPRI" if ip.endswith(".13") else None,
                                   ports=lambda ip: set())  # never the real network in a test
        self.assertEqual(found, [{"host": "192.168.1.13", "ready": False}])

    def test_open_video_and_control_ports_mean_ready(self):
        found = tapo.find_cameras(["192.168.1.13"], probe=lambda ip: "CN=TPRI-DEVICE", ports=lambda ip: {554, 2020})
        self.assertEqual(found, [{"host": "192.168.1.13", "ready": True}])
