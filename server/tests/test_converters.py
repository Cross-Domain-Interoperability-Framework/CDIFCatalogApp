"""The converters from the CDIF `converters` repository, a git submodule at server/converters.

These tests need the submodule checked out and fail, not skip, without it. They run the real
converters on their own example files, so they also catch a submodule update that changes how a
converter is called.
"""
import json
from pathlib import Path

import pytest
import yaml

from app import validate
from app.harvest import HarvestError, convert, converters
from app.harvest.detect import FORMATS, Detected, detect

ROOT = Path(__file__).parents[1] / "converters"


def example(folder: str, pattern: str) -> str:
    found = sorted((ROOT / folder).rglob(pattern))
    assert found, f"no {pattern} under server/converters/{folder}: run `git submodule update --init --recursive`"
    return found[0].read_text(encoding="utf-8")


def of_format(folder: str, pattern: str, fmt: str) -> str:
    for path in sorted((ROOT / folder).rglob(pattern)):
        text = path.read_text(encoding="utf-8", errors="replace")
        if detect(text).format == fmt:
            return text
    raise AssertionError(f"no {fmt} example under server/converters/{folder}")


def test_the_submodule_is_where_the_server_looks_for_it():
    assert converters.ROOT == ROOT and (ROOT / "ISO19115" / "iso_to_cdif.py").is_file()


def test_every_connected_format_is_one_the_detector_knows_and_names_a_converter_for():
    for fmt in converters.CONNECTED:
        assert FORMATS[fmt][1], fmt


@pytest.mark.parametrize("fmt", [
    # The ISO 19139 converter emits schema:termsOfService on a distribution as a scalar, but
    # CoreDiscovery at mBB snapshot-2026-12-08 requires a list. That is a converters-repository
    # defect, not one this catalog can fix (the schema is a pinned mBB file, the converter a
    # submodule). Remove this xfail when the converters submodule is bumped past the fix.
    pytest.param("iso19139", marks=pytest.mark.xfail(
        reason="ISO 19139 converter emits a scalar schema:termsOfService; schema wants a list", strict=True)),
    "iso19115-2", "iso19115-3"])
def test_each_iso_flavour_converts_to_a_record_that_passes_the_profile(fmt):
    text = of_format("ISO19115/examples", "*.xml", fmt)
    record = validate.declare("CoreDiscovery", convert.to_cdif(detect(text), text))
    report = validate.check_record("CoreDiscovery", record)
    assert [f for f in report["findings"] if f["severity"] == "violation"] == []
    assert record["schema:name"] and record["@id"]


@pytest.mark.parametrize("folder, pattern, fmt", [
    ("DDI/Examples/XML", "MWI-CHLINELIST-*.xml", "ddi-1.2.2"),
    ("DDICodebook/Examples/XML", "dataverse-*.xml", "ddi-codebook-2.5"),
])
def test_each_ddi_codebook_version_converts_to_one_nested_record_that_passes_the_profile(folder, pattern, fmt):
    # framed=True: the code lists are embedded in the record, not separate nodes of a graph
    text = of_format(folder, pattern, fmt)
    record = validate.declare("CoreDiscovery", convert.to_cdif(detect(text), text))
    assert "@graph" not in record and record["schema:variableMeasured"]
    assert validate.check_record("CoreDiscovery", record)["valid"] is True


def test_a_ddi_cdi_xml_record_converts_to_a_record_that_passes_the_profile():
    text = of_format("DDI-CDI/Examples", "*.xml", "ddicdi-xml")
    record = validate.declare("CoreDiscovery", convert.to_cdif(detect(text), text))
    assert validate.check_record("CoreDiscovery", record)["valid"] is True


def test_a_datacite_record_converts_to_a_record_that_passes_the_profile_it_reaches():
    text = of_format("DataCite/examples", "*.xml", "datacite-xml")
    record, profile = convert.claim(convert.to_cdif(detect(text), text), "CoreDiscovery")
    assert validate.check_record(profile, record)["valid"] is True
    assert record["schema:name"] and record["@id"].startswith("http")


