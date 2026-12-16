import hashlib
import time
from collections.abc import Callable
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import httpx

from deckbuilder import __version__
from deckbuilder.ingest.rate_limits import interval_for

USER_AGENT = f"DeckBuilder/{__version__}"
RATE_LIMIT_PAUSE_SECONDS = 30.0
MAX_RETRIES = 3
CHUNK_SIZE = 1 << 20

IntervalRule = Callable[[httpx.URL], tuple[str, float] | None]


class FetchError(Exception):
    pass


def _default_http() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=httpx.Timeout(30.0, read=120.0),
        follow_redirects=True,
    )


def _retry_after_seconds(response: httpx.Response) -> float:
    try:
        return float(response.headers.get("Retry-After", "0"))
    except ValueError:
        return 0.0


class RateLimitedClient:
    """Intervalo mínimo por endpoint e nova tentativa em 429, 5xx e falha de rede."""

    def __init__(
        self,
        http: httpx.Client | None = None,
        interval_rule: IntervalRule = interval_for,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = http or _default_http()
        self._interval_rule = interval_rule
        self._sleep = sleep
        self._clock = clock
        self._next_allowed: dict[str, float] = {}

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._http.close()

    def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        return self.request("GET", url, params=params).json()

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        last_error = ""
        for attempt in range(MAX_RETRIES + 1):
            self._throttle(url)
            try:
                response = self._http.request(method, url, **kwargs)
            except httpx.TransportError as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                delay = 2.0**attempt
            else:
                retry_delay = self._retry_delay(response, attempt)
                if retry_delay is None:
                    return response
                last_error = f"HTTP {response.status_code}"
                delay = retry_delay
            if attempt < MAX_RETRIES:
                self._sleep(delay)
        raise FetchError(f"{method} {url} falhou após {MAX_RETRIES + 1} tentativas: {last_error}")

    def download(self, url: str, dest: Path) -> tuple[str, int]:
        """Baixa em streaming para `dest` e devolve (sha256, bytes). Só troca o arquivo no fim."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        partial = dest.with_name(dest.name + ".part")
        last_error = ""
        try:
            for attempt in range(MAX_RETRIES + 1):
                self._throttle(url)
                try:
                    with self._http.stream("GET", url) as response:
                        retry_delay = self._retry_delay(response, attempt)
                        if retry_delay is None:
                            digest, size = _write_stream(response, partial)
                            partial.replace(dest)
                            return digest, size
                        last_error = f"HTTP {response.status_code}"
                        delay = retry_delay
                except httpx.TransportError as exc:
                    last_error = f"{type(exc).__name__}: {exc}"
                    delay = 2.0**attempt
                if attempt < MAX_RETRIES:
                    self._sleep(delay)
        finally:
            partial.unlink(missing_ok=True)
        raise FetchError(f"GET {url} falhou após {MAX_RETRIES + 1} tentativas: {last_error}")

    def _retry_delay(self, response: httpx.Response, attempt: int) -> float | None:
        status = response.status_code
        if status == 429:
            return max(RATE_LIMIT_PAUSE_SECONDS * 2.0**attempt, _retry_after_seconds(response))
        if status >= 500:
            return 2.0**attempt
        if status >= 400:
            response.read()
            raise FetchError(f"{response.request.method} {response.request.url}: HTTP {status}")
        return None

    def _throttle(self, url: str) -> None:
        rule = self._interval_rule(httpx.URL(url))
        if rule is None:
            return
        key, interval = rule
        now = self._clock()
        allowed = self._next_allowed.get(key, now)
        if allowed > now:
            self._sleep(allowed - now)
        self._next_allowed[key] = max(now, allowed) + interval


def _write_stream(response: httpx.Response, target: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with target.open("wb") as fh:
        for chunk in response.iter_raw(CHUNK_SIZE):
            fh.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size
