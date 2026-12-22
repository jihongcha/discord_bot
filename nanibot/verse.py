"""Asynchronous, bounded Bible.org verse-of-the-day adapter."""
import json
import aiohttp

VERSE_URL = "https://labs.bible.org/api/?passage=votd&type=json"
MAX_BYTES = 64_000


def format_verse(payload: object) -> str:
    if not isinstance(payload, list) or not 1 <= len(payload) <= 25:
        raise ValueError("Unexpected verse response.")
    parts = []
    for item in payload:
        if not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in ("bookname", "chapter", "verse", "text")):
            raise ValueError("Unexpected verse response.")
        parts.append(f"{item['bookname']} {item['chapter']}:{item['verse']} — {item['text']}")
    result = "\n".join(parts)
    if not result.strip() or len(result) > 1800:
        raise ValueError("Unexpected verse response.")
    return result


async def fetch_verse(session_factory=aiohttp.ClientSession) -> str | None:
    try:
        async with session_factory(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.get(VERSE_URL, allow_redirects=False) as response:
                if response.status != 200:
                    return None
                body = bytearray()
                async for chunk in response.content.iter_chunked(4096):
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        return None
                return format_verse(json.loads(body))
    except (aiohttp.ClientError, TimeoutError, ValueError, UnicodeError):
        return None
