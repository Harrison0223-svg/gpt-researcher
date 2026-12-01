"""Offline API contract tests using the repository's pytest/mock style."""

from unittest.mock import Mock, patch

import pytest
import requests

from gpt_researcher.retrievers import AnySearchSearch


def response(data=None, status=200):
    return Mock(status_code=status, json=Mock(return_value={"code": 0, "data": data or {}}))


@pytest.fixture
def post():
    with patch("gpt_researcher.retrievers.anysearch.anysearch.requests.post") as mock:
        mock.return_value = response()
        yield mock


def test_success_mapping(post):
    post.return_value = response({"results": [
        {"title": "Title", "url": "https://example.com", "snippet": "Snippet", "content": "Content"},
        {"title": "Snippet only", "url": "https://example.org", "snippet": "Preview"},
        {"url": "https://example.net", "title": None, "content": None},
        None, "bad row", {"title": "Missing URL"}, {"url": None},
    ]})
    assert AnySearchSearch("query").search(3) == [
        {"title": "Title", "href": "https://example.com", "body": "Content"},
        {"title": "Snippet only", "href": "https://example.org", "body": "Preview"},
        {"title": "", "href": "https://example.net", "body": ""},
    ]
    assert post.call_args.kwargs["json"] == {"query": "query", "max_results": 3}
    assert post.call_args.kwargs["timeout"] == 30
    assert post.call_args.kwargs["allow_redirects"] is False


def test_anonymous_without_key(post):
    AnySearchSearch("query").search()
    assert post.call_args.kwargs["headers"] == {"Content-Type": "application/json"}


def test_optional_key_and_base(post, monkeypatch):
    monkeypatch.setenv("ANYSEARCH_API_KEY", "test-key")
    monkeypatch.setenv("ANYSEARCH_API_BASE", "https://proxy.example/")
    AnySearchSearch("query").search()
    assert post.call_args.args == ("https://proxy.example/v1/search",)
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer test-key"


@pytest.mark.parametrize("status", [201, 302, 400, 401, 402, 403, 429, 500])
@pytest.mark.parametrize("method", ["search", "extract"])
def test_http_errors_return_empty_and_do_not_read_body(post, status, method, caplog):
    post.return_value = response(status=status)
    search = AnySearchSearch("query")
    assert (search.search() if method == "search" else search.extract("https://example.com")) == []
    post.return_value.json.assert_not_called()
    assert str(status) in caplog.text


@pytest.mark.parametrize("method", ["search", "extract"])
def test_api_failure_does_not_log_sensitive_message(post, method, caplog):
    post.return_value.json.return_value = {
        "code": -1, "error_code": "limit", "message": "password=secret api_key=secret",
    }
    search = AnySearchSearch("query")
    assert (search.search() if method == "search" else search.extract("https://example.com")) == []
    assert "AnySearch" in caplog.text
    assert "secret" not in caplog.text


@pytest.mark.parametrize("error", [requests.Timeout, requests.ConnectionError, ValueError])
@pytest.mark.parametrize("method", ["search", "extract"])
def test_request_and_json_errors(post, error, method, caplog):
    if error is ValueError:
        post.return_value.json.side_effect = error("secret")
    else:
        post.side_effect = error("secret")
    search = AnySearchSearch("query")
    assert (search.search() if method == "search" else search.extract("https://example.com")) == []
    assert error.__name__ in caplog.text
    assert "secret" not in caplog.text


@pytest.mark.parametrize("payload", [None, [], "bad", {}, {"code": 0, "data": []},
                                    {"code": 0, "data": None}])
def test_malformed_envelopes(post, payload):
    post.return_value.json.return_value = payload
    assert AnySearchSearch("query").search() == []


@pytest.mark.parametrize("items", [[], None, {}, "bad"])
def test_empty_or_invalid_results(post, items):
    post.return_value = response({"results": items})
    assert AnySearchSearch("query").search() == []


def test_domain_filter_keeps_subdomains_but_not_suffix_lookalikes(post):
    post.return_value = response({"results": [
        {"url": "https://EXAMPLE.com/page"}, {"url": "https://docs.example.com/page"},
        {"url": "https://notexample.com/page"}, {"url": "https://example.com.evil.test/page"},
        {"url": "https://other.org/page"},
    ]})
    result = AnySearchSearch("query", ["https://example.com/path", "other.org"]).search()
    assert [item["href"] for item in result] == [
        "https://EXAMPLE.com/page", "https://docs.example.com/page", "https://other.org/page",
    ]
    assert post.call_args.kwargs["json"]["query"] == "(site:example.com OR site:other.org) query"


@pytest.mark.parametrize("count,expected", [(1, 1), (7, 7), (100, 10)])
def test_result_limits(post, count, expected):
    post.return_value = response({"results": [{"url": "https://example.com"}] * 11})
    assert len(AnySearchSearch("query").search(count)) == expected
    assert post.call_args.kwargs["json"]["max_results"] == expected


