import base64
import io
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import support


class FakeWhisper:
    attempts = []

    def __init__(self, model_path, device, compute_type):
        FakeWhisper.attempts.append((model_path, device, compute_type))
        if device == "cuda" and FakeWhisper.cuda_broken:
            raise RuntimeError("Library cublas64_12.dll is not found")
        self.device = device

    cuda_broken = False


class SpeechTests(unittest.TestCase):
    def setUp(self):
        from app import speech

        self.speech = speech
        speech.reset()
        FakeWhisper.attempts = []
        FakeWhisper.cuda_broken = False
        self.model_dir = support.temp_path("fake-whisper")
        self.model_dir.mkdir(exist_ok=True)
        self.patches = [
            patch.object(speech, "_whisper_class", lambda: FakeWhisper),
            patch.object(speech.models, "path", lambda name: self.model_dir),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.speech.reset()

    def test_uses_gpu_first(self):
        self.speech.load()
        self.assertEqual(FakeWhisper.attempts, [(str(self.model_dir), "cuda", "float16")])
        self.assertEqual(self.speech.info(), {"device": "cuda", "model": "whisper-small-en", "loaded": True})

    def test_cuda_failure_falls_back_to_cpu(self):
        FakeWhisper.cuda_broken = True
        self.speech.load()
        self.assertEqual([attempt[1:] for attempt in FakeWhisper.attempts], [("cuda", "float16"), ("cpu", "int8")])
        self.assertEqual(self.speech.info()["device"], "cpu")
        self.speech.load()
        self.assertEqual(len(FakeWhisper.attempts), 2)

    def test_cpu_can_be_forced(self):
        with patch.dict("os.environ", {"JARVIS_STT_DEVICE": "cpu"}):
            self.speech.load()
        self.assertEqual([attempt[1] for attempt in FakeWhisper.attempts], ["cpu"])

    def test_model_comes_from_pinned_path(self):
        seen = []
        with patch.object(self.speech.models, "path", lambda name: seen.append(name) or self.model_dir):
            self.speech.load()
        self.assertEqual(seen, ["whisper-small-en"])

    def test_info_before_loading(self):
        self.assertEqual(self.speech.info(), {"device": None, "model": "whisper-small-en", "loaded": False})


class FakeKokoro:
    def create(self, text, voice, speed, lang):
        import numpy

        FakeKokoro.last = (text, voice, speed, lang)
        return numpy.linspace(-0.5, 0.5, 2400, dtype=numpy.float32), 24000


class TtsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = support.client()

    def setUp(self):
        from app import tts

        self.tts = tts
        tts.reset()

    def tearDown(self):
        self.tts.reset()

    def test_synthesize_returns_wav(self):
        with patch.object(self.tts, "_engine", lambda: FakeKokoro()):
            audio, rate = self.tts.synthesize("Good morning, sir.")
        self.assertEqual(rate, 24000)
        with wave.open(io.BytesIO(audio)) as parsed:
            self.assertEqual((parsed.getnchannels(), parsed.getsampwidth(), parsed.getframerate(), parsed.getnframes()), (1, 2, 24000, 2400))
        self.assertEqual(FakeKokoro.last[:2], ("Good morning, sir.", self.tts.DEFAULT_VOICE))

    def test_text_cap(self):
        with patch.object(self.tts, "_engine", lambda: FakeKokoro()):
            self.tts.synthesize("word " * 1000)
        self.assertLessEqual(len(FakeKokoro.last[0]), self.tts.MAX_CHARS)
        for bad in ("", "   "):
            with self.assertRaises(ValueError):
                self.tts.synthesize(bad)

    def test_unknown_voice_falls_back(self):
        with patch.object(self.tts, "_engine", lambda: FakeKokoro()):
            self.tts.synthesize("Hello", voice="../../etc/passwd")
        self.assertEqual(FakeKokoro.last[1], self.tts.DEFAULT_VOICE)
        with patch.object(self.tts, "_engine", lambda: FakeKokoro()):
            self.tts.synthesize("Hello", voice="bf_emma")
        self.assertEqual(FakeKokoro.last[1], "bf_emma")

    def test_engine_failure_is_unavailable(self):
        def broken():
            raise self.tts.models.ModelError("not downloaded")

        with patch.object(self.tts, "_engine", broken):
            with self.assertRaises(self.tts.Unavailable):
                self.tts.synthesize("Hello")

    def test_speak_endpoint_returns_wav(self):
        with patch.object(self.tts, "_engine", lambda: FakeKokoro()):
            response = self.client.post("/speak", headers=support.HEADERS, json={"text": "Hello there"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["sample_rate"], 24000)
        self.assertTrue(base64.b64decode(body["audio_base64"]).startswith(b"RIFF"))

    def test_speak_unavailable_is_503(self):
        def broken():
            raise self.tts.Unavailable("The voice model is not downloaded yet")

        with patch.object(self.tts, "_engine", broken):
            response = self.client.post("/speak", headers=support.HEADERS, json={"text": "Hello"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("voice", response.json()["detail"].lower())

    def test_speak_validation(self):
        self.assertEqual(self.client.post("/speak", headers=support.HEADERS, json={"text": ""}).status_code, 422)
        self.assertEqual(self.client.post("/speak", json={"text": "x"}).status_code, 401)


class DependencyTests(unittest.TestCase):
    def test_voice_packages_are_pinned(self):
        lock = (Path(support.ROOT) / "backend" / "requirements.txt").read_text(encoding="utf-8")
        for package in ("kokoro-onnx==", "faster-whisper==", "nvidia-cublas-cu12==", "nvidia-cudnn-cu12=="):
            self.assertIn(package, lock)


if __name__ == "__main__":
    unittest.main()
