import asyncio
import inspect
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent
from tenacity import (
    AsyncRetrying,
    before_sleep_log,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from travel_agent.config.settings import MCPServerConfig, Settings, get_settings

logger = logging.getLogger(__name__)

ToolFallback = Callable[[], Any | Awaitable[Any]]
ToolInvoker = Callable[[MCPServerConfig, str, dict[str, Any], float], Awaitable[Any]]


class MCPError(RuntimeError):
    """Base exception for MCP integration failures."""


class MCPTransientError(MCPError):
    """An MCP invocation failed and may succeed on retry."""


class MCPCircuitOpenError(MCPError):
    """The server has exceeded its recent failure threshold."""


class _Circuit:
    def __init__(self, threshold: int, reset_seconds: float) -> None:
        self.threshold = threshold
        self.reset_seconds = reset_seconds
        self.failures = 0
        self.opened_at: float | None = None

    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if time.monotonic() - self.opened_at >= self.reset_seconds:
            self.failures = 0
            self.opened_at = None
            return False
        return True

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = time.monotonic()


class MCPManager:
    """Calls configured stdio MCP servers with timeouts, retries, and fallbacks."""

    def __init__(
        self,
        settings: Settings | None = None,
        invoker: ToolInvoker | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._invoker = invoker or self._invoke_stdio
        self._circuits: dict[str, _Circuit] = {}

    async def call_tool(
        self,
        server: str,
        tool: str,
        arguments: dict[str, Any],
        fallback: ToolFallback | None = None,
    ) -> Any:
        config = self.settings.mcp_servers.get(server)
        if config is None:
            if fallback is not None:
                logger.info(
                    "MCP server is not configured; using fallback",
                    extra={"server": server, "tool": tool},
                )
                return await self._run_fallback(fallback)
            raise MCPError(f"MCP server '{server}' is not configured.")

        circuit = self._circuits.setdefault(
            server,
            _Circuit(
                self.settings.mcp_circuit_failures,
                self.settings.mcp_circuit_reset_seconds,
            ),
        )
        if circuit.is_open():
            logger.warning("MCP circuit is open", extra={"server": server, "tool": tool})
            if fallback is not None:
                return await self._run_fallback(fallback)
            raise MCPCircuitOpenError(f"MCP server '{server}' is temporarily unavailable.")

        started = time.monotonic()
        try:
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(self.settings.mcp_retries + 1),
                wait=wait_exponential(multiplier=0.25, min=0.25, max=2),
                retry=retry_if_exception_type(MCPTransientError),
                before_sleep=before_sleep_log(logger, logging.WARNING),
                reraise=True,
            ):
                with attempt:
                    result = await self._invoke_with_timeout(
                        config,
                        tool,
                        arguments,
                        config.timeout_seconds or self.settings.mcp_timeout_seconds,
                    )
            circuit.record_success()
            logger.info(
                "MCP tool completed",
                extra={
                    "server": server,
                    "tool": tool,
                    "duration_ms": round((time.monotonic() - started) * 1000),
                },
            )
            return result
        except Exception as exc:
            circuit.record_failure()
            logger.warning(
                "MCP tool failed",
                extra={"server": server, "tool": tool},
                exc_info=exc,
            )
            if fallback is not None:
                return await self._run_fallback(fallback)
            if isinstance(exc, MCPError):
                raise
            raise MCPTransientError(
                f"MCP tool '{tool}' on server '{server}' failed after retries."
            ) from exc

    @staticmethod
    async def _run_fallback(fallback: ToolFallback) -> Any:
        result = fallback()
        if inspect.isawaitable(result):
            return await result
        return result

    async def _invoke_with_timeout(
        self,
        config: MCPServerConfig,
        tool: str,
        arguments: dict[str, Any],
        timeout_seconds: float,
    ) -> Any:
        try:
            return await asyncio.wait_for(
                self._invoker(config, tool, arguments, timeout_seconds),
                timeout=timeout_seconds,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise MCPTransientError(f"MCP tool '{tool}' call failed.") from exc

    @staticmethod
    async def _invoke_stdio(
        config: MCPServerConfig,
        tool: str,
        arguments: dict[str, Any],
        timeout_seconds: float,
    ) -> Any:
        server_params = StdioServerParameters(
            command=config.command,
            args=config.args,
            env=config.env or None,
        )
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await asyncio.wait_for(
                    session.call_tool(tool, arguments),
                    timeout=timeout_seconds,
                )
        if result.is_error:
            message = "; ".join(
                block.text for block in result.content if isinstance(block, TextContent)
            )
            raise MCPTransientError(message or f"MCP tool '{tool}' returned an error.")
        if result.structured_content is not None:
            return result.structured_content
        content = [block.text for block in result.content if isinstance(block, TextContent)]
        if len(content) == 1:
            try:
                return json.loads(content[0])
            except json.JSONDecodeError:
                return content[0]
        return content
