"""Tiny Chrome DevTools helper for testing: python tools/cdp.py <port> "<js expression>" """
import asyncio
import json
import sys

import aiohttp


async def main(port, expr):
    async with aiohttp.ClientSession() as s:
        async with s.get(f"http://127.0.0.1:{port}/json") as r:
            tabs = [t for t in await r.json() if t["type"] == "page"]
        async with s.ws_connect(tabs[0]["webSocketDebuggerUrl"], max_msg_size=0) as ws:
            await ws.send_json({"id": 1, "method": "Runtime.evaluate",
                                "params": {"expression": expr, "awaitPromise": True, "returnByValue": True,
                                           "userGesture": True}})
            while True:
                msg = json.loads((await ws.receive()).data)
                if msg.get("id") == 1:
                    print(json.dumps(msg.get("result", {}).get("result", {}).get("value", msg), ensure_ascii=False))
                    return


asyncio.run(main(sys.argv[1], sys.argv[2]))
