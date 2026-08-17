#!/usr/bin/env python3
"""Test script to verify the LM Arena Bridge model responds correctly."""

import asyncio
import json
import aiohttp

BASE_URL = "http://localhost:8000"

# The X-Session-Id you provided (used literally as the session ID string)
SESSION_ID = (
    "base64-eyJhY2Nlc3NfdG9rZW4iOiJleUpoYkdjaU9pSkZVekkxTmlJc0ltdHBaQ0k2SWpBNVlUSTNPVFl6"
    "TFRjek5tWXROR00wWmkwNU5HSXlMV0ptWXpSaU1XSTJNV1k0T0NJc0luUjVjQ0k2SWtwWFZDSjkuZXlKcGMzTWlPaUpv"
    "ZEhSd2N6b3ZMMmgxYjJkNmIyVnhlbU55WkhacmQzUjJiMlJwTG5OMWNHRmlZWE5sTG1OdkwyRjFkR2d2ZGpFaUxDSnpk"
    "V0lpT2lJd1pEQmlNR0kxWlMwME1tSTVMVFJtTURJdFltSTBOQzFpWm1NNU1UYzNZbUl3TldFaUxDSmhkV1FpT2lKaGRY"
    "Um9aVzUwYVdOaGRHVmtJaXdpWlhod0lqb3hOemd4T1RNMk5qYzVMQ0pwWVhRaU9qRTNPREU1TXpNd056a3NJbVZ0WVds"
    "c0lqb2ljM1Z5YVd4cmRXMWhjbkJoYzJsQVoyMWhhV3d1WTI5dElpd2ljR2h2Ym1VaU9pSWlMQ0poY0hCZmJXVjBZV1Jo"
    "ZEdFaU9uc2ljSEp2ZG1sa1pYSWlPaUpuYjI5bmJHVWlMQ0p3Y205MmFXUmxjbk1pT2xzaVoyOXZaMnhsSWwxOUxDSjFj"
    "MlZ5WDIxbGRHRmtZWFJoSWpwN0ltRjJZWFJoY2w5MWNtd2lPaUpvZEhSd2N6b3ZMMnhvTXk1bmIyOW5iR1YxYzJWeVky"
    "OXVkR1Z1ZEM1amIyMHZZUzlCUTJjNGIyTk1RVkozUkU1Q2NYUndOR0Y1U3pKckxUTlpjVkpSVjNnMWFYYzVZalJaWmpW"
    "a1dtb3lPRTlvT0RGT1ZtSm9SV3htTmoxek9UWXRZeUlzSW1WdFlXbHNJam9pYzNWeWFXeHJkVzFoY25CaGMybEFaMjFo"
    "YVd3dVkyOXRJaXdpWlcxaGFXeGZkbVZ5YVdacFpXUWlPblJ5ZFdVc0ltWjFiR3hmYm1GdFpTSTZJbE5CU0VsTVVFRlRT"
    "U0lzSW1sa0lqb2lNREU1WW1Ga05HTXROakZpWlMwM1lqSTJMV0k1TURndE5qQTJNbUZqWmpSalpHSmtJaXdpYVhOeklq"
    "b2lhSFIwY0hNNkx5OWhZMk52ZFc1MGN5NW5iMjluYkdVdVkyOXRJaXdpYkdGemRGOXNhVzVyWldSZmMzVndZV0poYzJW"
    "ZmRYTmxjbDlwWkNJNkltVmtORGswT0RKbUxUVmxZVFF0TkRaa1pDMDVZMk5tTFdVM09USTJObVkxWkdFNVlpSXNJbTVo"
    "YldVaU9pSlRRVWhKVEZCQlUwa2lMQ0p3YUc5dVpWOTJaWEpwWm1sbFpDSTZabUZzYzJVc0luQnBZM1IxY21VaU9pSm9k"
    "SFJ3Y3pvdkwyeG9NeTVuYjI5bmJHVjFjMlZ5WTI5dWRHVnVkQzVqYjIwdllTOUJRMmM0YjJOTVFWSjNSRTVDY1hSd05H"
    "RjVTekpyTFROWmNWSlJWM2cxYVhjNVlqUlpaalZrV21veU9FOW9PREZPVm1Kb1JXeG1OajF6T1RZdFl5SXNJbkJ5YjNa"
    "cFpHVnlYMmxrSWpvaU1UQTNOelV6TlRJNE9EWTVOVEE1TlRFMk5Ua3hJaXdpYzNWaUlqb2lNVEEzTnpVek5USTRPRFk1"
    "TlRBNU5URTJOVGt4SW4wc0luSnZiR1VpT2lKaGRYUm9aVzUwYVdOaGRHVmtJaXdpWVdGc0lqb2lZV0ZzTVNJc0ltRnRj"
    "aUk2VzNzaWJXVjBhRzlrSWpvaWIyRjFkR2dpTENKMGFXMWxjM1JoYlhBaU9qRTNPREUyTWpjNE5EVjlYU3dpYzJWemMy"
    "bHZibDlwWkNJNklqUXpNVE01WW1Jd0xXRTNOVEV0TkRKak5pMDRNREUwTFRJNFkyTTBZMlEwT0dVME5DSXNJbWx6WDJG"
    "dWIyNTViVzkxY3lJNlptRnNjMlY5"
)


async def test_models():
    print("=== Testing /v1/models ===")
    async with aiohttp.ClientSession() as session:
        async with session.get(
            f"{BASE_URL}/v1/models",
            headers={"X-Session-Id": SESSION_ID, "Content-Type": "application/json"},
        ) as response:
            print(f"Status: {response.status}")
            try:
                data = await response.json()
                print(f"Response: {json.dumps(data, indent=2)}")
            except Exception as exc:
                print(f"Error parsing response: {exc}")
                text = await response.text()
                print(f"Raw response: {text[:500]}")


async def test_chat_completion_direct():
    print("\n=== Testing /v1/chat/completions (no auth) ===")
    payload = {
        "model": "auto",
        "messages": [
            {"role": "user", "content": "What is the capital of France?"}
        ],
        "max_tokens": 100,
        "temperature": 0.7,
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"{BASE_URL}/v1/chat/completions",
            headers={"Content-Type": "application/json"},
            json=payload,
        ) as response:
            print(f"Status: {response.status}")
            try:
                if response.status == 200:
                    data = await response.json()
                    print(f"Response: {json.dumps(data, indent=2)}")
                else:
                    text = await response.text()
                    print(f"Error response: {text[:500]}")
            except Exception as exc:
                print(f"Error parsing response: {exc}")
                text = await response.text()
                print(f"Raw response: {text[:500]}")


async def test_chat_completion_with_session():
    print(f"\n=== Testing /v1/chat/completions with X-Session-Id ===")
    payload = {
        "model": "auto",
        "messages": [{"role": "user", "content": "What is the capital of France?"}],
        "max_tokens": 100,
        "temperature": 0.7,
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"{BASE_URL}/v1/chat/completions",
            headers={
                "X-Session-Id": SESSION_ID,
                "Content-Type": "application/json",
            },
            json=payload,
        ) as response:
            print(f"Status: {response.status}")
            try:
                if response.status == 200:
                    data = await response.json()
                    print(f"Response: {json.dumps(data, indent=2)}")
                else:
                    text = await response.text()
                    print(f"Error response: {text[:500]}")
            except Exception as exc:
                print(f"Error parsing response: {exc}")
                text = await response.text()
                print(f"Raw response: {text[:500]}")


async def main():
    await test_models()
    await test_chat_completion_direct()
    await test_chat_completion_with_session()


if __name__ == "__main__":
    asyncio.run(main())
