"""Loopback-only preview of the static site. Never expose a checkout."""

import argparse
import gzip
import hashlib
import io
import json
import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


def assets(site):
    names = set(
        (
            "index.html app.js style.css lesson-playgrounds.css mark.svg favicon.svg editor.css manrope.woff2 "
            "inter.woff2 jetbrains-mono.woff2 LICENSE-matplotlib.txt notices.txt catalog.json live.json native.json api.json performance.json benchmarks.zip extra.css "
            "engine/index.html engine/style.css engine/editor.js engine/worker.js engine/runtime.js engine/motion.js "
            "engine/libdatoviz.so engine/packages.zip engine/templates.json "
            "engine/pyodide/pyodide-lock.json engine/pyodide/python_stdlib.zip "
            "engine/pyodide/pyodide.mjs engine/pyodide/pyodide.asm.mjs engine/pyodide/pyodide.asm.wasm"
        ).split()
    )
    names.update(
        "engine/drp2/" + f + ".js"
        for f in ("command_metadata", "context", "device", "packet", "webgpu")
    )
    names.update("lessons/lesson-" + name + ".png" for name in ("first", "lines", "panels", "image", "errors", "scene3d", "camera"))
    names.update("samples/" + mode + ".webp" for mode in ("gsp", "vispy2", "datoviz"))
    for asset in (
        "zoom-comparison.js",
        "zoom-comparison.css",
        "atlas-zoom.mp4",
        "atlas-zoom.webp",
        "plotting-workflows.md",
        "cookbook.md",
        "first-atlas.csv",
        "first-atlas-provenance.json",
        "first-light.bin.gz",
        "first-light.bin.br",
        "first-light.json",
        "first.webp",
        "first-light.webp",
        "first.bin.gz",
        "first.bin.br",
        "first.json",
    ):
        if (site / asset).is_file():
            names.add(asset)
    if (site / "native.json").exists():
        for item in json.loads((site / "native.json").read_text()):
            key = item["id"]
            if not key.isascii() or not key.isidentifier():
                raise ValueError(f"Invalid native scene ID {key!r}")
            names.add(f"samples/{key}.webp")
            if item.get("dataset") == "npz":
                names.add(f"data/{key}.npz")
    names.update(
        name.removesuffix(".webp") + "-light.webp"
        for name in list(names)
        if name.startswith("samples/") and name.endswith(".webp")
    )
    names.update(
        f"native-thumbs/{width}/" + name.removeprefix("samples/")
        for name in list(names)
        if name.startswith("samples/") and name.endswith(".webp")
        for width in (480, 960)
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
    manifest = site / "gsp/manifest.json"
    if manifest.is_file() and manifest.resolve() == manifest:
        for entry in json.loads(manifest.read_text()):
            path = Path(entry)
            if path.is_absolute() or ".." in path.parts or path.as_posix() != entry:
                raise ValueError(f"Invalid GSP document path {entry}")
            names.add("gsp/" + entry)
    return names


def snapshot_engine(site, names):
    """Freeze the worker dependency tree for the lifetime of this preview."""
    digest = hashlib.sha256()
    python_digest = hashlib.sha256()
    files = {}
    for name in sorted(names):
        if not (
            name.startswith("engine/pyodide/")
            or name in {"engine/worker.js", "engine/packages.zip", "engine/libdatoviz.so"}
        ):
            continue
        path = site / name
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"Invalid engine asset {name}")
        data = path.read_bytes()
        fingerprint = name.encode() + b"\0" + hashlib.sha256(data).digest()
        digest.update(fingerprint)
        if name.startswith("engine/pyodide/"):
            python_digest.update(fingerprint)
        compressed = None
        if path.suffix in {".wasm", ".so", ".mjs", ".js", ".json"}:
            compressed = gzip.compress(data, compresslevel=3, mtime=0)
        files[name] = data, compressed
    prefix = f"_runtime/{digest.hexdigest()}/"
    # Package edits need a new worker, but the interpreter and its wheels can
    # keep their cached URLs. Relative module imports use the final response URL.
    python_prefix = f"_python/{python_digest.hexdigest()}/"
    frozen = {prefix + name: body for name, body in files.items()}
    for name, body in files.items():
        if name.startswith("engine/pyodide/"):
            frozen[python_prefix + name] = body
    redirects = {"engine/worker.js": "/" + prefix + "engine/worker.js"}
    entry = "engine/pyodide/pyodide.mjs"
    if entry in files:
        redirects[prefix + entry] = "/" + python_prefix + entry
    for name in ("engine/libdatoviz.so", "engine/packages.zip"):
        if name in files:
            key = hashlib.sha256(files[name][0]).hexdigest()
            target = f"_asset/{key}/{name}"
            frozen[target] = frozen.pop(prefix + name)
            redirects[prefix + name] = "/" + target
    # The optional private dataset has its own version. Changing it must not
    # invalidate Pyodide, and its unversioned URL must always revalidate.
    atlas = site / "first-atlas.csv"
    if atlas.name in names and atlas.is_file() and atlas.resolve() == atlas:
        data = atlas.read_bytes()
        target = f"_asset/{hashlib.sha256(data).hexdigest()}/{atlas.name}"
        frozen[target] = data, gzip.compress(data, compresslevel=5, mtime=0)
        redirects[atlas.name] = "/" + target
    return frozen, redirects


