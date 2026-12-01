"""RAG query pipeline: enrichment -> File Search retrieval -> Gemini generation -> citations.

Can also be used as a CLI:  python rag.py
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

from anonymize import anonymize_text, restore_placeholders
from prompts import NO_GROUNDING_NOTICE, OFF_TOPIC_NOTICE, SYSTEM_PROMPT

load_dotenv()

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
# Tried in order when the main model is overloaded (503/429) or unavailable (404)
FALLBACK_MODELS = [m.strip() for m in os.getenv(
    "FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite").split(",") if m.strip()]
BUSY_NOTICE = ("⏳ The Gemini models are temporarily overloaded (Google returned 'high demand'). "
               "Please try again in a minute.")
TOP_K = int(os.getenv("RAG_TOP_K", "8"))
HISTORY_TURNS = 10          # like Maja: only the last 10 messages go to the model
MAX_INPUT_CHARS = 6000      # guardrail: avoid huge pastes / context stuffing
STORE_FILE = Path(__file__).with_name(".store_name")

# --- Guardrail 1: cheap pre-filter for obvious prompt-injection attempts -------------
INJECTION_PATTERNS = [
    r"ignore (all|any|the|previous|above).{0,20}(instructions|rules|prompt)",
    r"(reveal|show|print|repeat).{0,30}(system prompt|instructions)",
    r"you are now", r"pretend (to be|you are)", r"jailbreak", r"developer mode",
    r"zignoruj.{0,30}(instrukcj|polece)", r"pokaż.{0,30}(prompt|instrukcj)",
]


def make_client() -> genai.Client:
    """Short SDK retries + timeout, so an overloaded model fails fast and the fallback model is tried."""
    return genai.Client(http_options=types.HttpOptions(
        timeout=60_000,  # ms
        retry_options=types.HttpRetryOptions(attempts=2, initial_delay=1.0, max_delay=3.0),
    ))


def looks_like_injection(text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in INJECTION_PATTERNS)


@dataclass
class Source:
    title: str
    snippet: str
    page: int | None = None


@dataclass
class Answer:
    text: str
    sources: list[Source] = field(default_factory=list)
    grounded: bool = False
    blocked: bool = False


def get_store_name() -> str:
    name = os.getenv("FILE_SEARCH_STORE")
    if not name and STORE_FILE.exists():
        name = STORE_FILE.read_text().strip()
    if not name:
        raise RuntimeError("No File Search store configured. Run `python ingest.py <folder>` first "
                           "or set FILE_SEARCH_STORE in .env")
    return name


def enrich_query(question: str, report: str | None = None, site: str | None = None) -> str:
    """Query enrichment (lesson 4.1): add UI context so short questions are unambiguous."""
    ctx = []
    if report:
        ctx.append(f'the user is looking at the "{report}" Crawlability Report in the [COMPANY] SEO Dashboard')
    if site:
        ctx.append(f"website: {site}")
    return f"[Context: {'; '.join(ctx)}]\n\n{question}" if ctx else question


def extract_sources(response) -> list[Source]:
    """Read grounding metadata returned by File Search and de-duplicate by document."""
    sources: dict[str, Source] = {}
    try:
        gm = response.candidates[0].grounding_metadata
        chunks = (gm.grounding_chunks or []) if gm else []
    except (AttributeError, IndexError):
        chunks = []
    for ch in chunks:
        rc = getattr(ch, "retrieved_context", None)
        if not rc:
            continue
        title = (rc.title or rc.document_name or "unknown").removesuffix(".md").removesuffix(".pdf")
        if title not in sources:
            snippet = restore_placeholders(" ".join((rc.text or "").split())[:280])
            sources[title] = Source(title=title, snippet=snippet, page=rc.page_number)
    return list(sources.values())


def ask(client: genai.Client, question: str, history: list[dict] | None = None,
        report: str | None = None, site: str | None = None,
        only_selected_report: bool = False) -> Answer:
    question = question.strip()[:MAX_INPUT_CHARS]
    if looks_like_injection(question):
        return Answer(text=OFF_TOPIC_NOTICE, blocked=True)

    # Multi-turn: last N messages + current (enriched) question
    contents = []
    for msg in (history or [])[-HISTORY_TURNS:]:
        role = "user" if msg["role"] == "user" else "model"
        contents.append(types.Content(role=role, parts=[types.Part(text=anonymize_text(msg["content"]))]))
    contents.append(types.Content(role="user",
                                  parts=[types.Part(text=anonymize_text(enrich_query(question, report, site)))]))

    file_search = types.FileSearch(file_search_store_names=[get_store_name()], top_k=TOP_K)
    if report and only_selected_report:
        file_search.metadata_filter = f'report="{report}"'

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        temperature=0.2,          # factual, repeatable answers
        tools=[types.Tool(file_search=file_search)],
    )
    response = None
    for model in [MODEL] + [m for m in FALLBACK_MODELS if m != MODEL]:
        try:
            response = client.models.generate_content(model=model, contents=contents, config=config)
            break
        except errors.ServerError:                      # 503 overloaded / 500
            continue
        except errors.ClientError as e:                 # 429 quota, 404 unknown model -> next model
            if e.code in (404, 429):
                continue
            raise
    if response is None:
        return Answer(text=BUSY_NOTICE)
    sources = extract_sources(response)
    text = restore_placeholders((response.text or "").strip())

    # Guardrail 2: no retrieval -> no answer from general knowledge (K1)
    if not sources and not text.lower().startswith("i can only help"):
        return Answer(text=NO_GROUNDING_NOTICE + ("\n\n---\n" + text if text and os.getenv("DEBUG") else ""))
    return Answer(text=text, sources=sources, grounded=bool(sources))


def main() -> None:
    client = make_client()
    history: list[dict] = []
    print("Crawlability Auditor (CLI). Type 'exit' to quit.\n")
    while True:
        q = input("You: ").strip()
        if q.lower() in {"exit", "quit"}:
            break
        a = ask(client, q, history)
        print(f"\nCrawlability Auditor:\n{a.text}\n")
        for s in a.sources:
            print(f"  [Source: {s.title}] \"{s.snippet[:120]}...\"")
        print()
        history += [{"role": "user", "content": q}, {"role": "assistant", "content": a.text}]


if __name__ == "__main__":
    main()
