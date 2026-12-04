import asyncio

from fastapi import HTTPException


async def read_upload(request, limit, media):
    received_type = request.headers.get("Content-Type", "").split(";", 1)[0].lower()
    if received_type not in media:
        raise HTTPException(415, "Unsupported media format.")
    data = bytearray()
    try:
        async with asyncio.timeout(60):
            async for chunk in request.stream():
                if len(data) + len(chunk) > limit:
                    raise HTTPException(413, "Upload exceeds the size limit.")
                data.extend(chunk)
    except TimeoutError:
        raise HTTPException(408, "Upload timed out.") from None
    if not data:
        raise HTTPException(422, "Upload a nonempty file.")
    return bytes(data)
