"""The MCP tools, called through an in-memory MCP client."""

import asyncio
import json

import pytest
from alembic import command
from mcp import Client
from sqlalchemy import create_engine

from procurex import data, mcp_server
from procurex.config import Settings


@pytest.fixture(scope="module")
def server(alembic_config):
    command.upgrade(alembic_config, "head")
    owner = create_engine(Settings().owner_database_url)
    truth = data.generate(n_pos=200)
    data.load(owner, data.clean(truth)[0] | {"anomaly_labels": truth["anomaly_labels"]})
    owner.dispose()
    mcp_server._engine.cache_clear()  # pick up the test database
    yield mcp_server.mcp
    mcp_server._engine().dispose()
    mcp_server._engine.cache_clear()


def call(server, name: str, **arguments):
    async def run():
        async with Client(server) as client:
            return await client.call_tool(name, arguments)

    return asyncio.run(run())


def test_lists_exactly_the_three_tools(server):
    async def run():
        async with Client(server) as client:
            return await client.list_tools()

    names = {tool.name for tool in asyncio.run(run()).tools}
    assert names == {"list_schema", "run_sql", "get_anomalies"}


def test_each_tool_returns_data(server):
    assert "suppliers" in call(server, "list_schema").structured_content
    result = call(server, "run_sql", sql="SELECT count(*) FROM purchase_orders")
    assert json.loads(result.content[0].text)["rows"][0][0] > 0
    result = call(server, "get_anomalies")
    assert not result.is_error
    assert "rows" in json.loads(result.content[0].text)


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("DELETE FROM suppliers", "exactly one SELECT"),
        ("SELECT * FROM eval.anomaly_labels", "table is not allowed"),
        ("SELECT set_config('statement_timeout', '0', false)", "function is not"),
    ],
)
def test_the_sql_guard_applies(server, sql, reason):
    result = call(server, "run_sql", sql=sql)
    assert result.is_error
    assert reason in result.content[0].text


def test_connects_as_the_read_only_role(server):
    with mcp_server._engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT current_user").scalar() == "procurex_agent"
