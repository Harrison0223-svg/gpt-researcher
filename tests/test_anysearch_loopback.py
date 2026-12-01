"""Exercise the installed researcher and AnySearch client over loopback HTTP."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread

import pytest

from gpt_researcher import GPTResearcher


@pytest.fixture
def local_anysearch(monkeypatch):
    requests_seen = []
    release_stall = Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body, content_type="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests_seen.append((self.path, payload, self.headers.get("Authorization")))
            if self.path == "/v1/search":
                if payload["query"] == "stalled":
                    release_stall.wait(5)
                    return
                if payload["query"] == "redirect":
                    self.send_response(307)
                    self.send_header("Location", "/redirected")
                    self.end_headers()
                    return
                if payload["query"] == "unavailable":
                    self.reply(503, b'{"message":"test error"}')
                    return
                if payload["query"] == "invalid json":
                    self.reply(200, b"not-json")
                    return
            elif self.path != "/redirected":
                self.reply(404, b"{}")
                return
            page = f"http://127.0.0.1:{self.server.server_port}/article"
            self.reply(200, json.dumps({"code": 0, "data": {"results": [
                {"url": page, "title": "Local article", "snippet": "Search preview only."},
            ]}}).encode())

        def do_GET(self):
            requests_seen.append((self.path, None, self.headers.get("Authorization")))
            if self.path != "/article":
                self.reply(404, b"")
                return
            article = "The loopback orchard grows pears as part of an offline research fixture. " * 24
            self.reply(200, f"<html><body><article><p>{article}</p></article></body></html>".encode(), "text/html")

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        base = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setenv("RETRIEVER", "anysearch")
        monkeypatch.setenv("SCRAPER", "bs")
        monkeypatch.setenv("ALLOW_PRIVATE_URLS", "true")
        monkeypatch.setenv("ANYSEARCH_API_BASE", base)
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        monkeypatch.setenv("no_proxy", "127.0.0.1")
        for name in ("ANYSEARCH_API_KEY", "ANYSEARCH_DOMAIN", "ANYSEARCH_SUB_DOMAIN", "ANYSEARCH_PARAMS"):
            monkeypatch.delenv(name, raising=False)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield base, requests_seen
        finally:
            release_stall.set()
            server.shutdown()
            thread.join()


@pytest.mark.asyncio
async def test_public_quick_search_and_research_scraping(local_anysearch):
    base, requests_seen = local_anysearch
    researcher = GPTResearcher(query="orchard", verbose=False)
    query = "orchard"
    url = f"{base}/article"
    assert await researcher.quick_search(query) == [
        {"title": "Local article", "href": url, "body": "Search preview only."},
    ]

    sources = await researcher.research_conductor._scrape_data_by_urls(query)
    assert [source["url"] for source in sources] == [url]
    assert "The loopback orchard grows pears" in sources[0]["raw_content"]
    assert requests_seen == [
        ("/v1/search", {"query": query, "max_results": 7}, None),
        ("/v1/search", {"query": query, "max_results": researcher.cfg.max_search_results_per_query}, None),
        ("/article", None, None),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["redirect", "unavailable", "invalid json"])
async def test_quick_search_returns_empty_on_http_failure(local_anysearch, query):
    _, requests_seen = local_anysearch
    researcher = GPTResearcher(query=query, verbose=False)
    assert await researcher.quick_search(query) == []
    assert requests_seen == [("/v1/search", {"query": query, "max_results": 7}, None)]


@pytest.mark.asyncio
async def test_quick_search_returns_empty_after_socket_timeout(local_anysearch, monkeypatch, caplog):
    from gpt_researcher.retrievers.anysearch import anysearch

    monkeypatch.setattr(anysearch, "_REQUEST_TIMEOUT_SECONDS", 0.2)
    _, requests_seen = local_anysearch
    researcher = GPTResearcher(query="stalled", verbose=False)
    assert await researcher.quick_search("stalled") == []
    assert requests_seen == [("/v1/search", {"query": "stalled", "max_results": 7}, None)]
    assert "ReadTimeout" in caplog.text
