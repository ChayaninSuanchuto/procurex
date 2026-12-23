"""Chat page. Talks to the REST API only.

Run with: uv run streamlit run dashboard/app.py
"""

import os

import httpx2
import streamlit as st

API_URL = os.environ.get("PROCUREX_API_URL", "http://127.0.0.1:8000")


def ask(question: str) -> dict:
    try:
        response = httpx2.post(
            f"{API_URL}/chat", json={"question": question}, timeout=600
        )
        response.raise_for_status()
    except httpx2.HTTPStatusError as error:
        return {"answer": f"API error: {error.response.text}", "queries": []}
    except httpx2.HTTPError as error:
        return {"answer": f"Cannot reach the API at {API_URL}: {error}", "queries": []}
    return response.json()


def show_query(query: dict) -> None:
    if query["sql"]:
        st.code(query["sql"], language="sql")
    if query["error"]:
        st.error(query["error"])
        return
    st.dataframe([dict(zip(query["columns"], row)) for row in query["rows"]])
    if query["truncated"]:
        st.caption("Only the first rows are shown.")
    if query["note"]:
        st.caption(query["note"])


def show(turn: dict) -> None:
    with st.chat_message("user"):
        st.text(turn["question"])
    with st.chat_message("assistant"):
        # No images: a URL written by the model must not be fetched automatically.
        st.markdown(turn["answer"].replace("![", "["))
        for query in turn["queries"]:
            with st.expander(query["tool"], expanded=True):
                show_query(query)


st.title("ProcureX")
st.caption("Ask about procurement data in Thai or English. All data is synthetic.")
turns = st.session_state.setdefault("turns", [])
for turn in turns:
    show(turn)

if question := st.chat_input("Ask a question", max_chars=2000):
    with st.spinner("Thinking..."):
        turns.append({"question": question} | ask(question))
    show(turns[-1])
