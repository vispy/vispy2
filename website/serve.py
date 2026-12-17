"""Loopback-only preview of the static site. Never expose a checkout."""

import argparse
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


def assets(site):
    names = set(
        (
            "index.html app.js style.css mark.svg editor.css manrope.woff2 "
            "inter.woff2 jetbrains-mono.woff2 LICENSE-matplotlib.txt notices.txt catalog.json live.json native.json api.json performance.json benchmarks.zip extra.css "
            "engine/index.html engine/style.css engine/editor.js engine/worker.js engine/runtime.js "
            "engine/libdatoviz.so engine/packages.zip engine/templates.json "
            "engine/pyodide/pyodide-lock.json engine/pyodide/python_stdlib.zip "
            "engine/pyodide/pyodide.mjs engine/pyodide/pyodide.asm.mjs engine/pyodide/pyodide.asm.wasm"
        ).split()
    )
    names.update(
        "engine/drp2/" + f + ".js"
        for f in ("command_metadata", "context", "device", "packet", "webgpu")
    )
    names.update("samples/" + mode + ".webp" for mode in ("gsp", "vispy2", "datoviz"))
    for asset in ("plotting-workflows.md", "first.webp", "first.bin.gz", "first.bin.br", "first.json"):
        if (site / asset).is_file():
            names.add(asset)
    if (site / "native.json").exists():
        names.update(
            "samples/" + item["id"] + ".webp"
            for item in json.loads((site / "native.json").read_text())
        )
    db = json.loads((site / "catalog.json").read_text())
    for key in db["scripts"]:
        names.add("scripts/" + key.replace("/", "--") + ".py")
    for item in db["figures"]:
        if ref := item.get("reference"):
            names.update(("plots/" + ref, "thumbs/" + ref + ".webp"))
        if native := item.get("native"):
            names.add("plots/" + native)
    packages = json.loads((site / "engine/pyodide/pyodide-lock.json").read_text())["packages"]
    todo = ["numpy", "matplotlib", "requests", "platformdirs"]
    while todo:
        package = packages[todo.pop()]
        asset = "engine/pyodide/" + package["file_name"]
        if asset not in names:
            names.add(asset)
            todo.extend(package["depends"])
    return names


class Preview(SimpleHTTPRequestHandler):
    def send_head(self):
        if self.headers.get("Host") not in {
            f"{host}:{self.server.server_port}" for host in ("127.0.0.1", "localhost")
        }:
            self.send_error(403)
            return None
        name = unquote(urlsplit(self.path).path)[1:]
        if name in ("", "engine/"):
            name += "index.html"
        path = Path(self.directory) / name
        if name not in self.server.assets or path.resolve() != path:
            self.send_error(404)
            return None
        self.encoding_br = name == "first.bin.br"
        return super().send_head()

    def list_directory(self, path):
        self.send_error(404)
        return None

    def end_headers(self):
        if urlsplit(self.path).path == "/first.bin.br" and getattr(self, "encoding_br", False):
            self.send_header("Content-Encoding", "br")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; connect-src 'self' data:; script-src 'self' 'wasm-unsafe-eval'; "
            "style-src 'self' 'unsafe-inline'; worker-src 'self' blob:; img-src 'self' blob: data:; "
            "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'",
        )
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("--port", default=18320, type=int)
    args = parser.parse_args()
    site = args.site.resolve()
    with ThreadingHTTPServer(
        ("127.0.0.1", args.port), partial(Preview, directory=str(site))
    ) as server:
        server.assets = assets(site)
        server.serve_forever()
