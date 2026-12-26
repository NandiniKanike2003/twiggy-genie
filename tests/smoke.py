import asyncio, httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async def main():
    base = "http://127.0.0.1:8000"
    t = httpx.post(base + "/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Pune"}).json()["token"]
    print("no token:", httpx.post(base + "/mcp", json={}).status_code)
    async with streamablehttp_client(base + "/mcp", headers={"Authorization": f"Bearer {t}"}) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            print([x.name for x in (await s.list_tools()).tools])
            res = await s.call_tool("search_restaurants", {"max_price": 300})
            print(res.isError, str(res.structuredContent)[:200])

asyncio.run(main())
