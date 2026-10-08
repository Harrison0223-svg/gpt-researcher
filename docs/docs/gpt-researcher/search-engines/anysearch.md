# AnySearch

To use [AnySearch](https://anysearch.com/) as your search engine, set:

```bash
RETRIEVER=anysearch
```

## Authentication and configuration

Without `ANYSEARCH_API_KEY`, the retriever sends no Authorization header. Anonymous
access is limited per IP and by a daily free quota. Set `ANYSEARCH_API_KEY` to use
Bearer authentication and the quota attached to that key. The API describes this
as paid quota; invalid keys do not fall back to anonymous access. See
[Authentication](https://anysearch.com/docs/auth).

Optional settings:

```bash
# ANYSEARCH_API_KEY=your_api_key
# ANYSEARCH_API_BASE=https://api.anysearch.com
# ANYSEARCH_DOMAIN=code
# ANYSEARCH_SUB_DOMAIN=doc
# ANYSEARCH_PARAMS='{"library":"python"}'
```

`ANYSEARCH_API_BASE` is the API origin, without `/v1`. Vertical settings combine
into the API's `tag` field (e.g. `code.doc`); a full tag can also be supplied in
`ANYSEARCH_SUB_DOMAIN` alone. Some capabilities require `params`: `code.doc`
requires `library`. Find current tags and parameter definitions with
`GET /v1/sub-domains?domain=code`. See the
[capability API](https://anysearch.com/docs/api-endpoints/v1-sub-domains).

`query_domains` filters websites using `site:` operators and a local hostname
check; it is distinct from vertical capability domains. Local filtering can
return fewer results. The API allows at most 10 results per request.

## Scraping, extraction and concurrency

The retriever returns GPT Researcher's `title`/`href`/`body` result shape and declares
`requires_scraping=True`: search content may only be a snippet. Regular research
continues to use the configured scraper. The standalone `extract(url)` method
calls `/v1/extract` and returns a one-item list in the same shape, or `[]` on
failure; it does not register a `SCRAPER=anysearch` backend.

GPT Researcher already processes sub-queries concurrently and calls synchronous
retrievers in worker threads. AnySearch adds no separate concurrency mechanism.
Timeouts, non-200 responses, rate limits, API errors and invalid JSON produce a
warning and an empty list. Error bodies are not logged because anonymous quota
responses can contain generated credentials. See the
[search API](https://anysearch.com/docs/api-endpoints/v1-search) and
[extract API](https://anysearch.com/docs/api-endpoints/v1-extract).
