"""Bounded metadata transport. Remote content is data, never executable instructions."""

import base64
import hashlib
import json
import math
import os
import random
import sqlite3
import threading
import time
import uuid
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx

ENDPOINTS = {
    "europe_pmc": "https://www.ebi.ac.uk/europepmc/webservices/rest/",
    "pubmed": "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/",
    "clinical_trials": "https://clinicaltrials.gov/api/v2/",
    "crossref": "https://api.crossref.org/",
    "arxiv": "https://export.arxiv.org/api/",
    "openaire": "https://api.openaire.eu/graph/v4/",
    "doaj": "https://doaj.org/api/search/articles/",
    "datacite": "https://api.datacite.org/",
    "dblp": "https://dblp.org/search/publ/",
    "biostudies": "https://www.ebi.ac.uk/biostudies/api/v1/",
    "opencitations": "https://api.opencitations.net/index/v2/",
    "biorxiv": "https://api.biorxiv.org/details/biorxiv/",
    "medrxiv": "https://api.biorxiv.org/details/medrxiv/",
}
SECRET_PARAMETERS = {"api_key", "email", "mailto"}


def now():
    return datetime.now(UTC).isoformat()


def digest(value):
    if not isinstance(value, bytes):
        value = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(value).hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temp.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


class SourceError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class LiteratureHTTP:
    """One thread-safe client per job, with separate provider pacing and a shared call budget.

    Rust serializes web search jobs. CLI processes have independent limits; this is not a
    distributed rate limiter. Cache files contain responses, never credentials/request URLs.
    """

    def __init__(
        self,
        cache_dir,
        *,
        budget=18,
        seconds=50,
        transport=None,
        sleeper=time.sleep,
        anonymous=False,
        sqlite_cache=False,
    ):
        self.cache_dir = Path(cache_dir)
        self.db = None
        if sqlite_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.cache_dir / "responses.sqlite3", isolation_level=None)
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS responses(key TEXT PRIMARY KEY, entry TEXT)"
            )
            self.db.execute("CREATE TABLE IF NOT EXISTS quota(provider TEXT, stamp REAL)")
        self.deadline = time.monotonic() + seconds
        self.budget = budget
        self.counts = dict.fromkeys(ENDPOINTS, 0)
        self.audit = []
        self._guard = threading.Lock()
        self._locks = {key: threading.Lock() for key in ENDPOINTS}
        self._last = dict.fromkeys(ENDPOINTS, 0.0)
        self._sleep = sleeper
        self.anonymous = anonymous
        contact = (
            None
            if anonymous
            else os.getenv("NCBI_CONTACT_EMAIL") or os.getenv("CROSSREF_CONTACT_EMAIL")
        )
        agent = "GENESIS-MED/0.1 (educational research metadata"
        if contact and "@" in contact and "\n" not in contact and "\r" not in contact:
            agent += "; mailto:" + contact
        self.client = httpx.Client(
            headers={"User-Agent": agent + ")", "Accept": "application/json, application/xml"},
            timeout=httpx.Timeout(8, connect=4, pool=4),
            follow_redirects=False,
            transport=transport,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()
        if self.db:
            self.db.close()

    def _store(self, path, entry):
        if self.db:
            if entry is None:
                self.db.execute("DELETE FROM responses WHERE key=?", (path.stem,))
            else:
                self.db.execute(
                    "INSERT OR REPLACE INTO responses VALUES (?,?)", (path.stem, json.dumps(entry))
                )
        elif entry is None:
            path.unlink(missing_ok=True)
        else:
            atomic_json(path, entry)

    def _pause(self, seconds):
        if time.monotonic() + seconds >= self.deadline:
            raise SourceError("job_deadline")
        if seconds > 0:
            self._sleep(seconds)

    @staticmethod
    def _retry_delay(value, attempt):
        if value:
            try:
                return max(0, float(value))
            except ValueError:
                try:
                    return max(0, parsedate_to_datetime(value).timestamp() - time.time())
                except (ValueError, TypeError, OverflowError):
                    pass
        return min(4, 0.7 * 2**attempt) + random.uniform(0, 0.25)

    def get(self, provider, path, params=None, *, cache=True, read_timeout=8):
        if self.anonymous and (
            provider == "pubmed" or SECRET_PARAMETERS.intersection(params or {})
        ):
            raise SourceError("credentials_not_allowed")
        if provider not in ENDPOINTS or path.startswith(("/", ".")) or "://" in path:
            raise SourceError("invalid_endpoint")
        url = ENDPOINTS[provider] + path
        if urlparse(url).netloc != urlparse(ENDPOINTS[provider]).netloc:
            raise SourceError("invalid_endpoint")
        params = params or {}
        key = digest({"provider": provider, "url": url, "params": params, "version": 1})
        cache_file = self.cache_dir / f"{key}.json"
        cached = None
        try:
            if not cache:
                raise FileNotFoundError
            if self.db:
                row = self.db.execute("SELECT entry FROM responses WHERE key=?", (key,)).fetchone()
                if not row:
                    raise FileNotFoundError
                cached = json.loads(row[0])
            else:
                cached = json.loads(cache_file.read_text())
            body = base64.b64decode(cached["body"], validate=True)
            if (
                digest(body) != cached["sha256"]
                or not isinstance(cached["expires"], (float, int))
                or not math.isfinite(cached["expires"])
                or not isinstance(cached["retrieved_at"], str)
                or any(
                    cached.get(k) is not None and not isinstance(cached[k], str)
                    for k in ("etag", "modified")
                )
            ):
                cached = None
        except (OSError, ValueError, KeyError, TypeError):
            cached = None
        if cached and cached["expires"] > time.time():
            self._record(provider, path, params, "cache", 200, cached)
            return body, {"origin": "cache", "retrieved_at": cached["retrieved_at"], "hash": key}
        headers = {}
        if cached:
            if cached.get("etag"):
                headers["If-None-Match"] = cached["etag"]
            if cached.get("modified"):
                headers["If-Modified-Since"] = cached["modified"]
        attempts = 1 if self.db else 3
        for attempt in range(attempts):
            with self._locks[provider]:
                interval = {"pubmed": 0.36, "crossref": 1.1}.get(provider, 0.4)
                self._pause(max(0, self._last[provider] + interval - time.monotonic()))
                with self._guard:
                    if sum(self.counts.values()) >= self.budget:
                        raise SourceError("call_budget")
                    if time.monotonic() >= self.deadline:
                        raise SourceError("job_deadline")
                    if self.db and provider == "openaire":
                        stamp = time.time()
                        self.db.execute("DELETE FROM quota WHERE stamp<=?", (stamp - 3600,))
                        if not self.db.execute(
                            "INSERT INTO quota SELECT ?,? WHERE "
                            "(SELECT count(*) FROM quota WHERE provider=?)<60",
                            (provider, stamp, provider),
                        ).rowcount:
                            raise SourceError("local_rate_limit")
                    self.counts[provider] += 1
                try:
                    remaining = self.deadline - time.monotonic()
                    timeout = httpx.Timeout(
                        min(read_timeout, remaining),
                        connect=min(4, remaining),
                        pool=min(4, remaining),
                    )
                    with self.client.stream(
                        "GET", url, params=params, headers=headers, timeout=timeout
                    ) as response:
                        chunks, size = [], 0
                        for chunk in response.iter_bytes():
                            size += len(chunk)
                            if size > 6_000_000:
                                raise SourceError("response_too_large")
                            if time.monotonic() >= self.deadline:
                                raise SourceError("job_deadline")
                            chunks.append(chunk)
                        content = b"".join(chunks)
                        status = response.status_code
                        response_headers = response.headers
                except httpx.TimeoutException:
                    self._record(provider, path, params, "live", None, error="timeout")
                    raise SourceError("timeout") from None
                except httpx.HTTPError:
                    self._record(provider, path, params, "live", None, error="network_error")
                    raise SourceError("network_error") from None
                finally:
                    self._last[provider] = time.monotonic()
                self._record(provider, path, params, "live", status)
                if status == 304 and cached:
                    control = response_headers.get("cache-control", "").lower()
                    cached["expires"] = time.time() + (0 if "no-cache" in control else 3600)
                    if cache and "no-store" not in control:
                        self._store(cache_file, cached)
                    else:
                        self._store(cache_file, None)
                    return body, {
                        "origin": "cache_revalidated",
                        "retrieved_at": cached["retrieved_at"],
                        "hash": key,
                    }
                if status == 429 or status in (500, 502, 503, 504):
                    if attempt + 1 < attempts:
                        delay = self._retry_delay(response_headers.get("retry-after"), attempt)
                        # Do not ignore a long Retry-After or hold a web request open indefinitely.
                        if delay > 10:
                            raise SourceError("retry_after_exceeds_budget")
                        self._pause(delay)
                        continue
                if status != 200:
                    raise SourceError(f"http_{status}")
                stamp = now()
                control = response_headers.get("cache-control", "").lower()
                ttl = 3600
                for directive in control.split(","):
                    if directive.strip().startswith("max-age="):
                        try:
                            ttl = min(86400, max(0, int(directive.strip().split("=")[1])))
                        except ValueError:
                            pass
                if "no-cache" in control:
                    ttl = 0
                entry = {
                    "body": base64.b64encode(content).decode(),
                    "sha256": digest(content),
                    "retrieved_at": stamp,
                    "expires": time.time() + ttl,
                    "etag": response_headers.get("etag"),
                    "modified": response_headers.get("last-modified"),
                }
                if cache and "no-store" not in control:
                    self._store(cache_file, entry)
                else:
                    self._store(cache_file, None)
                # Adapt Crossref pacing to its advertised pool rather than assuming a quota.
                if provider == "crossref":
                    try:
                        limit = float(response_headers["x-rate-limit-limit"])
                        span = float(response_headers["x-rate-limit-interval"].rstrip("s"))
                        if limit > 0 and span > 0:
                            self._last[provider] += max(0, span / limit - interval)
                    except (KeyError, ValueError):
                        pass
                return content, {"origin": "live", "retrieved_at": stamp, "hash": key}
        raise SourceError("retries_exhausted")

    def _record(self, provider, path, params, origin, status, cached=None, error=None):
        with self._guard:
            self.audit.append(
                {
                    "provider": provider,
                    "endpoint": path,
                    "parameters": {k: v for k, v in params.items() if k not in SECRET_PARAMETERS},
                    "at": now(),
                    "origin": origin,
                    "http_status": status,
                    "error_code": error,
                    "cached_retrieved_at": cached.get("retrieved_at") if cached else None,
                }
            )

    def json(self, provider, path, params=None):
        body, meta = self.get(provider, path, params, read_timeout=20 if self.db else 8)
        try:
            value = json.loads(body)
            if not isinstance(value, dict):
                raise ValueError
            return value, meta
        except (ValueError, UnicodeError):
            raise SourceError("malformed_response") from None
