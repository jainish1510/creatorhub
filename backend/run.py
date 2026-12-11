"""Entry point: `python run.py` starts the local server on 127.0.0.1 only."""
import sys
import webbrowser
from threading import Timer

import uvicorn

from app.core.config import get_settings
from app.main import create_app

if __name__ == "__main__":
    s = get_settings()
    app = create_app(s)
    url = f"http://127.0.0.1:{s.port}/"
    if "--no-browser" not in sys.argv and not s.dev:
        Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"Creator Hub running at {url}  (local only; press Ctrl+C to stop)")
    uvicorn.run(app, host=s.host, port=s.port, log_level="warning")
