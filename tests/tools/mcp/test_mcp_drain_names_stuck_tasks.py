"""The MCP loop drain names the tasks that ignored cancellation."""

import asyncio

import pytest

from tools.mcp.runtime import _drain_mcp_loop_tasks


@pytest.mark.asyncio
async def test_drain_warning_names_the_stuck_task(caplog):
    gate = asyncio.Event()

    async def cancellation_resistant():
        while not gate.is_set():
            try:
                await gate.wait()
            except asyncio.CancelledError:
                pass

    task = asyncio.create_task(cancellation_resistant())
    await asyncio.sleep(0)
    await _drain_mcp_loop_tasks(timeout=0.05)
    gate.set()
    await task

    assert any("still pending after" in r.getMessage() and "cancellation_resistant" in r.getMessage()
               for r in caplog.records)
