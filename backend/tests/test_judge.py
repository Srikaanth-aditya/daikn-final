"""
Tests for the answer judge: the RAGAS-style scoring, with a stub model.

No API key and no quota are needed: the model is a function.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eval.judge import judge_answer

CHUNKS = [
    {"text": "Sick Leave is granted up to 12 days per year with a valid medical certificate."},
    {"text": "The canteen opens at 9am and closes at 6pm."},
]


class TestJudge(unittest.TestCase):

    def test_scores_the_answer_and_the_passages(self):
        raw = '{"faithfulness": 0.9, "relevancy": 0.8, "chunk_relevance": [0.95, 0.1]}'
        result = judge_answer("How many sick leave days?", "You get 12 days.", CHUNKS, lambda p: raw)
        self.assertAlmostEqual(result["faithfulness"], 0.9)
        self.assertAlmostEqual(result["relevancy"], 0.8)
        self.assertAlmostEqual(result["context_precision"], 0.525)

    def test_reads_json_out_of_a_code_fence(self):
        raw = '```json\n{"faithfulness": 0.5, "relevancy": 0.5, "chunk_relevance": [0.5, 0.5]}\n```'
        result = judge_answer("q", "a", CHUNKS, lambda p: raw)
        self.assertAlmostEqual(result["faithfulness"], 0.5)

    def test_reads_json_out_of_a_noisy_reply(self):
        raw = 'Here you go:\n{"faithfulness": 0.7, "relevancy": 0.6, "chunk_relevance": [0.7]}'
        result = judge_answer("q", "a", CHUNKS, lambda p: raw)
        self.assertAlmostEqual(result["faithfulness"], 0.7)

    def test_clamps_a_score_that_is_out_of_range(self):
        raw = '{"faithfulness": 4.2, "relevancy": -1, "chunk_relevance": [2.0]}'
        result = judge_answer("q", "a", CHUNKS, lambda p: raw)
        self.assertAlmostEqual(result["faithfulness"], 1.0)
        self.assertAlmostEqual(result["relevancy"], 0.0)
        self.assertAlmostEqual(result["context_precision"], 1.0)

    def test_a_model_that_says_nothing_scores_as_nothing(self):
        self.assertIsNone(judge_answer("q", "a", CHUNKS, lambda p: None))
        self.assertIsNone(judge_answer("q", "a", CHUNKS, lambda p: "not json at all"))

    def test_an_empty_answer_is_not_judged(self):
        self.assertIsNone(judge_answer("q", "", CHUNKS, lambda p: "{}"))


class TestJudgeWiring(unittest.TestCase):
    """The runner has to turn an API response into judge scores."""

    def test_a_payload_becomes_scores(self):
        import eval.runner as runner

        payload = {
            "answer": "You get 12 days of sick leave.",
            "telemetry": {"retrieved_matches": [{"text_snippet": "Sick leave is 12 days per year."}]},
        }
        original = runner._judge_model
        runner._judge_model = lambda p: '{"faithfulness": 0.8, "relevancy": 0.7, "chunk_relevance": [0.9]}'
        try:
            scores = runner.judge_item({"question": "How many sick leave days?"}, payload)
        finally:
            runner._judge_model = original
        self.assertAlmostEqual(scores["faithfulness"], 0.8)
        self.assertAlmostEqual(scores["relevancy"], 0.7)
        self.assertAlmostEqual(scores["context_precision"], 0.9)


if __name__ == "__main__":
    unittest.main()