def accepts_gzip(header):
    for entry in header.lower().split(","):
        coding, _, options = entry.strip().partition(";")
        if coding.strip() == "gzip":
            if not options:
                return True
            key, _, value = options.strip().partition("=")
            try:
                return key.strip() == "q" and 0 < float(value) <= 1
            except ValueError:
                return False
    return False


class Preview(SimpleHTTPRequestHandler):
    def send_head(self):
        if self.headers.get("Host") not in {
            f"{host}:{self.server.server_port}" for host in ("127.0.0.1", "localhost")
        }:
            self.send_error(403)
            return None
        name = unquote(urlsplit(self.path).path)[1:]
        if name in ("", "engine/") or (name.startswith("gsp/") and name.endswith("/")):
            name += "index.html"
        self.cache_control = "no-cache"
        self.encoding_br = False
        if hasattr(self.server, "snapshot"):
            files, redirects = self.server.snapshot
            if name in redirects:
                if name not in {"engine/worker.js", "first-atlas.csv"}:
                    self.cache_control = "private, max-age=31536000, immutable"
                self.send_response(307)
                self.send_header("Location", redirects[name])
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            if name in files:
                data, compressed = files[name]
                self.cache_control = "private, max-age=31536000, immutable"
                self.send_response(200)
                if compressed is not None:
                    self.send_header("Vary", "Accept-Encoding")
                    if accepts_gzip(self.headers.get("Accept-Encoding", "")):
                        data = compressed
                        self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Type", self.guess_type(name))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return io.BytesIO(data)
        path = Path(self.directory) / name
        if name not in self.server.assets or path.resolve() != path:
            self.send_error(404)
            return None
        self.encoding_br = name == "first.bin.br"
        # Last-Modified alone misses rebuilds within the same second.
        if not path.is_file():
            self.send_error(404)
            return None
        data = path.read_bytes()
        etag = '"' + hashlib.sha256(data).hexdigest() + '"'
        tags = self.headers.get("If-None-Match", "").split(",")
        fresh = any(tag.strip().removeprefix("W/") in {"*", etag} for tag in tags)
        # Browsers may probe a video with a two-byte request before playback.
        size = len(data)
        span = None
        video = name.endswith(".mp4")
        if video and not fresh and self.command == "GET" and self.headers.get("If-Range", etag) == etag:
            match = re.fullmatch(r"bytes=([0-9]{0,18})-([0-9]{0,18})", self.headers.get("Range", ""))
            if match and any(match.groups()):
                first, last = match.groups()
                start = int(first) if first else max(0, size - int(last))
                end = min(size - 1, int(last)) if first and last else size - 1
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return None
                span = f"bytes {start}-{end}/{size}"
                data = data[start : end + 1]
        self.send_response(304 if fresh else 206 if span else 200)
        if video:
            self.send_header("Accept-Ranges", "bytes")
        if span:
            self.send_header("Content-Range", span)
        self.send_header("ETag", etag)
        if not fresh:
            self.send_header("Content-Type", self.guess_type(name))
            self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        return None if fresh else io.BytesIO(data)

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
        self.send_header("Cache-Control", getattr(self, "cache_control", "no-cache"))
        super().end_headers()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("--port", default=18320, type=int)
    parser.add_argument(
        "--cache-engine",
        action="store_true",
        help="Freeze, compress and version worker assets in memory. Restart after engine changes.",
    )
    args = parser.parse_args()
    site = args.site.resolve()
    with ThreadingHTTPServer(
        ("127.0.0.1", args.port), partial(Preview, directory=str(site))
    ) as server:
        server.assets = assets(site)
        if args.cache_engine:
            server.snapshot = snapshot_engine(site, server.assets)
        server.serve_forever()
