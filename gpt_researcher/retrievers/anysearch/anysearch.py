"""Search and extract public web content using the AnySearch API."""

import json
import logging
import os
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)
_REQUEST_TIMEOUT_SECONDS = 30


def _hostname(url):
    """Accept absolute HTTP(S) URLs and handle malformed source URLs safely."""
    if not isinstance(url, str):
        return ""
    try:
        parsed = urlparse(url)
        return (parsed.hostname or "").lower() if parsed.scheme in ("http", "https") else ""
    except ValueError:
        return ""


class AnySearchSearch:
    """AnySearch retriever with optional authentication and vertical search."""

    # Search content can be only a snippet, even when named "content".
    requires_scraping = True

    def __init__(self, query, query_domains=None, params=None):
        """Receive a sub-query, optional website filters and vertical parameters."""
        self.query = query
        self.query_domains = query_domains or []
        self.api_key = os.getenv("ANYSEARCH_API_KEY")
        self.api_base = os.getenv("ANYSEARCH_API_BASE", "https://api.anysearch.com").rstrip("/")
        self.domain = os.getenv("ANYSEARCH_DOMAIN", "").strip()
        self.sub_domain = os.getenv("ANYSEARCH_SUB_DOMAIN", "").strip()
        self.params = params

    def _request(self, endpoint, payload):
        """Return the successful data object, or None on HTTP/API/JSON errors."""
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            response = requests.post(
                f"{self.api_base}{endpoint}",
                headers=headers,
                json=payload,
                timeout=_REQUEST_TIMEOUT_SECONDS,
                allow_redirects=False,
            )
            if response.status_code != 200:
                logger.warning("AnySearch %s failed (HTTP %s).", endpoint, response.status_code)
                return None
            result = response.json()
        except (requests.RequestException, ValueError) as exc:
            # Never log response bodies, headers or exception text: anonymous
            # quota errors may include an automatically generated API key.
            logger.warning("AnySearch %s failed (%s).", endpoint, type(exc).__name__)
            return None
        if not isinstance(result, dict) or result.get("code") != 0:
            logger.warning("AnySearch %s returned an unsuccessful or invalid envelope.", endpoint)
            return None
        data = result.get("data")
        if not isinstance(data, dict):
            logger.warning("AnySearch %s returned invalid data.", endpoint)
            return None
        return data

    def search(self, max_results=7):
        """Return search results as title/href/body dictionaries, or an empty list."""
        if max_results <= 0:
            return []
        domains = [_hostname(d if "://" in d else f"https://{d}") for d in self.query_domains]
        domains = [d for d in domains if d]
        if self.query_domains and not domains:
            logger.warning("AnySearch query_domains contains no valid website domains.")
            return []
        query = self.query
        if domains:
            query = "(" + " OR ".join(f"site:{d}" for d in domains) + f") {query}"
        payload = {"query": query, "max_results": min(max_results, 10)}
        # Current API uses a single capability tag, not domain/sub_domain fields.
        if self.sub_domain:
            tag = self.sub_domain if "." in self.sub_domain else f"{self.domain}.{self.sub_domain}"
            if not self.domain and "." not in self.sub_domain:
                logger.warning("ANYSEARCH_SUB_DOMAIN requires a domain or a full capability tag.")
                return []
            if self.domain and not tag.startswith(f"{self.domain}."):
                logger.warning("ANYSEARCH_DOMAIN conflicts with ANYSEARCH_SUB_DOMAIN.")
                return []
            payload["tag"] = tag
        elif self.domain:
            logger.warning("ANYSEARCH_DOMAIN requires ANYSEARCH_SUB_DOMAIN; using automatic routing.")
        params = self.params
        if params is None and os.getenv("ANYSEARCH_PARAMS"):
            try:
                params = json.loads(os.environ["ANYSEARCH_PARAMS"])
            except ValueError:
                logger.warning("ANYSEARCH_PARAMS must be a JSON object.")
                return []
            if not isinstance(params, dict):
                logger.warning("ANYSEARCH_PARAMS must be a JSON object.")
                return []
        if params is not None:
            if not isinstance(params, dict):
                logger.warning("AnySearch vertical params must be a JSON object.")
                return []
            payload["params"] = params
        data = self._request("/v1/search", payload)
        if data is None:
            return []
        items = data.get("results", [])
        if not isinstance(items, list):
            logger.warning("AnySearch search returned invalid results.")
            return []
        results = []
        for item in items:
            if not isinstance(item, dict):
                continue
            href = item.get("url")
            if not isinstance(href, str) or not href:
                continue
            hostname = _hostname(href)
            if not hostname:
                continue
            if domains and not any(hostname == d or hostname.endswith(f".{d}") for d in domains):
                continue
            title = item.get("title")
            body = item.get("content") or item.get("snippet")
            results.append({
                "title": title if isinstance(title, str) else "",
                "href": href,
                "body": body if isinstance(body, str) else "",
            })
        return results[:min(max_results, 10)]

    def extract(self, url):
        """Return one title/href/body dictionary in a list, or [] on failure."""
        data = self._request("/v1/extract", {"url": url})
        if data is None or not isinstance(data.get("content"), str) or not data["content"]:
            return []
        title = data.get("title")
        href = data.get("url")
        if not _hostname(href):
            href = url
        if not _hostname(href):
            return []
        return [{"title": title if isinstance(title, str) else "", "href": href,
                 "body": data["content"]}]