def test_a_file_of_several_datacite_records_is_refused_in_words():
    one = of_format("DataCite/examples", "*.xml", "datacite-xml")
    one = one[one.index("<resource"):] if "<resource" in one else one[one.index("?>") + 2:]
    with pytest.raises(HarvestError, match="2 DataCite records"):
        converters.datacite(f"<records>{one}{one}</records>")


@pytest.mark.parametrize("folder, pattern, fmt", [
    ("soso", "*.json", "schemaorg-jsonld"),
    ("croissant", "*.jsonld", "croissant"),
    ("ROCrate", "*.json", "rocrate"),
    ("UMM/examples", "*.json", "umm-c"),
    ("DDI-CDI/Examples", "*.json", "ddicdi-jsonld"),
    ("DublinCore/examples", "*.xml", "dublin-core"),
    ("EML/examples", "*.xml", "eml"),
    ("FGDC/examples", "*.xml", "fgdc"),
    ("OGCServices/examples", "*.xml", "ogc-capabilities"),
    ("STAC/examples", "*.json", "stac"),
])
def test_the_other_connected_converters_run_and_return_one_record(folder, pattern, fmt):
    # These produce records that do not all pass the pinned CoreDiscovery profile yet; that is
    # recorded in docs/design.md. What is checked here is that each can be called and answers.
    text = of_format(folder, pattern, fmt)
    record = convert.to_cdif(detect(text), text)
    assert isinstance(record, dict) and "@graph" not in record and record.get("schema:name")
    validate.check_record("CoreDiscovery", validate.declare("CoreDiscovery", record))  # must not raise


def test_a_converter_that_fails_is_reported_in_words_not_as_a_crash(monkeypatch):
    def broken(content):
        raise KeyError("fileIdentifier")

    monkeypatch.setitem(convert.CONVERTERS, "iso19139", broken)
    with pytest.raises(HarvestError, match="ISO 19139 XML, but it could not be converted to CDIF: KeyError"):
        convert.to_cdif(Detected("iso19139", "xml"), "<x/>")


def test_a_converter_that_returns_a_graph_of_nodes_is_reported(monkeypatch):
    # as the DDI converters did before they were asked for framed=True
    monkeypatch.setitem(convert.CONVERTERS, "ddi-1.2.2", lambda content: {"@context": {}, "@graph": [{}, {}, {}]})
    with pytest.raises(HarvestError, match="graph of 3 nodes"):
        convert.to_cdif(Detected("ddi-1.2.2", "xml"), "<codeBook/>")


def test_a_file_holding_several_iso_records_is_refused():
    one = of_format("ISO19115/examples", "*.xml", "iso19139").split("?>", 1)[-1]
    wrapped = f'<csw:GetRecordsResponse xmlns:csw="http://www.opengis.net/cat/csw/2.0.2">{one}{one}</csw:GetRecordsResponse>'
    assert detect(wrapped).format == "csw-response"
    with pytest.raises(HarvestError, match="holds 2 ISO metadata records"):
        convert.to_cdif(detect(wrapped), wrapped)


def test_a_csw_response_wrapping_one_iso_record_converts():
    one = of_format("ISO19115/examples", "*.xml", "iso19139").split("?>", 1)[-1]
    wrapped = f'<csw:GetRecordByIdResponse xmlns:csw="http://www.opengis.net/cat/csw/2.0.2">{one}</csw:GetRecordByIdResponse>'
    assert convert.to_cdif(detect(wrapped), wrapped)["schema:name"]


