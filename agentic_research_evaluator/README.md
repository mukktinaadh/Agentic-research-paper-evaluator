# Agentic Research Paper Evaluator

Production-oriented **multi-agent automated peer-review simulation** for **arXiv** papers: scrape PDF text, segment sections, run five independent LLM agents (async + map-reduce + disk cache), and emit **Markdown + PDF** reports with an executive **PASS / FAIL** judgement.

This is **not** a substitute for human peer review; it is an auditing assistant for researchers and teams.

## Features

- **Input:** arXiv URL or ID (e.g. `https://arxiv.org/abs/1706.03762` or `1706.03762`)
- **Scraper:** arXiv API metadata + PDF download + PyMuPDF text extraction; heuristic section split (Abstract, Introduction, Methodology, Results, Conclusion); references trimmed; whitespace normalized; JSON-cached
- **Agents (independent, parallel):** `ConsistencyAgent`, `GrammarAgent`, `NoveltyAgent`, `FactCheckAgent`, `AuthenticityAgent`
- **External evidence:** cached related-work retrieval from arXiv plus factual snippets for grounding novelty and fact-checking
- **Token budget:** chunking + map-reduce; each LLM call kept under a **16k-token input budget** (conservative character estimate)
- **LLM backends:** `openrouter`, `gemini`, `ollama`, plus `mock` for smoke tests via `LLM_PROVIDER`
- **UI:** Streamlit app with progress logs and PDF/Markdown download

## Setup

```bash
cd "/path/to/parent/of/agentic_research_evaluator"
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r agentic_research_evaluator/requirements.txt
```

Copy `agentic_research_evaluator/.env.example` to `.env` in the **workspace root** (or next to where you run commands) and set:

| Provider    | Required variables |
|------------|--------------------|
| `ollama`   | `OLLAMA_MODEL` (and running Ollama daemon) |
| `gemini`   | `GEMINI_API_KEY` or `GOOGLE_API_KEY` |
| `openrouter` | `OPENROUTER_API_KEY` |

Set:

```bash
export LLM_PROVIDER=ollama   # or gemini | openrouter
```

## CLI

From the parent directory of the package (so `agentic_research_evaluator` is importable):

```bash
export PYTHONPATH="$(pwd)"
python -m agentic_research_evaluator.main "https://arxiv.org/abs/1706.03762" -o evaluation_output
```

Outputs:

- `evaluation_output/report_<arxiv_id>.md`
- `evaluation_output/report_<arxiv_id>.pdf`

## Streamlit UI

```bash
export PYTHONPATH="$(pwd)"
streamlit run agentic_research_evaluator/ui/app.py
```

Enter an arXiv URL, click **Evaluate Paper**, then download the PDF or Markdown report.
Use **Fast local debug mode** for quicker local Ollama validation.

## Smoke Test Mode

If your local/provider LLM is unavailable, you can still validate the full pipeline and dashboard:

```bash
export LLM_PROVIDER=mock
python -m agentic_research_evaluator.main "https://arxiv.org/abs/1706.03762" -o evaluation_output --fast
```

This mode is for UI/pipeline smoke testing only, not for real paper review quality.

## Example output (shape)

- **Executive Summary:** PASS or FAIL with short reasoning
- **Scores:** Consistency 0–100, Grammar High/Medium/Low, Fabrication probability %
- **Novelty:** Detailed narrative + comparison to common patterns
- **Fact check log:** Verified vs unverified / plausible claims, including external-evidence support when available
- **Raw JSON:** Full structured agent outputs appended to Markdown for auditability

## Architecture (high level)

```
scrape → sectionize → [parallel agents: map(chunk) → reduce] → aggregate → report (MD + PDF)
```

Caches live under `agentic_research_evaluator/.cache/` unless `EVALUATOR_CACHE_DIR` is set.

## License

Use and modify for your organization; ensure compliance with arXiv and LLM provider terms of service.
