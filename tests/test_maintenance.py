import copy
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from maintenance.review import prepare, record


def sample(name):
    return json.loads((Path(__file__).parents[1] / "data/samples" / name).read_text(encoding="utf-8"))


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.decision = sample("approve.json")
        self.assets = sample("assets.json")
        self.events = [
            {
                "schemaVersion": 1,
                "eventId": f"drill-01-2010010102{16 + i}",
                "robotId": "drill-01",
                "windowStart": f"2010-01-01T02:{16 + i}:00Z",
                "modelVersion": "test",
                "score": 0.9,
                "threshold": 0.9,
                "streak": i + 1,
                "episodeId": self.decision["incidentId"],
                "samples": [[70, 0.5, 1500, 10]] * 60,
            }
            for i in range(3)
        ]

    def test_authorized_replay_creates_one_plan_without_overwriting(self):
        plan = prepare(self.events[::-1] + self.events, self.assets, self.decision)
        self.assertIn(self.decision["incidentId"], plan["workOrder"]["path"])
        self.assertEqual(plan["workOrder"]["headers"]["If-None-Match"], "*")
        self.decision["responses"].reverse()
        self.assertEqual(prepare(self.events, self.assets, self.decision), plan)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: record(path, plan), range(4)))
            self.assertEqual(results.count("created"), 1)
            self.assertEqual(results.count("unchanged"), 3)
            with self.assertRaises(ValueError):
                record(path, prepare(self.events, self.assets, sample("reject.json")))
            self.assertEqual([json.loads(p.read_bytes()) for p in path.iterdir()], [plan])

    def test_rejection_is_archived_without_an_order(self):
        result = prepare(self.events, self.assets, sample("reject.json"))
        self.assertIsNone(result["workOrder"])
        self.assertEqual(result["archive"]["body"]["windows"], self.events)

    def test_critical_asset_needs_independent_cosignature(self):
        self.decision["responses"].pop()
        with self.assertRaises(ValueError):
            prepare(self.events, self.assets, self.decision)
        self.assets["drill-01"]["critical"] = False
        self.assertIsNotNone(prepare(self.events, self.assets, self.decision)["workOrder"])

    def test_conflicting_or_incomplete_evidence_cannot_create_an_order(self):
        other = copy.deepcopy(self.events[1])
        other["score"] = 0.1
        for events in (self.events[:2], self.events + [other], [self.events[0], other, self.events[2]]):
            with self.assertRaises(ValueError):
                prepare(events, self.assets, self.decision)
