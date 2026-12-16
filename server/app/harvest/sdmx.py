"""Harvests dataflows from an SDMX-REST structure API (BIS, ECB, ABS and many statistical
agencies), one CDIF record per dataflow.

Give the source's address as the SDMX-REST root (for example https://stats.bis.org/api/v1/).
`gather` lists the dataflows with `dataflow/{agency}/all/latest`; `fetch` asks for one dataflow
with everything it references (`?references=all&detail=referencepartial`), which is the dataflow,
its data structure definition, concept schemes and the codelists' used codes. The SDMX converter
in server/converters turns that message into CDIF. The whole list is walked each run, so a
dataflow no longer listed is withdrawn unless the walk was cut short by the configured limit.

The endpoint the converter needs for the record's addresses is taken from the record's own URL
(converters.NEEDS_SOURCE); this harvester supplies no extra context of its own.
"""
from lxml import etree

from app.harvest import Fetched, Gathered, Harvester, HarvestError, Item

# The media type and the structure-message namespaces of SDMX-ML 2.1.
ACCEPT = "application/vnd.sdmx.structure+xml;version=2.1"
NS = {
    "mes": "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message",
    "str": "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/structure",
}
PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)


class SdmxHarvester(Harvester):
    type = "sdmx"
    title = "SDMX structure API"

    def validate_config(self, config: dict) -> dict:
        out = {"limit": 1000, "agency": "all", **config}
        if not isinstance(out["limit"], int) or not 1 <= out["limit"] <= 50000:
            raise HarvestError("limit must be a whole number from 1 to 50000.")
        if not isinstance(out["agency"], str) or not out["agency"].strip():
            raise HarvestError("agency must be text: an SDMX agency id, or 'all'.")
        return out

    def _base(self, source: dict) -> str:
        return source["url"].rstrip("/") + "/"

    def gather(self, source: dict, since, http) -> Gathered:
        # The whole list is walked each run (no `since`): a dataflow no longer listed is withdrawn.
        base = self._base(source)
        agency = source["config"]["agency"].strip()
        limit = source["config"]["limit"]
        response = http.get(f"{base}dataflow/{agency}/all/latest", headers={"Accept": ACCEPT})
        response.raise_for_status()
        try:
            root = etree.fromstring(response.content, PARSER)
        except etree.XMLSyntaxError:
            raise HarvestError(f"{base}dataflow did not answer with SDMX-ML, so it is not an SDMX structure API.")
        found, cut = [], False
        for df in root.findall("mes:Structures/str:Dataflows/str:Dataflow", NS):
            agency_id, flow_id, version = df.get("agencyID"), df.get("id"), df.get("version")
            if not (agency_id and flow_id and version):
                continue
            if len(found) >= limit:
                cut = True
                break
            identifier = f"{base}dataflow/{agency_id}/{flow_id}/{version}"
            url = identifier + "?references=all&detail=referencepartial"
            found.append(Item(identifier=identifier, url=url, modified=df.get("validFrom")))
        if not found:
            raise HarvestError(f"{base}dataflow/{agency}/all/latest lists no dataflows.")
        return Gathered(items=found, complete=not cut)

    def fetch(self, source: dict, item: Item, http) -> Fetched:
        response = http.get(item.url, headers={"Accept": ACCEPT})
        response.raise_for_status()
        return Fetched(content=response.text, content_type=response.headers.get("content-type"))