CORE, DISCOVERY = "https://w3id.org/cdif/core/2.0", "https://w3id.org/cdif/discovery/2.0"
# A minimal record that meets the (tightened) cdifCore presence: an IRI dataset with a name,
# identifier, dateModified, a catalog-record subjectOf, a licence, and a landing page.
DATASET = {
    "@context": {"schema": "http://schema.org/", "dcterms": "http://purl.org/dc/terms/", "dcat": "http://www.w3.org/ns/dcat#",
                 "prov": "http://www.w3.org/ns/prov#", "cdi": "http://ddialliance.org/Specification/DDI-CDI/1.0/RDF/"},
    "@id": "https://example.org/d", "@type": ["schema:Dataset"], "schema:name": "A dataset",
    "schema:identifier": "https://example.org/d",
    "schema:dateModified": "2024-03-30",
    "schema:url": "https://example.org/d/landing",
    "schema:license": [{"@type": ["schema:CreativeWork"], "schema:name": "CC BY 4.0",
                        "schema:url": "https://creativecommons.org/licenses/by/4.0/"}],
    "schema:subjectOf": {"@id": "https://example.org/d#metadata", "@type": ["schema:Dataset"],
                         "schema:additionalType": [{"@id": "dcat:CatalogRecord"}],
                         "schema:about": {"@id": "https://example.org/d"},
                         "dcterms:conformsTo": [{"@id": "https://w3id.org/cdif/manifest/2.0"}, {"@id": "https://example.org/other"}]},
}


def test_the_levels_a_converted_record_claims_follow_its_content():
    assert converters.conformance(DATASET) == (CORE,)
    assert converters.conformance({**DATASET, "schema:temporalCoverage": ["2020/2021"]}) == (CORE, DISCOVERY)
    record, profile = convert.claim(json.loads(json.dumps(DATASET)), "CoreDiscovery")
    # the claim it arrived with is replaced; a claim that is not a CDIF level is kept
    assert [c["@id"] for c in record["schema:subjectOf"]["dcterms:conformsTo"]] == [CORE, "https://example.org/other"]
    assert profile == "cdifCore"
    record, profile = convert.claim({**json.loads(json.dumps(DATASET)), "schema:spatialCoverage": [{"schema:name": "Here"}]}, "CoreDiscovery")
    assert profile == "CoreDiscovery"


def test_a_level_whose_content_rules_are_broken_is_not_claimed():
    activity = {"@type": ["prov:Activity", "schema:Action"], "schema:actionProcess": {"@type": "schema:HowTo"}}
    with_activity = {**DATASET, "prov:wasGeneratedBy": [activity]}
    reached = converters.conformance(with_activity)
    module = converters._script("validation/detect_conformance.py")
    unchecked = tuple(module.detect_cdif_conformance(with_activity, do_shacl=False))
    assert "https://w3id.org/cdif/provenance/1.0" in unchecked  # its marks are there
    assert "https://w3id.org/cdif/provenance/1.0" not in reached  # but a method must have a name


LISTED = yaml.safe_load((converters.APP / "profile-sources.yaml").read_text(encoding="utf-8"))
DDE = "https://w3id.org/cdif/dde/1.0/"


def described(group):
    folder = converters.APP / LISTED[group]["folder"]
    return folder, [json.loads(f.read_text(encoding="utf-8")) for f in sorted(folder.rglob("conformance.json"))]


def switched_on(monkeypatch, *names):
    """Look for these groups, whatever the list says."""
    on = {n: {**LISTED[n], "folder": converters.APP / LISTED[n]["folder"]} for n in LISTED if n in names}
    monkeypatch.setattr(converters, "sources", lambda: on)


def held_example(name):
    return json.loads((Path(__file__).parent / "fixtures" / name).read_text(encoding="utf-8"))


def test_the_list_of_profiles_looks_for_the_cdif_levels_first_and_only_those_unless_changed():
    assert list(LISTED)[0] == "cdif" and "claims_under" not in LISTED["cdif"]
    assert [name for name, group in LISTED.items() if group["enabled"]] == ["cdif"]
    assert list(converters.sources()) == ["cdif"]
    for name, group in LISTED.items():
        folder, profiles = described(name)
        assert profiles, name
        addresses = [p["conformsTo"] for p in profiles]
        assert len(set(addresses)) == len(addresses), name  # one description per address
        if "claims_under" in group:
            assert [a for a in addresses if not a.startswith(group["claims_under"])] == [], name


