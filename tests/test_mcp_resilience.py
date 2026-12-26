import asyncio
from typing import Any

from travel_agent.config.settings import MCPServerConfig, Settings
from travel_agent.tools.mcp_manager import MCPManager


def _settings(*, retries: int = 2, failures: int = 3) -> Settings:
    return Settings(
        mcp_servers={"transport": MCPServerConfig(command="unused")},
        mcp_retries=retries,
        mcp_circuit_failures=failures,
        mcp_circuit_reset_seconds=60,
    )


def test_timed_out_call_retries_then_returns_provider_result() -> None:
    attempts = 0

    async def invoker(*args: Any) -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise TimeoutError("simulated timeout")
        return "live result"

    result = asyncio.run(MCPManager(_settings(), invoker).call_tool("transport", "search", {}))

    assert result == "live result"
    assert attempts == 3


def test_exhausted_retries_use_explicit_fallback() -> None:
    attempts = 0

    async def invoker(*args: Any) -> None:
        nonlocal attempts
        attempts += 1
        raise TimeoutError("simulated timeout")

    async def fallback() -> dict[str, bool]:
        return {"fallback": True}

    result = asyncio.run(
        MCPManager(_settings(retries=1), invoker).call_tool(
            "transport", "search", {}, fallback=fallback
        )
    )

    assert result == {"fallback": True}
    assert attempts == 2


def test_open_circuit_skips_provider_and_uses_fallback() -> None:
    attempts = 0

    async def invoker(*args: Any) -> None:
        nonlocal attempts
        attempts += 1
        raise TimeoutError("simulated timeout")

    async def fallback() -> str:
        return "offline"

    manager = MCPManager(_settings(retries=0, failures=1), invoker)

    async def call_twice() -> tuple[str, str]:
        return (
            await manager.call_tool("transport", "search", {}, fallback=fallback),
            await manager.call_tool("transport", "search", {}, fallback=fallback),
        )

    first, second = asyncio.run(call_twice())

    assert (first, second) == ("offline", "offline")
    assert attempts == 1
