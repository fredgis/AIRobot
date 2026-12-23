import base64
import json
import tempfile
import unittest
from pathlib import Path

from ml.feedback import summarize
from tools.plan import ROOT, render, write


class BundleTest(unittest.TestCase):
    def setUp(self):
        self.settings = json.loads((ROOT / "infra/example.json").read_bytes())

    def test_render_is_repeatable_and_encodes_the_reviewed_definition(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            files = render(self.settings)
            write(files, target)
            self.assertEqual(write(render(self.settings), target), [])
            parts = json.loads(files["definition.json"])["definition"]["parts"]
            for part in parts:
                self.assertEqual(base64.b64decode(part["payload"]), (target / part["path"]).read_bytes())
            topology = json.loads(files["eventstream.json"])
            destination = topology["destinations"][0]
            self.assertEqual(destination["properties"]["itemId"], self.settings["kqlDatabaseId"])
            self.assertEqual(destination["inputNodes"][0]["name"], topology["streams"][0]["name"])
            self.settings["clientId"] = "plant-b"
            self.assertEqual(write(render(self.settings), target), ["gateway.yaml"])

    def test_mutable_image_tag_and_unexpected_settings_are_rejected(self):
        for change in ({"gatewayImage": "registry.example.invalid/airobot:latest"}, {"unexpected": True}):
            with self.assertRaises(ValueError):
                render(self.settings | change)

    def test_duplicate_feedback_is_not_an_extra_fault(self):
        trigger = {"eventId": "e1", "episodeId": "i1", "streak": 3}
        next_minute = {"eventId": "e2", "episodeId": "i1", "streak": 4}
        another = {"eventId": "e3", "episodeId": "i2", "streak": 3}
        report = {"incidentId": "i1", "outcome": "confirmed"}
        result = summarize([trigger, trigger, next_minute, another], [report, report])
        self.assertEqual(result, {"confirmed": 1, "falseAlarm": 0, "unreviewed": 1})
        with self.assertRaises(ValueError):
            summarize([trigger], [report, report | {"outcome": "falseAlarm"}])
