# AnySearch integration maintenance notes

## Architecture

`gpt_researcher/retrievers/anysearch/anysearch.py` implements `AnySearchSearch`.
The retriever is exported by `gpt_researcher.retrievers` and selected by the
`anysearch` case in `get_retriever()`. `RETRIEVER=anysearch` uses the existing
Config/get_retrievers path. The default retriever and dependencies are unchanged.

The constructor follows the existing `query, query_domains=None` convention,
with optional `params` for vertical capabilities. `search(max_results=7)` and
`extract(url)` both return lists of `title`/`href`/`body` dictionaries.

## API mapping

| Operation | API | GPT Researcher mapping |
| --- | --- | --- |
| Search | `POST /v1/search` | `data.results` to a list of results |
| Title | `data.results[].title` | `title`, defaulting to an empty string |
| URL | `data.results[].url` | `href`; skip missing/invalid HTTP(S) URLs |
| Preview | `content`, then `snippet` | `body`, defaulting to an empty string |
| Extract | `POST /v1/extract`, `{"url": ...}` | `data.title/url/content` to one `title/href/body` item |
| Capabilities | `GET /v1/sub-domains?domain=code` | Operator discovery only, no automatic per-search call |

Success requires HTTP 200, envelope `code=0`, and an object under `data`.
Search requests use `query` and `max_results` (1–10). Nonpositive limits return
`[]`; larger limits are capped at 10. `query_domains` adds site operators and
filters returned hosts locally, including subdomains but excluding suffix
lookalikes. Search declares `requires_scraping=True` because even `content` can
be only a preview. Extract is an explicit convenience method, not a core scraper.

## Configuration

- `ANYSEARCH_API_KEY`: optional Bearer key; absent/empty means anonymous access.
- `ANYSEARCH_API_BASE`: defaults to `https://api.anysearch.com`, without `/v1`.
- `ANYSEARCH_DOMAIN` / `ANYSEARCH_SUB_DOMAIN`: combine to the current API's single
  `tag` field. A complete tag works without a domain. Inconsistent settings return
  `[]`; a domain alone warns and leaves automatic routing enabled.
- `ANYSEARCH_PARAMS`: JSON object passed as `params`; explicit constructor
  `params` override it. The `code.doc` capability requires `library`.

Capabilities and required parameters may change; verify the
[official definitions](https://anysearch.com/docs/api-endpoints/v1-sub-domains).
GPT Researcher already uses `asyncio.gather` for sub-queries and
`asyncio.to_thread` for synchronous searches. There is no extra executor or retry
loop in this retriever. Anonymous concurrency is subject to the service's IP limits.

## Errors and tests

Network errors, the 30-second timeout, non-200 responses (including redirects and 429), failed
envelopes, malformed JSON and invalid result collections return `[]` with a
warning. No error body, credentials or exception text is logged: anonymous 402
messages may contain generated credentials. The retriever never auto-registers,
changes credentials, falls back from an invalid key or bypasses a rate limit.

Run `GPTR_BLOCK_NETWORK=1 python -m pytest tests/test_anysearch_retriever.py`.
Tests mock requests and cover
mapping, anonymous/authenticated headers, overrides, domain filters, vertical
parameters, limits, HTTP/API/JSON/network errors, credential-safe logs and Extract.
Registration tests check the built-in exports, factory and environment config,
including the unchanged default. The loopback test file exercises the public
`GPTResearcher.quick_search()` and the search-to-scraper path with a local HTTP
stub. It uses the private-URL opt-in only inside the tests and does not call a
live provider. Run it together with the mocked suite:

```sh
PYTHON_DOTENV_DISABLED=1 GPTR_BLOCK_NETWORK=1 python -m pytest tests/test_anysearch_retriever.py tests/test_anysearch_loopback.py
```

New upstream search providers use the `gpt_researcher.retrievers` entry-point
group. This maintenance branch keeps the existing built-in implementation for
the fork.

For the repository-wide suite, follow `.github/workflows/tests.yml`: warm tiktoken's
cache, then run the offline suite with `--forked --timeout=60` and the workflow's
live-test exclusions. Fork isolation requires a platform supporting `os.fork()`.
There is currently no repository-wide Python lint configuration.

For live validation, set `RETRIEVER=anysearch` and use `get_retriever("anysearch")` to search and extract
a public page. A full research/report run additionally requires a configured LLM.
Keep live API checks, search-to-scraper checks and complete LLM report checks
separate in validation records; a mock or externally written report does not
establish native report-generation success.

API references: [search](https://anysearch.com/docs/api-endpoints/v1-search),
[extract](https://anysearch.com/docs/api-endpoints/v1-extract),
[authentication](https://anysearch.com/docs/auth).
