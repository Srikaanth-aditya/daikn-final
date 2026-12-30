"""
DAIKN answer judge — the RAGAS-style metrics.

The four metrics RAGAS defines, and how this project computes them:

| RAGAS metric | The question it answers |
|---|---|
| faithfulness | is every claim in the answer supported by the retrieved passages? |
| answer relevancy | does the answer address the question that was asked? |
| context precision | are the passages that were retrieved actually relevant? |
| context recall | did the retrieval find the passage that holds the answer? |

RAGAS computes them with an LLM as the judge, sentence by sentence. The
judge here does the same in one call per question, which keeps the cost at
one extra call per question instead of one per claim.

The judge is optional. Without it the harness still measures context
recall, grounding and access control, none of which need a model.
"""

import json
import re
from typing import Callable, Dict, List, Optional

JUDGE_PROMPT = """You are a strict evaluator of a retrieval-augmented answer. Judge only what is written.

QUESTION:
{question}

PASSAGES RETRIEVED (numbered):
{passages}

ANSWER:
{answer}

Score three things, each between 0 and 1:
- "faithfulness": how much of the answer is supported by the passages. An answer that adds facts the passages do not contain scores low.
- "relevancy": how well the answer addresses the question that was asked.
- "chunk_relevance": a list with one score per passage, how relevant that passage is to the question.

Answer with JSON only, in this exact shape:
{{"faithfulness": 0.0, "relevancy": 0.0, "chunk_relevance": [0.0]}}"""


def _parse(raw: Optional[str]) -> Optional[Dict]:
    if not raw:
        return None
    text = raw.strip()
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    try:
        data = json.loads(text.strip())
    except Exception:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except Exception:
            return None

    def score(value) -> float:
        try:
            return max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            return 0.0

    chunks = data.get("chunk_relevance")
    if not isinstance(chunks, list):
        chunks = []
    return {
        "faithfulness": score(data.get("faithfulness")),
        "relevancy": score(data.get("relevancy")),
        "chunk_relevance": [score(c) for c in chunks],
    }


def judge_answer(question: str, answer: str, chunks: List[Dict],
                 model_fn: Callable[[str], Optional[str]]) -> Optional[Dict]:
    """Score one answer the way RAGAS would.

    `model_fn` takes a prompt and returns the model's text, or None. It is
    passed in so the judge can be tested without a model.
    """
    if not answer or not chunks:
        return None
    passages = "\n\n".join(
        f"[{i + 1}] {c.get('text', '')[:600]}" for i, c in enumerate(chunks)
    )
    raw = model_fn(JUDGE_PROMPT.format(
        question=question, passages=passages, answer=answer[:4000]
    ))
    scores = _parse(raw)
    if scores is None:
        return None
    scores["context_precision"] = (
        sum(scores["chunk_relevance"]) / len(scores["chunk_relevance"])
        if scores["chunk_relevance"] else 0.0
    )
    return scores
