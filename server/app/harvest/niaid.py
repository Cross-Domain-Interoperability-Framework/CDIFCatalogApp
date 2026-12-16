"""Harvests dataset records from the NIAID Data Discovery Portal (https://data.niaid.nih.gov/),
an aggregator of ~6 million dataset records from some 55 repositories.

Its API is a BioThings service: give the source's address as the API base
(https://api.data.niaid.nih.gov/v1). `gather` lists dataset records with a scroll over
`/query` (asking only for each record's id and dates, to keep the listing light); `fetch` asks
`/query` for one record by its `_id` and hands on that bare record, which the NIAID converter in
server/converters turns into CDIF. The whole result set is walked each run (no `since`), so a
record no longer listed is withdrawn — unless the walk was cut short by the configured limit.

A record is a BioThings hit: schema.org content plus the index's own `_id`. The converter carries
its own portal addresses, so this harvester needs no host (unlike Socrata).
"""
import json
import urllib.parse

from app.harvest import Fetched, Gathered, Harvester, HarvestError, Item


def _lucene(value: str) -> str:
    """Escape a value for use inside a Lucene quoted phrase (`_id:"..."`)."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _modified(hit: dict):
    """The record's own modified date, for skipping unchanged records between runs."""
    for key in ("dateModified", "date", "datePublished"):
        value = hit.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _build_query(config: dict) -> str:
    """Always dataset records; the optional query and repository filter narrow that."""
    clauses = ["@type:Dataset"]
    if config.get("query"):
        clauses.append(f"({config['query']})")
    sources = config.get("source") or []
    if isinstance(sources, str):
        sources = [sources]
    if sources:
        names = " OR ".join('"%s"' % _lucene(str(s)) for s in sources)
        clauses.append(f"includedInDataCatalog.name:({names})")
    return " AND ".join(clauses)


class NiaidHarvester(Harvester):
    type = "niaid"
    title = "NIAID Data Discovery Portal"

    def validate_config(self, config: dict) -> dict:
        out = {"limit": 1000, **config}
        if not isinstance(out["limit"], int) or not 1 <= out["limit"] <= 50000:
            raise HarvestError("limit must be a whole number from 1 to 50000.")
        for key in ("query", "source"):
            if out.get(key) is not None and not isinstance(out[key], (str, list)):
                raise HarvestError(f"{key} must be text.")
        return out

    def _query(self, http, base: str, **params) -> dict:
        response = http.get(f"{base}/query?" + urllib.parse.urlencode(params))
        response.raise_for_status()
        try:
            return json.loads(response.text)
        except ValueError:
            raise HarvestError(f"{base}/query did not answer with JSON, so it is not a BioThings API.")

    def gather(self, source: dict, since, http) -> Gathered:
        # The whole result set is walked each run (no `since`): an unchanged record is recognised
        # by its modified date or content, and one no longer listed is withdrawn.
        base = source["url"].rstrip("/")
        query = _build_query(source["config"])
        limit = source["config"]["limit"]
        found, cut = [], False
        data = self._query(http, base, q=query, fetch_all="true",
                           fields="_id,date,dateModified,datePublished")
        while True:
            hits = data.get("hits") or []
            if not hits:
                break
            for hit in hits:
                rid = hit.get("_id")
                if not rid:
                    continue
                if len(found) >= limit:
                    cut = True
                    break
                url = f"{base}/query?" + urllib.parse.urlencode({"q": '_id:"%s"' % _lucene(rid), "size": 5})
                found.append(Item(identifier=rid, url=url, modified=_modified(hit)))
            scroll = data.get("_scroll_id")
            if cut or not scroll:
                break
            data = self._query(http, base, scroll_id=scroll)
        if not found:
            raise HarvestError(f"No NIAID dataset records match: {query}")
        return Gathered(items=found, complete=not cut)

    def fetch(self, source: dict, item: Item, http) -> Fetched:
        response = http.get(item.url)
        response.raise_for_status()
        body = json.loads(response.text)
        hit = next((h for h in (body.get("hits") or []) if h.get("_id") == item.identifier), None)
        if hit is None:
            raise HarvestError(f"The portal returned no record with _id {item.identifier}.")
        return Fetched(content=json.dumps(hit), content_type="application/json")
