import asyncio
import json
import urllib.request
import webbrowser

import uvicorn

from server import app, data, halt

flag = data / "stop"
url = "http://127.0.0.1:8765/"


def ready():
    try:
        with urllib.request.urlopen(url + "api/ready", timeout=1) as r:
            return (
                json.load(r)["version"] == "2.1.0"
                and b"AudioExtract" in urllib.request.urlopen(url, timeout=2).read()
            )
    except (OSError, ValueError, KeyError):
        return False


async def main():
    if ready():
        webbrowser.open(url)
        return
    import socket

    with socket.socket() as check:
        if check.connect_ex(("127.0.0.1", 8765)) == 0:
            raise SystemExit("Port 8765 occupied. Stop the previous instance first.")
    flag.unlink(missing_ok=True)
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=8765, loop="asyncio")
    )

    async def monitor():
        while not server.started:
            await asyncio.sleep(0.2)
        if await asyncio.to_thread(ready):
            webbrowser.open(url)
        while not flag.exists():
            await asyncio.sleep(0.5)
        flag.unlink(missing_ok=True)
        await halt()
        server.should_exit = True

    watcher = asyncio.create_task(monitor())
    await server.serve()
    watcher.cancel()


if __name__ == "__main__":
    asyncio.run(main())
