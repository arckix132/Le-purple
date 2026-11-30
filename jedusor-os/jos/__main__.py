import os
import webbrowser
import threading

import uvicorn


def main() -> None:
    host = os.environ.get("JOS_HOST", "127.0.0.1")
    port = int(os.environ.get("JOS_PORT", "7777"))
    if os.environ.get("JOS_OPEN", "1") == "1":
        threading.Timer(1.2, lambda: webbrowser.open(f"http://{host}:{port}")).start()
    uvicorn.run("jos.app:app", host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
