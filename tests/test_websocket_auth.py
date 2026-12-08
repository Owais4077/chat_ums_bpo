import asyncio
import json
import os
import unittest
import urllib.request

import websockets


BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")
WS_URL = os.getenv("WS_URL", "ws://127.0.0.1:8000/ws")


def admin_token():
    request = urllib.request.Request(
        f"{BASE_URL}/api/login",
        data=json.dumps(
            {
                "email": os.environ["ADMIN_EMAIL"],
                "password": os.environ["ADMIN_PASSWORD"],
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read())["token"]


@unittest.skipUnless(os.getenv("ADMIN_EMAIL"), "requires the app container environment")
class WebSocketAuthTests(unittest.TestCase):
    def test_authenticates_without_a_token_in_the_websocket_url(self):
        async def authenticate():
            async with websockets.connect(WS_URL, open_timeout=10) as socket:
                await socket.send(json.dumps({"type": "auth", "token": admin_token()}))
                return json.loads(await asyncio.wait_for(socket.recv(), timeout=10))

        event = asyncio.run(authenticate())
        self.assertEqual(event["type"], "presence")


if __name__ == "__main__":
    unittest.main()
