import asyncio
import re
import httpx


async def main() -> None:
    async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
        r = await client.get("https://lmarena.ai/")
        print("HOME status", r.status_code)
        js_urls = re.findall(r'/(?:_next/static/chunks/[^"\']+\.js(?:\?[^"\']*)?)', r.text)
        js_urls = ["https://lmarena.ai" + u for u in sorted(set(js_urls))]
        print(f"Found {len(js_urls)} JS URLs")

        api_strings: set[str] = set()
        url_strings: set[str] = set()

        for url in js_urls:
            try:
                jr = await client.get(url)
                if jr.status_code != 200:
                    continue
                text = jr.text
                # Common API path patterns
                for m in re.findall(r"/api/[a-zA-Z0-9/_\-]+", text):
                    api_strings.add(m)
                for m in re.findall(r"/v\d+/[a-zA-Z0-9/_\-]+", text):
                    api_strings.add(m)
                # Full URLs mentioning api, chat, conversation, models
                for m in re.findall(r"https?://[a-zA-Z0-9.\-/_]+(?:api|chat|conversation|model)[a-zA-Z0-9.\-/_]*", text):
                    url_strings.add(m)
                # fetch("...") / axios.get("...") targets
                for m in re.findall(r'(?:fetch|axios\.\w+|request)\(["\']([^"\']{10,200})["\']', text):
                    url_strings.add(m)
            except Exception:
                pass

        print("API-like strings found:")
        for f in sorted(api_strings):
            print(" ", f)
        print("\nURL/fetch targets found:")
        for f in sorted(url_strings)[:100]:
            print(" ", f)


if __name__ == "__main__":
    asyncio.run(main())
