from typing import Any

import httpx


async def web_search(query: str, api_key: str | None) -> list[dict[str, Any]]:
    if not api_key:
        return []
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(
            "https://api.tavily.com/search",
            json={"api_key": api_key, "query": query, "max_results": 5, "search_depth": "basic"},
        )
        response.raise_for_status()
        payload = response.json()
    return [
        {
            "title": item.get("title", ""),
            "url": item.get("url"),
            "content": item.get("content", ""),
        }
        for item in payload.get("results", [])
    ]
