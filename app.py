"""Streamlit chat UI for Crawlability Auditor.  Run:  streamlit run app.py"""
import os

import streamlit as st

# Streamlit Community Cloud: copy secrets into env before importing the pipeline
try:
    for key in ("GEMINI_API_KEY", "FILE_SEARCH_STORE", "GEMINI_MODEL"):
        if key in st.secrets and not os.getenv(key):
            os.environ[key] = st.secrets[key]
except Exception:  # no secrets.toml locally - .env is used instead
    pass

from google import genai  # noqa: E402

from prompts import REPORTS  # noqa: E402
from rag import MODEL, ask, make_client  # noqa: E402

st.set_page_config(page_title="Crawlability Auditor - SEO Dashboard assistant", page_icon="🔎")
st.title("🔎 Crawlability Auditor")
st.caption("Diagnoses Lumar crawlability issues and recommends fixes - answers only from the "
           "SEO Dashboard Crawlability Report guidelines (RAG, Gemini File Search).")


@st.cache_resource
def get_client():
    return make_client()


with st.sidebar:
    st.header("Context (optional)")
    report = st.selectbox("Crawlability Report", ["- any -"] + REPORTS)
    report = None if report.startswith("-") else report
    only_report = st.checkbox("Search only this report's guideline", value=False,
                              disabled=report is None)
    site = st.text_input("Website / brand", placeholder="e.g. pampers.co.uk")
    st.divider()
    st.markdown("**Try:**\n"
                "- *Our crawl shows 120 URLs in 301 Redirects found in the main menu. What should the dev team do?*\n"
                "- *Should a deleted product page return 404 or 410?*\n"
                "- *Can I use disallow together with noindex?*")
    if st.button("Clear chat"):
        st.session_state.messages = []
    st.caption(f"Model: {MODEL}")

if "messages" not in st.session_state:
    st.session_state.messages = []

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        for s in m.get("sources", []):
            st.caption(f"📄 {s}")

if prompt := st.chat_input("Describe the crawl issue or paste a row from the report..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Searching the guidelines..."):
            history = [{"role": m["role"], "content": m["content"]}
                       for m in st.session_state.messages[:-1]]
            ans = ask(get_client(), prompt, history, report=report, site=site or None,
                      only_selected_report=only_report)
        st.markdown(ans.text)
        src_lines = [f'Source: {s.title}{f" (p. {s.page})" if s.page else ""} - "{s.snippet[:160]}..."'
                     for s in ans.sources]
        for line in src_lines:
            st.caption(f"📄 {line}")
    st.session_state.messages.append({"role": "assistant", "content": ans.text, "sources": src_lines})