@pytest.mark.parametrize("group", list(LISTED))
def test_every_rule_file_a_profile_names_is_held_here_so_none_is_fetched(group):
    folder, profiles = described(group)
    named = sorted(p["validityShapes"] for p in profiles if p.get("validityShapes"))
    assert [n for n in named if not (folder / n).is_file()] == []
    assert sorted(f.relative_to(folder).as_posix() for f in folder.rglob("*.shacl")) == named


def test_the_cdif_group_holds_every_level_the_script_itself_knows():
    module = converters._script("validation/detect_conformance.py")
    held = {p["conformsTo"] for p in described("cdif")[1]}
    assert sorted({c["uri"] for c in module.CONFORMANCE_CLASSES} - held) == []


def test_a_cdif_profile_beyond_the_six_levels_is_found():
    assert "https://w3id.org/cdif/access/1.0" in converters.conformance(held_example("cdifAccess/exampleCdifAccess.json"))


def test_a_group_switched_off_is_not_looked_for_and_its_claims_are_left_alone():
    record = held_example("dde/exampleDDEDataset.json")
    found = converters.conformance(record)
    assert CORE in found and [u for u in found if u.startswith(DDE)] == []


@pytest.mark.parametrize("name, expected", [
    ("exampleDDEDataset.json", {"DDEDataset", "DDEDiscovery"}),
    # two resource types: every profile the content fits is claimed
    ("exampleDDEFunctionalResource.json", {"DDEFunctionalResource", "DDESoftware", "DDEDiscovery"}),
    ("exampleDDECollection.json", {"DDECollection", "DDEDiscovery"}),
])
def test_with_the_dde_group_switched_on_a_record_claims_every_dde_profile_it_fits(monkeypatch, name, expected):
    switched_on(monkeypatch, "cdif", "dde")
    record = held_example("dde/" + name)
    declared = {c["@id"] for c in record["schema:subjectOf"]["dcterms:conformsTo"] if c["@id"].startswith(DDE)}
    found = converters.conformance(record)
    assert {u[len(DDE):] for u in found if u.startswith(DDE)} == expected
    assert declared <= set(found)  # what the example says of itself is among them
    written = [c["@id"] for c in converters.declare(record, found)["schema:subjectOf"]["dcterms:conformsTo"]]
    assert written == list(found)


def test_a_dde_profile_is_not_claimed_without_what_it_requires(monkeypatch):
    switched_on(monkeypatch, "cdif", "dde")
    record = held_example("dde/exampleDDECollection.json")
    del record["schema:hasPart"]  # no members listed, so no manifest level to build on
    found = converters.conformance(record)
    assert DDE + "DDECollection" not in found and DDE + "DDEDiscovery" in found


def test_a_record_that_reaches_no_level_gets_the_fallback_claim_so_the_check_can_say_why():
    bare = {k: v for k, v in json.loads(json.dumps(DATASET)).items() if k != "schema:identifier"}
    record, profile = convert.claim(bare, "CoreDiscovery")
    assert profile == "CoreDiscovery"
    assert {CORE, DISCOVERY} <= {c["@id"] for c in record["schema:subjectOf"]["dcterms:conformsTo"]}


def test_declaring_conformance_adds_what_is_missing_and_keeps_what_is_there():
    record = {"schema:subjectOf": {"dcterms:conformsTo": [{"@id": "https://w3id.org/cdif/core/2.0"}, {"@id": "https://example.org/other"}]}}
    listed = [c["@id"] for c in validate.declare("CoreDiscovery", record)["schema:subjectOf"]["dcterms:conformsTo"]]
    assert listed == ["https://w3id.org/cdif/core/2.0", "https://example.org/other", "https://w3id.org/cdif/discovery/2.0"]
    assert validate.declare("CoreDiscovery", {"schema:name": "no catalog record"}) == {"schema:name": "no catalog record"}


def test_a_record_with_no_identifier_or_prefixes_is_reported_not_crashed_on():
    report = validate.check_record("CoreDiscovery", {"@type": ["schema:Dataset"], "schema:name": "Bare"})
    assert report["valid"] is False and any(f["property"] == "@id" for f in report["findings"])
