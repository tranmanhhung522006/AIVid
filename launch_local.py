"""Explicit offline-first entry point; no cloud database or paid TTS credentials."""
import os
import threading
import time
import urllib.request
import webbrowser

def main():
    os.environ["APP_ENV"] = "local"
    for key in ("DATABASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL",
                "OPENAI_TTS_MODEL", "OPENAI_TTS_VOICE"):
        os.environ.pop(key, None)
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
    os.environ.setdefault("HF_HUB_DISABLE_IMPLICIT_TOKEN", "1")
    import uvicorn
    def open_browser():
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(60):
            try:
                with opener.open("http://127.0.0.1:8000/health", timeout=1):
                    webbrowser.open("http://127.0.0.1:8000/cinema/")
                    return
            except OSError:
                time.sleep(.5)
    threading.Thread(target=open_browser, daemon=True).start()
    uvicorn.run("app:app", host="127.0.0.1", port=8000, proxy_headers=False)

if __name__ == "__main__":
    main()
