"""Loopback HTTP behavior for the optional versioned runtime."""

import gzip
from functools import partial
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import runpy
from threading import Thread

import pytest

serve = runpy.run_path(str(Path(__file__).parents[1] / "website" / "serve.py"))
Preview = serve["Preview"]
snapshot_engine = serve["snapshot_engine"]


@pytest.fixture
def preview(tmp_path):
    names = {
        "engine/worker.js",
        "engine/libdatoviz.so",
        "index.html",
        "first.bin.br",
        "atlas-zoom.mp4",
    }
    (tmp_path / "engine").mkdir()
    for name in names:
        (tmp_path / name).write_bytes(b"first")
    handler = partial(Preview, directory=str(tmp_path))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        server.assets = names
        server.snapshot = snapshot_engine(tmp_path, names)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()

        def request(path, method="GET", **headers):
            connection = HTTPConnection(*server.server_address, timeout=5)
            try:
                connection.request(method, path, headers=headers)
                response = connection.getresponse()
                return response.status, response.headers, response.read()
            finally:
                connection.close()

        try:
            yield server, request
        finally:
            server.shutdown()
            thread.join()


def test_runtime_revision(preview, tmp_path):
    server, request = preview
    status, headers, _ = request("/engine/worker.js")
    assert status == 307 and headers["Cache-Control"] == "no-cache"
    relative = headers["Location"].replace("worker.js", "libdatoviz.so")
    url = request(relative)[1]["Location"]
    (tmp_path / "engine/libdatoviz.so").write_bytes(b"other")
    status, headers, data = request(url, **{"Accept-Encoding": "br, gzip"})
    assert status == 200 and gzip.decompress(data) == b"first"
    assert headers["Content-Encoding"] == "gzip"
    assert headers["Vary"] == "Accept-Encoding"
    assert "immutable" in headers["Cache-Control"]
    assert request(url, **{"Accept-Encoding": "gzip;q=0"})[2] == b"first"
    assert request(url, "HEAD")[2] == b""
    assert request(url, Host="example.org")[0] == 403
    assert request(url.replace("libdatoviz.so", "secret"))[0] == 404
    server.snapshot = snapshot_engine(tmp_path, server.assets)
    assert request(url)[0] == 404
    new_url = request("/engine/worker.js")[1]["Location"]
    destination = request(new_url.replace("worker.js", "libdatoviz.so"))[1]["Location"]
    assert request(destination)[2] == b"other"


def test_revalidate(preview, tmp_path):
    _, request = preview
    etag = request("/")[1]["ETag"]
    conditional = {"If-None-Match": etag}
    assert request("/", **conditional)[0] == 304
    file = tmp_path / "index.html"
    timestamp = file.stat().st_mtime_ns
    file.write_bytes(b"other")
    os.utime(file, ns=(timestamp, timestamp))
    assert request("/", **conditional)[2] == b"other"
    assert request("/first.bin.br")[1]["Content-Encoding"] == "br"


def test_snapshot_rejects_symlink(tmp_path):
    (tmp_path / "engine").mkdir()
    (tmp_path / "engine/worker.js").symlink_to(tmp_path / "private")
    with pytest.raises(ValueError):
        snapshot_engine(tmp_path, {"engine/worker.js"})


def test_python_cache_is_independent_of_application_code(preview, tmp_path):
    server, request = preview
    path = "engine/pyodide/pyodide.mjs"
    (tmp_path / path).parent.mkdir()
    (tmp_path / path).write_bytes(b"interpreter")
    server.assets.add(path)

    def urls():
        server.snapshot = snapshot_engine(tmp_path, server.assets)
        worker = request("/engine/worker.js")[1]["Location"]
        python = request(worker.replace("worker.js", "pyodide/pyodide.mjs"))[1]["Location"]
        return worker, python

    first, runtime = urls()
    assert request(runtime)[2] == b"interpreter"
    (tmp_path / "engine/worker.js").write_bytes(b"second")
    updated, cached = urls()
    assert first != updated and runtime == cached
    (tmp_path / path).write_bytes(b"new")
    assert urls()[1] != cached
    assert request(runtime)[0] == 404


def test_gsp_chapters_require_explicit_files(preview, tmp_path):
    server, request = preview
    chapter = tmp_path / "gsp/specification/index.html"
    chapter.parent.mkdir(parents=True)
    chapter.write_bytes(b"specification")
    assert request("/gsp/specification/")[0] == 404
    server.assets.add("gsp/specification/index.html")
    assert request("/gsp/specification/")[2] == b"specification"
    assert request("/gsp/specification/../index.html")[0] == 404
    assert request("/gsp/manifest.json")[0] == 404


def test_lesson_assets_are_bounded(tmp_path):
    import json

    (tmp_path / "catalog.json").write_text(json.dumps({"scripts": {}, "figures": []}))
    engine = tmp_path / "engine/pyodide"
    engine.mkdir(parents=True)
    (engine / "pyodide-lock.json").write_text(
        json.dumps(
            {
                "packages": {
                    name: {"file_name": name + ".whl", "depends": []}
                    for name in ("numpy", "matplotlib", "requests", "platformdirs")
                }
            }
        )
    )
    names = serve["assets"](tmp_path)
    assert "lesson-playgrounds.css" in names
    assert {name for name in names if name.startswith("lessons/")} == {
        f"lessons/lesson-{key}.png"
        for key in ("first", "lines", "panels", "image", "errors", "camera", "scene3d")
    }
    assert "lessons/arbitrary.py" not in names


def test_video_ranges(preview):
    _, request = preview
    path = "/atlas-zoom.mp4"
    status, headers, body = request(path, Range="bytes=0-1")
    assert status == 206 and body == b"fi"
    assert headers["Content-Range"] == "bytes 0-1/5"
    assert headers["Accept-Ranges"] == "bytes"
    assert request(path, Range="bytes=-2")[2] == b"st"
    assert request(path, Range="bytes=2-")[2] == b"rst"
    assert request(path, Range="bytes=4-99")[2] == b"t"
    assert request(path, Range="bytes=5-")[0] == 416
    assert request(path, Range="bytes=0-1", **{"If-Range": '"old"'})[2] == b"first"
    assert request(path, Range="bytes=0-1", **{"If-None-Match": headers["ETag"]})[0] == 304
    assert request(path, "HEAD")[1]["Content-Length"] == "5"
