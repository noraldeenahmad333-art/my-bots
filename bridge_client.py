import asyncio
import aiohttp


async def dashboard_loop(
    url: str,
    api_key: str,
    bot_name: str,
    meta_fn,
    handler_fn,
    interval: int = 15,
):
    headers = {"x-api-key": api_key}
    base = url.rstrip("/")
    async with aiohttp.ClientSession() as session:
        while True:
            try:
                payload = {"bot_name": bot_name, "online": True, "meta": meta_fn()}
                async with session.post(f"{base}/api/heartbeat", json=payload, headers=headers, timeout=10) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        for item in data.get("commands", []):
                            await handler_fn(item)
            except Exception:
                pass
            await asyncio.sleep(interval)
