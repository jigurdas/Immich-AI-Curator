from __future__ import annotations

import hashlib
import threading
import tracemalloc
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from immich_ai_curator.adapters.immich.client import ImmichClient

_BODY = b"streaming-fixture-chunk-" * (8 * 1024 * 1024 // 23)


class _StreamingHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path != "/api/assets/asset-large/original":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(_BODY)))
        self.end_headers()
        for offset in range(0, len(_BODY), 64 * 1024):
            self.wfile.write(_BODY[offset : offset + 64 * 1024])

    def log_message(self, format: str, *args) -> None:
        return None


@pytest.mark.integration
@pytest.mark.asyncio
async def test_original_download_hashes_stream_without_full_response_buffer() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StreamingHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = ImmichClient(
            f"http://127.0.0.1:{server.server_port}/api",
            "fixture-key",
            timeout=2.0,
            thumbnail_timeout=10.0,
            read_timeout=10.0,
        )
        tracemalloc.start()
        digest, bytes_read = await client.aget_original_sha256("asset-large", chunk_size=64 * 1024)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    assert bytes_read == len(_BODY)
    assert digest == hashlib.sha256(_BODY).hexdigest()
    assert peak < 12 * 1024 * 1024
