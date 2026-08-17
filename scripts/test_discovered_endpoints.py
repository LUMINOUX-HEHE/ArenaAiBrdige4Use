import asyncio
import os
import httpx

async def main():
    auth = os.environ.get("LMA_ARENA_AUTH_PROD_V1_0")
    cf = os.environ.get("LMA_CF_CLEARANCE")
    if not auth or not cf:
        print("Missing cookies")
        return

    cookie = f"arena-auth-prod-v1.0={auth}; cf_clearance={cf}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json",
        "Cookie": cookie,
        "Referer": "https://lmarena.ai/",
        "Origin": "https://lmarena.ai",
    }

    async with httpx.AsyncClient(headers=headers, follow_redirects=True, timeout=30) as client:
        for url in [
            "https://lmarena.ai/api/me",
            "https://lmarena.ai/api/v2/",
            "https://lmarena.ai/api/health/route",
            "https://lmarena.ai/nextjs-api/auto-modality",
            "https://lmarena.ai/nextjs-api/stream/create-evaluation",
        ]:
            try:
                r = await client.get(url)
                print(f"GET {url} -> {r.status_code}")
                print(r.text[:300])
                print()
            except Exception as exc:
                print(f"GET {url} -> ERROR: {exc}")

if __name__ == "__main__":
    asyncio.run(main())
