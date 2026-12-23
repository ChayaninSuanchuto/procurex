"""REST API. Run with: uv run uvicorn procurex.api:app"""

from datetime import date
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Engine

from procurex import agent, providers, services

app = FastAPI(title="ProcureX")


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class ChatResponse(BaseModel):
    answer: str
    queries: list[agent.ToolRun]


@lru_cache
def get_engine() -> Engine:
    return services.readonly_engine()


@app.post("/chat")
def chat(
    request: ChatRequest,
    provider: Annotated[agent.Provider, Depends(providers.get_provider)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> ChatResponse:
    try:
        answer = agent.ask(provider, engine, request.question)
    except agent.ProviderError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return ChatResponse(answer=answer.text, queries=answer.tool_runs)


@app.get("/spend")
def spend(
    engine: Annotated[Engine, Depends(get_engine)],
    by: Literal["supplier", "department", "category", "month"] = "supplier",
    start: date | None = None,
    end: date | None = None,
) -> services.QueryResult:
    return services.spend(engine, by, start, end)


@app.get("/anomalies")
def anomalies(
    engine: Annotated[Engine, Depends(get_engine)],
    limit: Annotated[int, Query(ge=1, le=services.MAX_ROWS)] = 50,
) -> services.QueryResult:
    return services.get_anomalies(engine, limit)
