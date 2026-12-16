import gzip
import hashlib
from pathlib import Path

import httpx
import pytest
import respx

from deckbuilder.ingest.http import USER_AGENT, FetchError
from deckbuilder.ingest.rate_limits import interval_for
from tests.ingest.fakes import FakeClock, make_client

API = "https://api.scryfall.com"


@respx.mock
def test_sends_user_agent_and_accept() -> None:
    route = respx.get(f"{API}/bulk-data").respond(json={"data": []})
    with make_client() as client:
        client.get_json(f"{API}/bulk-data")
    request = route.calls.last.request
    assert request.headers["User-Agent"] == USER_AGENT
    assert request.headers["Accept"] == "application/json"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (f"{API}/cards/search?q=x", ("scryfall:/cards/search", 0.5)),
        (f"{API}/cards/collection", ("scryfall:/cards/collection", 0.5)),
        (f"{API}/cards/manifest", ("scryfall:/cards/manifest", 6.0)),
        (f"{API}/bulk-data", ("scryfall:default", 0.1)),
        ("https://data.scryfall.io/oracle-cards/x.jsonl.gz", None),
        ("https://json.commanderspellbook.com/variants.json.gz", ("spellbook", 0.75)),
    ],
)
def test_interval_per_endpoint(url: str, expected: tuple[str, float] | None) -> None:
    assert interval_for(httpx.URL(url)) == expected


@respx.mock
def test_throttle_waits_between_calls_to_same_endpoint() -> None:
    respx.get(f"{API}/cards/search").respond(json={})
    clock = FakeClock()
    with make_client(clock) as client:
        client.get_json(f"{API}/cards/search")
        client.get_json(f"{API}/cards/search")
    assert clock.sleeps == [0.5]


@respx.mock
def test_file_host_is_not_throttled() -> None:
    respx.get("https://data.scryfall.io/a").respond(json={})
    clock = FakeClock()
    with make_client(clock) as client:
        client.get_json("https://data.scryfall.io/a")
        client.get_json("https://data.scryfall.io/a")
    assert clock.sleeps == []


@respx.mock
def test_429_pauses_30_seconds_then_retries() -> None:
    respx.get(f"{API}/bulk-data").mock(
        side_effect=[httpx.Response(429), httpx.Response(200, json={"ok": True})]
    )
    clock = FakeClock()
    with make_client(clock) as client:
        assert client.get_json(f"{API}/bulk-data") == {"ok": True}
    assert clock.sleeps == [30.0]


@respx.mock
def test_429_respects_longer_retry_after() -> None:
    respx.get(f"{API}/bulk-data").mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "45"}),
            httpx.Response(200, json={}),
        ]
    )
    clock = FakeClock()
    with make_client(clock) as client:
        client.get_json(f"{API}/bulk-data")
    assert clock.sleeps == [45.0]


@respx.mock
def test_gives_up_after_three_retries() -> None:
    route = respx.get(f"{API}/bulk-data").respond(429)
    clock = FakeClock()
    with make_client(clock) as client, pytest.raises(FetchError, match="HTTP 429"):
        client.get_json(f"{API}/bulk-data")
    assert route.call_count == 4
    assert clock.sleeps == [30.0, 60.0, 120.0]


@respx.mock
def test_server_error_retries_with_short_backoff() -> None:
    respx.get(f"{API}/bulk-data").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json={})]
    )
    clock = FakeClock()
    with make_client(clock) as client:
        client.get_json(f"{API}/bulk-data")
    assert clock.sleeps == [1.0]


@respx.mock
def test_client_error_fails_without_retry() -> None:
    route = respx.get(f"{API}/cards/x").respond(404, json={"details": "not found"})
    with make_client() as client, pytest.raises(FetchError, match="HTTP 404"):
        client.get_json(f"{API}/cards/x")
    assert route.call_count == 1


@respx.mock
def test_download_writes_file_and_returns_hash(tmp_path: Path) -> None:
    body = b"linha 1\nlinha 2\n" * 1000
    respx.get("https://data.scryfall.io/f.gz").respond(content=body)
    dest = tmp_path / "sub" / "f.gz"
    with make_client() as client:
        sha256, size = client.download("https://data.scryfall.io/f.gz", dest)
    assert dest.read_bytes() == body
    assert sha256 == hashlib.sha256(body).hexdigest()
    assert size == len(body)
    assert not (tmp_path / "sub" / "f.gz.part").exists()


@respx.mock
def test_download_keeps_bytes_compressed_when_server_sends_content_encoding(
    tmp_path: Path,
) -> None:
    compressed = gzip.compress(b'{"variants": []}')
    respx.get("https://json.commanderspellbook.com/variants.json.gz").respond(
        content=compressed, headers={"Content-Encoding": "gzip"}
    )
    dest = tmp_path / "variants.json.gz"
    with make_client() as client:
        client.download("https://json.commanderspellbook.com/variants.json.gz", dest)
    assert dest.read_bytes() == compressed


@respx.mock
def test_failed_download_keeps_existing_file(tmp_path: Path) -> None:
    respx.get("https://data.scryfall.io/f.gz").respond(500)
    dest = tmp_path / "f.gz"
    dest.write_bytes(b"anterior")
    with make_client() as client, pytest.raises(FetchError):
        client.download("https://data.scryfall.io/f.gz", dest)
    assert dest.read_bytes() == b"anterior"
    assert not (tmp_path / "f.gz.part").exists()
