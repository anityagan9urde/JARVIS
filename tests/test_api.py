import importlib
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import support


class JarvisApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        cls.client = support.client()
        cls.headers = support.HEADERS

    def request(self, method, path, **kwargs):
        return self.client.request(method, path, headers=self.headers, **kwargs)

    def test_authentication_and_goal_task_lifecycle(self):
        self.assertEqual(self.client.get("/state").status_code, 401)
        goal_response = self.request("POST", "/goals", json={"title": "Ship JARVIS"})
        self.assertEqual(goal_response.status_code, 200)
        goal = goal_response.json()
        task_response = self.request("POST", "/tasks", json={"title": "Build Today view", "goal_id": goal["id"], "priority": 1})
        self.assertEqual(task_response.status_code, 200)
        task = task_response.json()
        self.assertEqual(task["goal_id"], goal["id"])
        self.assertEqual(task["status"], "open")
        self.assertEqual(self.request("PATCH", f"/tasks/{task['id']}", json={"status": "done"}).json()["status"], "done")
        state = self.request("GET", "/state").json()
        self.assertTrue(any(item["id"] == goal["id"] for item in state["goals"]))
        self.assertTrue(any(item["id"] == task["id"] and item["status"] == "done" for item in state["tasks"]))

    def test_mission_run_is_recorded_once(self):
        past = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
        mission_response = self.request("POST", "/missions", json={"title": "Test briefing", "kind": "briefing", "scheduled_at": past, "repeat": "none"})
        self.assertEqual(mission_response.status_code, 200)
        mission = mission_response.json()
        run = self.worker.execute_mission(mission["id"])
        self.assertIsNotNone(run)
        self.assertEqual(run["status"], "completed")
        self.assertIn("Daily briefing", run["output"])
        self.assertIsNone(self.worker.execute_mission(mission["id"]))
        state = self.request("GET", "/state").json()
        self.assertEqual(sum(item["mission_id"] == mission["id"] for item in state["runs"]), 1)

    def test_missed_mission_runs_when_worker_starts(self):
        past = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
        mission = self.request("POST", "/missions", json={
            "title": "Recovered review", "kind": "task_review",
            "scheduled_at": past, "repeat": "none",
        }).json()
        with TestClient(self.worker.app) as restarted:
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                state = restarted.get("/state", headers=self.headers).json()
                runs = [run for run in state["runs"] if run["mission_id"] == mission["id"]]
                if runs and runs[0]["status"] != "running":
                    break
                time.sleep(0.05)
            self.assertEqual(len(runs), 1)
            self.assertEqual(runs[0]["status"], "completed")
            self.assertIn("Task review", runs[0]["output"])

    def test_codex_mission_uses_selected_workspace_and_records_output(self):
        scheduled = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        with tempfile.TemporaryDirectory() as workspace:
            response = self.request("POST", "/missions", json={
                "title": "Review project", "kind": "codex", "scheduled_at": scheduled,
                "workspace": workspace, "instructions": "Review the open issues",
                "access": "read-only",
            })
            self.assertEqual(response.status_code, 200, response.text)
            mission = response.json()
            with patch("app.codex_jobs.run_codex", return_value="Review completed") as run:
                result = self.request("POST", f"/missions/{mission['id']}/run")
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["output"], "Review completed")
            run.assert_called_once_with(workspace, "Review the open issues", "read-only", False)
            self.assertEqual(self.request("POST", f"/missions/{mission['id']}/run").status_code, 409)

    def test_media_validation_rejects_unsupported_or_invalid_data(self):
        bad_audio = self.request("POST", "/transcribe", json={"audio_base64": "data:audio/webm;base64,!"})
        self.assertEqual(bad_audio.status_code, 422)
        bad_image = self.request("POST", "/vision", json={
            "question": "What is this?", "image_data_url": "data:text/plain;base64,aGVsbG8=",
        })
        self.assertEqual(bad_image.status_code, 422)

    def test_a_recording_with_no_sound_gets_a_plain_answer(self):
        import av

        # A quick tap on the microphone sends a recording the decoder cannot read.
        with patch("app.speech.transcribe", side_effect=av.error.EOFError(541478725, "End of file")):
            response = self.request("POST", "/transcribe", json={"audio_base64": "data:audio/webm;base64,GkXfow=="})
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("Hold the microphone button", response.json()["detail"])
        self.assertNotIn("Errno", response.json()["detail"])

    def test_command_add_task_works_without_model(self):
        response = self.request("POST", "/command", json={"text": "Add task Check the build"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["changed"])
        state = self.request("GET", "/state").json()
        self.assertTrue(any(item["title"] == "Check the build" for item in state["tasks"]))


if __name__ == "__main__":
    unittest.main()

