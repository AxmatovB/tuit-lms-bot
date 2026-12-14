"""Yengil health-check HTTP server (Docker port 4013).

GET /        -> 200 {"status":"ok", ...}
GET /health  -> DB ping bilan; DB ishlamasa 503.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time

from . import db

logger = logging.getLogger(__name__)
_started = time.time()
_server: asyncio.base_events.Server | None = None


def _response(writer: asyncio.StreamWriter, status: int, body: dict) -> None:
    payload = json.dumps(body, ensure_ascii=False).encode()
    reasons = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 404: "Not Found",
               405: "Method Not Allowed", 413: "Payload Too Large", 503: "Service Unavailable"}
    writer.write(
        f"HTTP/1.1 {status} {reasons.get(status, 'OK')}\r\n"
        "Content-Type: application/json; charset=utf-8\r\n"
        f"Content-Length: {len(payload)}\r\nConnection: close\r\n\r\n".encode() + payload
    )


async def _health() -> tuple[int, dict]:
    status, body = 200, {"status": "ok", "service": "tuit-lms-bot",
                         "uptime_seconds": int(time.time() - _started)}
    try:
        pool = await db._get_pool()
        async with pool.acquire(timeout=3) as conn:
            await conn.fetchval("SELECT 1")
        body["db"] = "ok"
        body["db_pool_size"] = pool.get_size()
        body["db_pool_idle"] = pool.get_idle_size()
    except Exception:
        status, body["status"], body["db"] = 503, "degraded", "error"
    return status, body


async def _handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
        lines = head.decode("latin-1").split("\r\n")
        method, path = (lines[0].split(" ") + ["", ""])[:2]
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        path = path.split("?", 1)[0]
        if path in ("/", "/health") and method == "GET":
            status, body = await _health()
        else:
            status, body = 404, {"error": "not found", "endpoints": ["GET /health"]}
        _response(writer, status, body)
        await writer.drain()
    except Exception:
        pass
    finally:
        writer.close()


async def start(port: int) -> None:
    global _server
    if _server is None:
        _server = await asyncio.start_server(_handle, "0.0.0.0", port)
        logger.info("Health server listening on :%s", port)


async def stop() -> None:
    global _server
    if _server is not None:
        _server.close()
        _server = None
