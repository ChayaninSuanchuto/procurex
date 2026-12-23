"""Dashboard: chat, spend charts and anomalies. Talks to the REST API only.

Run with: uv run streamlit run dashboard/app.py
"""

import os
from calendar import monthrange
from datetime import date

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


def get(path: str, **params) -> dict:
    """GET from the API; show the error and stop the page if that fails."""
    try:
        response = httpx2.get(f"{API_URL}{path}", params=params, timeout=30)
        response.raise_for_status()
    except httpx2.HTTPError as error:
        st.error(f"Cannot load {path} from the API at {API_URL}: {error}")
        st.stop()
    return response.json()


def records(result: dict) -> list[dict]:
    return [dict(zip(result["columns"], row)) for row in result["rows"]]


def show_query(query: dict) -> None:
    if query["sql"]:
        st.code(query["sql"], language="sql")
    if query["error"]:
        st.error(query["error"])
        return
    st.dataframe(records(query))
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


def chat_page() -> None:
    st.caption("Ask about procurement data in Thai or English.")
    turns = st.session_state.setdefault("turns", [])
    for turn in turns:
        show(turn)

    if question := st.chat_input("Ask a question", max_chars=2000):
        with st.spinner("Thinking..."):
            turns.append({"question": question} | ask(question))
        show(turns[-1])


def spend_chart(by: str, start: date, end: date, top: int | None = None) -> None:
    result = get("/spend", by=by, start=start, end=end)
    # The API sends money as strings, to keep it exact.
    rows = [{by: r[by], "spend": float(r["spend"])} for r in records(result)][:top]
    if not rows:
        st.info("No orders in this period.")
        return
    by_month = by == "month"
    st.bar_chart(
        rows,
        x=by,
        y="spend",
        y_label="Spend (THB)",  # the value axis, also when horizontal
        horizontal=not by_month,
        sort=False if by_month else "-spend",
    )
    with st.expander("Table"):
        st.dataframe(
            rows,
            column_config={"spend": st.column_config.NumberColumn(format="localized")},
        )


def spend_page() -> None:
    # The period the data covers, in whole months.
    months = [r["month"] for r in records(get("/spend", by="month"))]
    if not months:
        st.info("No data yet. Run `python -m procurex.data` to load it.")
        return
    first = date.fromisoformat(f"{months[0]}-01")
    year, month = map(int, months[-1].split("-"))
    last = date(year, month, monthrange(year, month)[1])
    period = st.date_input(
        "Order dates", (first, last), min_value=first, max_value=last
    )
    if len(period) != 2:  # the second date is not picked yet
        return
    st.subheader("Spend per month")
    spend_chart("month", *period)
    for by, title, top in (
        ("department", "Spend per department", None),
        ("category", "Spend per category", None),
        ("supplier", "Top 10 suppliers", 10),
    ):
        st.subheader(title)
        spend_chart(by, *period, top=top)


def anomalies_page() -> None:
    limit = st.slider("Orders to show", 10, 500, 50, step=10)
    result = get("/anomalies", limit=limit)
    if not result["rows"]:
        st.info("No flagged orders. Run `python -m procurex.ml` to score them.")
        return
    st.caption(
        'Highest score first. A flag means "worth checking", not proven fraud.'
        + (" More orders are flagged than shown." if result["truncated"] else "")
    )
    money = st.column_config.NumberColumn("total (THB)", format="localized")
    rows = [r | {"total": float(r["total"])} for r in records(result)]
    st.dataframe(rows, column_config={"total": money}, hide_index=True)


st.set_page_config(page_title="ProcureX", layout="wide")
page = st.navigation(
    [
        st.Page(chat_page, title="Chat"),
        st.Page(spend_page, title="Spend"),
        st.Page(anomalies_page, title="Anomalies"),
    ]
)
st.title("ProcureX")
st.caption("All data is synthetic.")
page.run()
