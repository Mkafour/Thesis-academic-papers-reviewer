"""Dev check: ledger extraction on a sample paragraph against the real model, with Ollama's own timings.

    python -m app.pipeline.try_extract
Runs three times: cold, warm, and warm without the JSON schema (to see what the schema costs).
"""
from __future__ import annotations

import httpx

from app.config import settings
from app.llm.prompts import build_prompt
from app.pipeline.chunking import chunk_section
from app.pipeline.ledger import TASK, ChunkExtraction

SAMPLE = ("The aim of this study is to examine how remote work affects team cohesion in mid-sized firms. "
          "The study asks whether distance reduces trust between colleagues. A survey design was used. "
          "Participants were selected through stratified random sampling. The final sample comprised 240 employees from 12 firms. "
          "Data were collected with a 25-item questionnaire adapted from Smith (2019). Responses were analysed using multiple regression. "
          "The results show that remote work was negatively associated with cohesion. "
          "The study concludes that firms should invest in regular in-person meetings. "
          "A limitation is that the sample was drawn from one country.")


def call(system: str, user: str, schema):
    payload = {"model": settings.LLM_MID_MODEL, "stream": False, "think": False, "keep_alive": settings.OLLAMA_KEEP_ALIVE,
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
               "options": {"num_ctx": settings.OLLAMA_NUM_CTX, "temperature": 0.0, "num_predict": 400}}
    if schema is not None:
        payload["format"] = schema
    r = httpx.post(settings.OLLAMA_BASE_URL.rstrip("/") + "/api/chat", json=payload, timeout=settings.LLM_TIMEOUT_SECONDS)
    r.raise_for_status()
    return r.json()


def main() -> None:
    chunk = chunk_section("s", "ch1", "Introduction", SAMPLE)[0]
    system, user = build_prompt(TASK, f"Section title: {chunk.title}\n{chunk.numbered()}")
    schema = ChunkExtraction.model_json_schema()
    print("model:", settings.LLM_MID_MODEL)
    for label, sch in (("1 cold, schema ", schema), ("2 warm, schema ", schema), ("3 warm, no schema", None)):
        d = call(system, user, sch)
        sec = lambda k: d.get(k, 0) / 1e9
        read, wrote = d.get("prompt_eval_count", 0), d.get("eval_count", 0)
        try:
            n = len(ChunkExtraction.model_validate_json(d["message"]["content"]).items)
        except Exception:
            n = "invalid"
        print(f"run {label}: total {sec('total_duration'):5.1f}s | load {sec('load_duration'):5.1f}s | "
              f"read {read} tok in {sec('prompt_eval_duration'):5.1f}s ({read / max(sec('prompt_eval_duration'), 1e-9):4.0f} tok/s) | "
              f"wrote {wrote} tok in {sec('eval_duration'):5.1f}s ({wrote / max(sec('eval_duration'), 1e-9):4.1f} tok/s) | items {n}")


if __name__ == "__main__":
    main()
