import asyncio

import pytest
from starlette.websockets import WebSocketDisconnect

from main import ConnectionManager


def _token(client, auth_headers):
    return auth_headers["Authorization"].split(" ", 1)[1]


def test_ws_rejects_missing_or_bad_auth(client):
    for first in ["ping", '{"type": "auth", "token": "garbage"}', "not json"]:
        with client.websocket_connect("/ws/live") as ws:
            ws.send_text(first)
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_json()
            assert exc.value.code == 1008


def test_ws_authenticated_client_gets_pong_and_broadcasts(client, auth_headers):
    with client.websocket_connect("/ws/live") as ws:
        ws.send_json({"type": "auth", "token": _token(client, auth_headers)})
        assert ws.receive_json() == {"type": "auth_ok"}
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}
        # Any logged HTTP request is broadcast to authenticated clients.
        client.get("/auth/me", headers=auth_headers)
        msg = ws.receive_json()
        assert msg["type"] == "request" and msg["data"]["path"] == "/auth/me"


class _SlowSocket:
    def __init__(self):
        self.sent = []
        self.gate = asyncio.Event()

    async def send_json(self, data):
        await self.gate.wait()
        self.sent.append(data)


def test_slow_client_drops_oldest_without_blocking_broadcast():
    async def scenario():
        mgr = ConnectionManager()
        mgr.QUEUE_SIZE = 3
        slow = _SlowSocket()
        mgr.register(slow)
        for i in range(10):
            await asyncio.wait_for(mgr.broadcast({"n": i}), timeout=0.5)
        await asyncio.sleep(0)
        slow.gate.set()
        for _ in range(20):
            await asyncio.sleep(0)
        mgr.disconnect(slow)
        return [m["n"] for m in slow.sent]

    sent = asyncio.run(scenario())
    # The sender may already hold one early message; the rest are the newest.
    assert sent[-3:] == [7, 8, 9]
    assert len(sent) <= 4
