# 🔎 Crawlability Auditor: RAG assistant for Lumar crawlability issues

Crawlability Auditor is a chat assistant for a global FMCG client's SEO Dashboard, which covers about 600 websites crawled by Lumar. It helps website owners and developers **diagnose crawlability issues and get fix recommendations**. It answers **only** from the Crawlability Report guideline documents, using Retrieval-Augmented Generation (RAG) with Gemini File Search.

> Built as the practical assignment "Zbuduj asystenta AI z RAG" for the SensAI Prompt Engineering course. The design follows the course's "Maja" assistant: a pure assistant with no tool use or agent loop, grounded answers, and source citations.

## Demo

**Question:** *Our crawl shows 120 URLs in 301 Redirects found in the main menu. What should the dev team do?*

The answer is grounded in the "301 Redirects" guideline: the report name, category and priority come from the document, the fix steps are quoted verbatim, and the source is listed under the answer.

![Answer: diagnosis](screenshots/1-answer-diagnosis.png)
![Answer: how to fix and source](screenshots/2-answer-fix-and-source.png)

**Guardrails:** an off-topic question is declined, and a prompt-injection attempt is blocked by the pre-filter before it reaches the model.

![Off-topic question](screenshots/3-guardrail-off-topic.png)
![Prompt injection blocked](screenshots/4-guardrail-prompt-injection.png)

*Internal contact details and the client name are blurred in the screenshots.*

## Architecture

```
ANONYMISATION (local, anonymize.py)
14 PDF guidelines ──► text only (no screenshots, no PDF metadata)
                  ──► company name / e-mails / internal URLs -> [COMPANY], [SUPPORT_EMAIL], ...
                  ──► 14 Markdown files + residual check

INGESTION (once, ingest.py)
14 anonymised .md ──► Gemini File Search store
                      • chunking: 300 tokens / 40 overlap (white-space chunker)
                      • embeddings + vector index (managed)
                      • metadata: report="<report name>"

QUERY (every message, rag.py)
question ──► guardrail pre-check (prompt injection, length)
         ──► query enrichment ([Context: report / website] from sidebar)
         ──► File Search retrieval (top_k=8, optional metadata filter per report)
         ──► Gemini (system prompt + last 10 messages + fragments, temperature 0.2)
         ──► grounding check: no retrieved fragments ⇒ no answer from general knowledge
         ──► restore placeholders locally (real names never leave the machine)
         ──► answer + inline quotes + source list (document, snippet)
```

## Knowledge base

The knowledge base contains 14 SEO Dashboard guideline PDFs, one per Crawlability Report:

301 Redirects · 5xx Errors · Broken hreflang links · Broken Pages (4xx Errors) · Canonicalized Pages · Conflicting Canonicals · Disallowed Pages · Duplicate Pages · Failed URLs · Noindex Pages · Non-301 Redirects · Pages Not in Sitemaps · Unauthorized Pages · Uncategorized response

The documents are **not** included in this repository because they are internal materials. Only anonymised text is uploaded to the Gemini File Search store, and the mapping to real values stays in the local `.env`.

## Run locally

```bash
pip install -r requirements.txt
cp .env.example .env            # GEMINI_API_KEY + anonymisation values (COMPANY_NAME, SUPPORT_EMAIL, ...)
python anonymize.py "C:\path\to\Knowledge Base"              # -> Knowledge Base\anonymized\*.md, review them
python ingest.py "C:\path\to\Knowledge Base\anonymized"      # one-time: creates the store, saves .store_name
streamlit run app.py            # web chat at http://localhost:8501
# or: python rag.py             # CLI chat
```

## Deploy (optional)

Deploy to Streamlit Community Cloud from this repo and add these secrets: `GEMINI_API_KEY` and `FILE_SEARCH_STORE` (the value from `.store_name`).

## Files

| File | Purpose |
|---|---|
| `anonymize.py` | Converts PDFs to text and replaces identifiers with placeholders (local only) |
| `ingest.py` | Uploads the anonymised Markdown to File Search with the chunking config and metadata |
| `rag.py` | Query pipeline: guardrails, anonymisation, enrichment, retrieval, generation and citations, plus a CLI |
| `prompts.py` | System prompt, fallback messages and the list of reports |
| `app.py` | Streamlit chat UI with sidebar context (report, website) |
