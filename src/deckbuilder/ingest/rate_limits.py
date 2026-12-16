import httpx

SCRYFALL_API_HOST = "api.scryfall.com"
SCRYFALL_ENDPOINT_INTERVALS: tuple[tuple[str, float], ...] = (
    ("/cards/manifest", 6.0),
    ("/cards/search", 0.5),
    ("/cards/named", 0.5),
    ("/cards/random", 0.5),
    ("/cards/collection", 0.5),
)
SCRYFALL_DEFAULT_INTERVAL = 0.1

SPELLBOOK_HOSTS = frozenset({"json.commanderspellbook.com", "backend.commanderspellbook.com"})
SPELLBOOK_INTERVAL = 0.75

# Sem limite publicado; um pedido por segundo para não pesar no serviço.
SCROLLRACK_HOST = "scrollrack.topdeck.gg"
SCROLLRACK_INTERVAL = 1.0


def interval_for(url: httpx.URL) -> tuple[str, float] | None:
    """Chave do balde de rate limit e intervalo mínimo entre requisições, ou None se livre."""
    if url.host == SCRYFALL_API_HOST:
        for prefix, interval in SCRYFALL_ENDPOINT_INTERVALS:
            if url.path.startswith(prefix):
                return f"scryfall:{prefix}", interval
        return "scryfall:default", SCRYFALL_DEFAULT_INTERVAL
    if url.host in SPELLBOOK_HOSTS:
        return "spellbook", SPELLBOOK_INTERVAL
    if url.host == SCROLLRACK_HOST:
        return "scrollrack", SCROLLRACK_INTERVAL
    return None