@pytest.mark.parametrize("count", [0, -1])
def test_nonpositive_limit_does_not_request(post, count):
    assert AnySearchSearch("query").search(count) == []
    post.assert_not_called()


@pytest.mark.parametrize("sub_domain", ["doc", "code.doc"])
def test_vertical_tag_and_environment_params(post, monkeypatch, sub_domain):
    monkeypatch.setenv("ANYSEARCH_DOMAIN", "code")
    monkeypatch.setenv("ANYSEARCH_SUB_DOMAIN", sub_domain)
    monkeypatch.setenv("ANYSEARCH_PARAMS", '{"library":"python"}')
    AnySearchSearch("query").search()
    payload = post.call_args.kwargs["json"]
    assert payload["tag"] == "code.doc"
    assert payload["params"] == {"library": "python"}
    assert "domain" not in payload and "sub_domain" not in payload


def test_full_tag_without_domain(post, monkeypatch):
    monkeypatch.setenv("ANYSEARCH_SUB_DOMAIN", "code.doc")
    AnySearchSearch("query", params={"library": "python"}).search()
    assert post.call_args.kwargs["json"]["tag"] == "code.doc"


@pytest.mark.parametrize("domain,sub_domain", [("", "doc"), ("finance", "code.doc")])
def test_invalid_vertical_configuration_does_not_request(post, monkeypatch, domain, sub_domain):
    monkeypatch.setenv("ANYSEARCH_DOMAIN", domain)
    monkeypatch.setenv("ANYSEARCH_SUB_DOMAIN", sub_domain)
    assert AnySearchSearch("query").search() == []
    post.assert_not_called()


def test_malformed_urls_and_text_do_not_crash(post):
    post.return_value = response({"results": [
        {"url": "http://[invalid"}, {"url": "relative/path"}, {"url": 42},
        {"url": "https://example.com", "title": {}, "content": []},
    ]})
    assert AnySearchSearch("query").search() == [
        {"title": "", "href": "https://example.com", "body": ""},
    ]


def test_invalid_website_filter_does_not_broaden_search(post):
    assert AnySearchSearch("query", ["http://[invalid"]).search() == []
    post.assert_not_called()


def test_domain_without_sub_domain_warns_and_uses_automatic_routing(post, monkeypatch, caplog):
    monkeypatch.setenv("ANYSEARCH_DOMAIN", "code")
    AnySearchSearch("query").search()
    assert "tag" not in post.call_args.kwargs["json"]
    assert "requires ANYSEARCH_SUB_DOMAIN" in caplog.text


@pytest.mark.parametrize("params", ["invalid", "[]", '"string"', "null"])
def test_invalid_environment_params_do_not_request(post, monkeypatch, params):
    monkeypatch.setenv("ANYSEARCH_PARAMS", params)
    assert AnySearchSearch("query").search() == []
    post.assert_not_called()


def test_constructor_params_override_environment(post, monkeypatch):
    monkeypatch.setenv("ANYSEARCH_PARAMS", "invalid")
    AnySearchSearch("query", params={"library": "python"}).search()
    assert post.call_args.kwargs["json"]["params"] == {"library": "python"}


def test_extract_success(post):
    post.return_value = response({"url": "https://example.com", "title": "Example", "content": "Page text"})
    assert AnySearchSearch("").extract("https://example.com") == [
        {"title": "Example", "href": "https://example.com", "body": "Page text"},
    ]
    assert post.call_args.args == ("https://api.anysearch.com/v1/extract",)
    assert post.call_args.kwargs["json"] == {"url": "https://example.com"}


def test_extract_normalizes_malformed_metadata(post):
    post.return_value = response({"title": ["bad"], "url": {"bad": "url"}, "content": "Page text"})
    assert AnySearchSearch("").extract("https://example.com") == [
        {"title": "", "href": "https://example.com", "body": "Page text"},
    ]


@pytest.mark.parametrize("content", [None, "", [], {}])
def test_extract_empty_or_invalid_content(post, content):
    post.return_value = response({"content": content})
    assert AnySearchSearch("").extract("https://example.com") == []


@pytest.fixture(autouse=True)
def clear_anysearch_environment(monkeypatch):
    for name in ("ANYSEARCH_API_KEY", "ANYSEARCH_API_BASE", "ANYSEARCH_DOMAIN",
                 "ANYSEARCH_SUB_DOMAIN", "ANYSEARCH_PARAMS"):
        monkeypatch.delenv(name, raising=False)


def test_builtin_registration_and_environment(monkeypatch):
    from gpt_researcher import retrievers
    from gpt_researcher.actions.retriever import get_default_retriever, get_retriever, get_retrievers
    from gpt_researcher.config.config import Config

    monkeypatch.setenv("RETRIEVER", "anysearch")
    assert "AnySearchSearch" in retrievers.__all__
    assert get_retriever("anysearch") is AnySearchSearch
    assert get_retrievers({}, Config()) == [AnySearchSearch]
    assert get_default_retriever().__name__ == "TavilySearch"
    assert AnySearchSearch.requires_scraping is True
