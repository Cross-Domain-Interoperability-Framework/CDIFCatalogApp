"""Harvests the datasets of a Socrata open-data portal (data.cdc.gov, data.wa.gov and many
government portals).

A portal lists its assets through the Socrata Discovery API at `{portal}/api/catalog/v1`, paged
by `offset` and `limit`. Each dataset's native metadata is the "view" the portal serves at
`{portal}/api/views/{id}.json`, and that view is what becomes one CDIF record. The catalog mixes
datasets with stories and other asset kinds; only `resource.type == "dataset"` entries are taken.

A view does not name its portal, so the host is taken from the source's address and handed to the
converter (through the record's own URL). The whole catalogue is walked each run; a dataset's own
`updatedAt` is its modified date, so an unchanged one is not fetched again, and one no longer
listed is known to be gone — unless the walk was cut short by the configured limit.
"""
import json
from urllib.parse import urlsplit

from app.harvest import Fetched, Gathered, Harvester, HarvestError, Item

PAGE = 1000  # how many catalog entries to ask for at once (the Discovery API's own maximum)


class SocrataHarvester(Harvester):
    type = "socrata"
    title = "Socrata open-data portal"

    def validate_config(self, config: dict) -> dict:
        out = {"limit": 5000, **config}
        if not isinstance(out["limit"], int) or not 1 <= out["limit"] <= 100000:
            raise HarvestError("limit must be a whole number from 1 to 100000.")
        return out

    def gather(self, source: dict, since, http) -> Gathered:
        # The whole portal is walked each run, so `since` is not used: an unchanged dataset is
        # recognised by its modified date (below) or its content, and one no longer listed is gone.
        host = urlsplit(source["url"]).netloc
        if not host:
            raise HarvestError("The address must be a Socrata portal, such as https://data.cdc.gov.")
        base = f"https://{host}"
        limit = source["config"]["limit"]
        found, offset, total, cut = [], 0, None, False
        while True:
            response = http.get(f"{base}/api/catalog/v1?offset={offset}&limit={PAGE}")
            response.raise_for_status()
            try:
                body = json.loads(response.text)
            except ValueError:
                raise HarvestError(f"{base}/api/catalog/v1 did not answer with JSON, so it is not a Socrata portal.")
            if total is None:
                total = body.get("resultSetSize")
            results = body.get("results") or []
            if not results:
                break
            for entry in results:
                resource = entry.get("resource") or {}
                if resource.get("type") != "dataset" or not resource.get("id"):
                    continue  # stories and other asset kinds are not datasets
                if len(found) >= limit:
                    cut = True
                    break
                view = f"{base}/api/views/{resource['id']}.json"
                found.append(Item(identifier=view, url=view, modified=resource.get("updatedAt")))
            if cut:
                break
            offset += len(results)
            if len(results) < PAGE or (total is not None and offset >= total):
                break
        if not found and offset == 0:
            raise HarvestError(f"{base} lists no datasets through its Socrata Discovery API.")
        # Cut short by the limit, the list is not everything the portal holds: nothing may be
        # withdrawn on its word.
        return Gathered(items=found, complete=not cut)

    def fetch(self, source: dict, item: Item, http) -> Fetched:
        response = http.get(item.url)
        response.raise_for_status()
        return Fetched(content=response.text, content_type=response.headers.get("content-type"))
