"""Print an HTML file to PDF with headless Chrome (DevTools protocol).

Chrome lays out the pages (CSS @page size, margins and page-number boxes) and
writes a tagged PDF with a bookmark outline built from the headings.
"""
from __future__ import annotations

import base64
import json
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Tab:
    def __init__(self, ws_url: str):
        from websockets.sync.client import connect
        self.ws = connect(ws_url, max_size=None, open_timeout=20)
        self.n = 0
        self.events: list[dict] = []

    def call(self, method: str, timeout: float = 120.0, **params) -> dict:
        self.n += 1
        my = self.n
        self.ws.send(json.dumps({"id": my, "method": method, "params": params}))
        end = time.monotonic() + timeout
        while True:
            msg = json.loads(self.ws.recv(timeout=max(0.1, end - time.monotonic())))
            if msg.get("id") == my:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            self.events.append(msg)

    def wait_event(self, name: str, timeout: float = 60.0) -> dict:
        for i, ev in enumerate(self.events):
            if ev.get("method") == name:
                return self.events.pop(i)
        end = time.monotonic() + timeout
        while True:
            msg = json.loads(self.ws.recv(timeout=max(0.1, end - time.monotonic())))
            if msg.get("method") == name:
                return msg
            self.events.append(msg)

    def close(self) -> None:
        self.ws.close()


def print_pdf(html_path: Path, pdf_path: Path, chrome: str = CHROME) -> dict:
    if not Path(chrome).exists():
        raise SystemExit(f"Google Chrome not found at {chrome}")
    port = _free_port()
    profile = tempfile.mkdtemp(prefix="fairfare-guide-chrome-")
    proc = subprocess.Popen(
        [chrome, "--headless=new", f"--remote-debugging-port={port}", "--no-first-run",
         "--no-default-browser-check", "--disable-extensions", "--hide-scrollbars",
         f"--user-data-dir={profile}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tab = None
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/json/version", timeout=1).read()
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("Chrome did not start")
        req = urllib.request.Request(base + "/json/new?about:blank", method="PUT")
        target = json.loads(urllib.request.urlopen(req, timeout=10).read())
        tab = _Tab(target["webSocketDebuggerUrl"])
        tab.call("Page.enable")
        tab.call("Runtime.enable")
        tab.call("Page.navigate", url=Path(html_path).resolve().as_uri())
        tab.wait_event("Page.loadEventFired", timeout=60)
        ready = tab.call("Runtime.evaluate", awaitPromise=True, returnByValue=True, expression=(
            "document.fonts.ready.then(() => Promise.all([...document.images].map(i => "
            "i.complete ? 1 : new Promise(r => { i.onload = r; i.onerror = r; }))))"
            ".then(() => ({fonts: [...document.fonts].filter(f => f.status === 'loaded').length,"
            " images: document.images.length,"
            " broken: [...document.images].filter(i => !i.naturalWidth).map(i => i.src)}))"))
        info = ready.get("result", {}).get("value", {})
        res = tab.call("Page.printToPDF", timeout=300, printBackground=True,
                       preferCSSPageSize=True, displayHeaderFooter=False,
                       generateDocumentOutline=True, generateTaggedPDF=True)
        data = base64.b64decode(res["data"])
        Path(pdf_path).write_bytes(data)
        info["bytes"] = len(data)
        return info
    finally:
        if tab is not None:
            try:
                tab.close()
            except Exception:
                pass
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)
