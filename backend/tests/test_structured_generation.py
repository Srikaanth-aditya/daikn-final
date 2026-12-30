"""The structured generation stage.

One model call must produce a predictable object — a summary for the
collapsed view, key points with department attributions, and the
detailed markdown — and the pipeline must keep working when the model
is unavailable or replies with something that is not that object.
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agents

GOOD_JSON = (
    '```json\n{"summary": "The obligation lasts 3 years.", '
    '"key_points": ["[LEGAL] Compliance for 3 years"], '
    '"answer": "## Answer\\n [LEGAL] 3 years post-employment.\\n\\n## Limitations\\n n/a"}\n```'
)


def _chunk(dept="legal", text="The confidentiality obligation survives for 3 years after employment ends."):
    return {"source_node": dept, "text": text, "meta": {"department": dept, "title": "NDA Standard Terms"}}


class TestStructuredSynthesis(unittest.TestCase):

    def test_a_well_formed_reply_is_split_into_three_parts(self):
        with patch.object(agents, "_safe_generate_content", return_value=GOOD_JSON):
            out = agents._structured_synthesis("q", "ctx")
        self.assertEqual(out["summary"], "The obligation lasts 3 years.")
        self.assertEqual(out["key_points"], ["[LEGAL] Compliance for 3 years"])
        self.assertIn("3 years post-employment", out["answer"])
        self.assertNotIn("```", out["answer"])

    def test_a_non_json_reply_is_discarded(self):
        # A prose reply is worse than no reply — it would be shown to a user
        # as if it were the structured record.
        with patch.object(agents, "_safe_generate_content", return_value="The obligation lasts 3 years."):
            self.assertIsNone(agents._structured_synthesis("q", "ctx"))

    def test_a_json_with_an_empty_answer_is_discarded(self):
        with patch.object(agents, "_safe_generate_content", return_value='{"summary": "x", "answer": ""}'):
            self.assertIsNone(agents._structured_synthesis("q", "ctx"))

    def test_extractive_fallback_has_the_same_shape(self):
        out = agents._extractive_synthesis("q", [_chunk()])
        self.assertTrue(out["summary"])
        self.assertTrue(out["key_points"][0].startswith("[LEGAL]"))
        self.assertIn("survives for 3 years", out["answer"])

    def test_generation_node_falls_back_when_the_model_is_off(self):
        with patch.object(agents, "_safe_generate_content", return_value=None):
            state = agents.generation_node({
                "query": "How long does the NDA last?", "filtered_chunks": [_chunk()],
            })
        self.assertIn("survives for 3 years", state["answer"])
        self.assertTrue(state["summary"])
        self.assertIn("[LEGAL]", state["key_points"][0])

    def test_generation_node_without_chunks_sets_a_summary(self):
        state = agents.generation_node({"query": "q", "filtered_chunks": []})
        self.assertEqual(state["summary"], "No matching documents in the knowledge nodes you may read.")

    def test_access_denied_carries_a_summary(self):
        state = agents.access_denied_node({"role": "employee", "target_departments": ["legal"]})
        self.assertIn("employee", state["summary"])
        self.assertEqual(state["verification_verdict"], "FAILED")

    def test_structured_fields_travel_through_the_graph_state(self):
        # The TypedDict is the schema LangGraph carries between nodes. A key
        # generation_node returns but the state does not declare is dropped
        # silently by the graph — the API then answers with a summary-less
        # blob no matter what the generator said. Declared here, covered by
        # the annotations so the drift cannot come back quietly.
        for key in ("summary", "key_points", "answer"):
            self.assertIn(key, agents.DAIKNState.__annotations__)


if __name__ == "__main__":
    unittest.main()
