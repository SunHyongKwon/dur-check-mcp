import asyncio, sys
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async def main(url):
    async with streamablehttp_client(url) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print([t.name for t in tools.tools])
            res = await s.call_tool("check_medications", {"drug_names": ["리피토", "케토코나졸", "타이레놀", "판콜에이"], "age": 78})
            print(res.content[0].text[:600])

asyncio.run(main(sys.argv[1]))
