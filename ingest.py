"""Ingestion: upload the ANONYMISED Knowledge Base (Markdown from anonymize.py) to Gemini File Search.

Gemini File Search handles chunking -> embeddings -> vector index (managed RAG).
We control the chunking parameters and attach metadata (report name) to every document.

Usage:
    python ingest.py "C:\\path\\to\\Knowledge Base\\anonymized"
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai

load_dotenv()

STORE_FILE = Path(__file__).with_name(".store_name")
CHUNKING = {
    "white_space_config": {
        # Guideline docs are short (~500-1000 words) and split into sections
        # (Report details / What is in the report / How to fix / FAQ).
        # ~300-token chunks keep one section per chunk; overlap protects boundaries.
        "max_tokens_per_chunk": 300,
        "max_overlap_tokens": 40,
    }
}


def main(folder: str) -> None:
    kb = Path(folder)
    docs_in = sorted(kb.glob("*.md"))  # output of anonymize.py - raw PDFs are never uploaded
    if len(docs_in) < 5:
        sys.exit(f"Found {len(docs_in)} .md files in {kb} - run anonymize.py first (need at least 5).")

    client = genai.Client()
    store = client.file_search_stores.create(
        config={"display_name": "pg-seo-dashboard-crawlability-guidelines"}
    )
    print(f"Created store: {store.name}")

    for doc in docs_in:
        report = doc.stem
        op = client.file_search_stores.upload_to_file_search_store(
            file_search_store_name=store.name,
            file=str(doc),
            config={
                "display_name": doc.name,
                "mime_type": "text/markdown",
                "chunking_config": CHUNKING,
                "custom_metadata": [{"key": "report", "string_value": report}],
            },
        )
        while not op.done:
            time.sleep(3)
            op = client.operations.get(op)
        print(f"  indexed: {doc.name}")

    STORE_FILE.write_text(store.name)
    docs = list(client.file_search_stores.documents.list(parent=store.name))
    print(f"\nDone. {len(docs)} documents in store. Store name saved to {STORE_FILE.name}")
    print(f"(Optionally put FILE_SEARCH_STORE={store.name} in .env / Streamlit secrets.)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('Usage: python ingest.py "<path to Knowledge Base\\anonymized>"')
    main(sys.argv[1])
