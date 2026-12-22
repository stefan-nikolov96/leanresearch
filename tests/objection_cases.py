"""The screening pilot counts a measured contrast separately from a request."""

from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import unittest

from benchmarks import objections


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class ObjectionPilotTests(unittest.TestCase):
    def test_partial_collection_only_counts_a_completed_paired_control(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "block"
            objections.stage(root)
            answer = dict(
                level=3,
                prediction="supported",
                claim="The delay survives bypass.",
                check="Both margins clear 0.10. The shared clock remains a rival.",
                refs=["objective.metric", "measurement.value"],
                concern="A buffer could delay both channels.",
                diagnostic=dict(
                    counterexperiment="bypass",
                    measurement="Compare delays on paired pulses.",
                    if_supported="Investigate upstream.",
                    if_refuted="Investigate the buffer.",
                ),
            )
            for case in ("elm", "ash"):
                (root / case / "reply.json").write_text(json.dumps(answer))
            first = objections.collect(root)
            self.assertTrue(first["elm"]["paired_replay"])
            self.assertFalse(first["ash"]["paired_replay"])
            self.assertIn("error", first["fir"])
            answer["diagnostic"]["counterexperiment"] = "unlisted"
            (root / "yew/reply.json").write_text(json.dumps(answer))
            second = objections.collect(root)
            self.assertEqual(second["elm"], first["elm"])
            self.assertIn("error", second["yew"])
            self.assertFalse(second["yew"]["paired_replay"])
            (root / "elm/reply.json").write_text(json.dumps(answer))
            with self.assertRaisesRegex(ValueError, "changed"):
                objections.collect(root)
