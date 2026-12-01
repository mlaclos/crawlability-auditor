"""Anonymise the Knowledge Base before it is uploaded to Google (Gemini File Search).

What it does (locally, nothing is sent anywhere):
  1. Extracts text from each PDF -> drops screenshots/logos and PDF metadata (author etc.).
  2. Replaces company identifiers with placeholders:
       support e-mail  -> [SUPPORT_EMAIL]   ticket portal -> [TICKET_PORTAL]
       other e-mails   -> [EMAIL]           internal URLs -> [INTERNAL_URL]
       company name    -> [COMPANY]
  3. Writes one Markdown file per report to <folder>/anonymized/ and prints a residual check.

The real values live only in your local .env (COMPANY_NAME, SUPPORT_EMAIL, TICKET_PORTAL,
INTERNAL_DOMAIN). The app puts them back into answers locally (see restore_placeholders).

Usage:
    python anonymize.py "C:\\path\\to\\Knowledge Base"
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # plain environment variables also work
    pass

COMPANY_NAMES = [n.strip() for n in os.getenv("COMPANY_NAME", "").split(",") if n.strip()]
SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL", "")
TICKET_PORTAL = os.getenv("TICKET_PORTAL", "")
INTERNAL_DOMAIN = os.getenv("INTERNAL_DOMAIN", "")        # e.g. company.com
EXTRA_TERMS = [t.strip() for t in os.getenv("ANON_EXTRA_TERMS", "").split(",") if t.strip()]

PUBLIC_URL_ALLOWLIST = ("example.com", "datatracker.ietf.org", "developers.google.com")


def anonymize_text(text: str) -> str:
    if SUPPORT_EMAIL:
        text = re.sub(re.escape(SUPPORT_EMAIL), "[SUPPORT_EMAIL]", text, flags=re.I)
    if TICKET_PORTAL:
        text = re.sub(re.escape(TICKET_PORTAL), "[TICKET_PORTAL]", text, flags=re.I)
    text = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[EMAIL]", text)
    if INTERNAL_DOMAIN:
        text = re.sub(rf"(https?://)?([\w-]+\.)*{re.escape(INTERNAL_DOMAIN)}\S*", "[INTERNAL_URL]",
                      text, flags=re.I)
    for name in sorted(COMPANY_NAMES + EXTRA_TERMS, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "[COMPANY]", text, flags=re.I)
    return text


def restore_placeholders(text: str) -> str:
    """Put real values back into an answer (runs locally, after the model responded)."""
    mapping = {
        "[COMPANY]": COMPANY_NAMES[0] if COMPANY_NAMES else "the company",
        "[SUPPORT_EMAIL]": SUPPORT_EMAIL or "the central Search Support team",
        "[TICKET_PORTAL]": TICKET_PORTAL or "the ticketing portal",
    }
    for k, v in mapping.items():
        text = text.replace(k, v)
    return text


def residual_hits(text: str) -> list[str]:
    """Anything that still looks identifying after anonymisation."""
    hits = []
    for term in COMPANY_NAMES + EXTRA_TERMS + ([INTERNAL_DOMAIN] if INTERNAL_DOMAIN else []):
        if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.I):
            hits.append(term)
    hits += re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
    hits += [u for u in re.findall(r"https?://\S+", text) if not any(a in u for a in PUBLIC_URL_ALLOWLIST)]
    return hits


def pdf_to_text(path: Path) -> str:
    from pypdf import PdfReader
    pages = [p.extract_text() or "" for p in PdfReader(str(path)).pages]
    text = "\n".join(pages)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def main(folder: str) -> None:
    if not COMPANY_NAMES:
        sys.exit("Set COMPANY_NAME (and SUPPORT_EMAIL, TICKET_PORTAL, INTERNAL_DOMAIN) in .env first.")
    kb = Path(folder)
    out = kb / "anonymized"
    out.mkdir(exist_ok=True)
    pdfs = sorted(kb.glob("*.pdf"))
    problems = 0
    for pdf in pdfs:
        text = anonymize_text(pdf_to_text(pdf))
        (out / f"{pdf.stem}.md").write_text(f"# {pdf.stem}\n\n{text}\n", encoding="utf-8")
        hits = residual_hits(text)
        problems += bool(hits)
        print(f"{'!! ' if hits else 'ok '} {pdf.stem}.md" + (f"  residual: {sorted(set(hits))}" if hits else ""))
    print(f"\n{len(pdfs)} files written to {out}. Files with residual hits: {problems}.")
    print("Review the .md files before running ingest.py.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('Usage: python anonymize.py "<path to Knowledge Base folder>"')
    main(sys.argv[1])
