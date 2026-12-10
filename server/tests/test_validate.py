"""The validation endpoint, against the profile's own examples and failing cases (copied from
metadataBuildingBlocks into fixtures/) and against records shaped the way the form produces them."""
import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import validate
from app.main import app

FIXTURES = Path(__file__).parent / "fixtures" / "CoreDiscovery"
FORM_DEFAULTS = Path(__file__).parent / "fixtures" / "form-defaults.json"
SPEC = validate.load("CoreDiscovery")


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def violations(findings, prop=None):
    return [f for f in findings if f["severity"] == "violation" and (prop is None or f["path"][:1] == [prop])]


@pytest.mark.parametrize(
    "name", ["exampleCDIFDiscovery.json", "exampleCDIFDiscoveryComplete.json", "exampleCDIFDiscoveryMinimal.json"]
)
def test_the_profiles_own_examples_pass_unaltered(name):
    record = fixture(name)
    assert validate.schema_findings(SPEC, record) == []
    assert violations(validate.shacl_findings(SPEC, record)) == []


@pytest.mark.parametrize("name, prop", [("name-fail.json", "schema:name"), ("description-fail.json", "schema:description")])
def test_failing_cases_fail_for_their_named_reason(name, prop):
    found = validate.schema_findings(SPEC, fixture(name))
    assert [f["path"] for f in found] == [[prop]]


CORE = validate.load("cdifCore")
CORE_FIXTURES = FIXTURES.parent / "cdifCore"


@pytest.mark.parametrize("name", ["exampleCdifCore.json", "exampleCdifCoreComplete.json", "exampleCdifCoreMinimal.json"])
def test_the_core_levels_own_examples_pass_unaltered(name):
    record = json.loads((CORE_FIXTURES / name).read_text(encoding="utf-8"))
    assert validate.schema_findings(CORE, record) == []
    assert violations(validate.shacl_findings(CORE, record)) == []


@pytest.mark.parametrize("name, prop", [("name-fail.json", "schema:name"), ("dateModified-fail.json", "schema:dateModified")])
def test_the_core_levels_failing_cases_fail_for_their_named_reason(name, prop):
    found = validate.schema_findings(CORE, json.loads((CORE_FIXTURES / name).read_text(encoding="utf-8")))
    assert [f["path"] for f in found] == [[prop]]
    assert found[0]["message"] == "should be text"


def blank():
    return json.loads(FORM_DEFAULTS.read_text(encoding="utf-8"))


def filled():
    doc = blank()
    doc.update({
        "schema:name": "Zircon ages",
        "schema:identifier": "https://doi.org/10.5555/x",
        "schema:dateModified": "2024-03-30",
        "schema:url": "https://repository.example/1",
        "schema:description": "Ages of 40 zircons.",
        "schema:keywords": ["zircon"],
        # shapes the pickers and the DOI pre-fill write: a type as one word, not a list
        "schema:creator": {"@list": [
            {"@type": "schema:Person", "schema:name": "María Ortiz",
             "schema:identifier": "https://orcid.org/0000-0002-1825-0097",
             "schema:affiliation": {"@type": "schema:Organization", "schema:name": "Example University"}},
            {"@type": "schema:Person"},  # a row added by hand and left empty
        ]},
        "schema:publisher": {"@type": "schema:Organization", "schema:name": "Repo", "schema:identifier": "https://ror.org/035a68863"},
        "schema:license": [{"@type": "schema:CreativeWork", "schema:name": "CC BY 4.0",
                            "schema:url": "https://creativecommons.org/licenses/by/4.0/"}],
        "schema:contributor": [{"@type": "schema:Person", "schema:name": "K Lee", "schema:roleName": "editor"}],
        "schema:funding": [{"schema:funder": {"@type": "schema:Organization", "schema:name": "NSF"}}],
    })
    return doc


def test_a_blank_form_is_invalid_and_every_violation_points_at_a_field():
    report = validate.check("CoreDiscovery", blank())
    assert report["valid"] is False
    bad = violations(report["findings"])
    assert all(f["property"] for f in bad)
    assert {f["property"] for f in bad} >= {"schema:name", "schema:identifier", "schema:dateModified", "schema:license"}
    # one finding per problem: the schema and the rules both notice a missing name
    assert len(violations(report["findings"], "schema:name")) == 1
    # nothing the author cannot see or fix is reported
    assert not [f for f in report["findings"] if f["property"] in ("@id", "@context", "schema:subjectOf")]


def test_a_record_filled_in_through_the_form_is_valid():
    report = validate.check("CoreDiscovery", filled())
    assert violations(report["findings"]) == []
    assert report["valid"] is True
    authors = report["record"]["schema:creator"]["@list"]
    assert len(authors) == 1 and authors[0]["@type"] == ["schema:Person"]  # empty row dropped, type made a list


def test_an_access_condition_with_no_address_is_kept_as_text_and_stands_in_for_a_licence():
    doc = filled()
    del doc["schema:license"]
    doc["schema:conditionsOfAccess"] = [
        {"@type": "schema:CreativeWork", "schema:name": "Registration required", "schema:description": "", "schema:url": ""},
        {"@type": "schema:CreativeWork", "schema:name": "Embargo", "schema:description": "Until 2027."},
        {"@type": "schema:CreativeWork", "schema:name": "Terms", "schema:url": "https://repository.example/terms"},
    ]
    report = validate.check("CoreDiscovery", doc)
    assert violations(report["findings"]) == []
    kept = report["record"]["schema:conditionsOfAccess"]
    assert kept[:2] == ["Registration required", "Embargo: Until 2027."]
    assert kept[2]["schema:url"] == "https://repository.example/terms"


def test_a_licence_with_no_address_is_kept_as_text():
    doc = filled()
    doc["schema:license"] = [{"@type": "schema:CreativeWork", "schema:name": "open access"}]
    report = validate.check("CoreDiscovery", doc)
    assert violations(report["findings"]) == []
    assert report["record"]["schema:license"] == ["open access"]


def test_spaces_around_a_pasted_address_do_not_make_it_a_fault():
    doc = filled()
    address = "https://creativecommons.org/licenses/by/4.0/"
    doc["schema:license"] = [{"@type": "schema:CreativeWork", "schema:name": "CC BY 4.0", "schema:url": f" {address} "}]
    report = validate.check("CoreDiscovery", doc)
    assert violations(report["findings"]) == []
    assert report["record"]["schema:license"][0]["schema:url"] == address


def test_groups_are_given_the_type_markers_the_form_cannot_hold():
    # Each of these groups is as the form writes it: no type marker, because the form has no
    # field for one and its files give no default.
    doc = filled()
    doc["schema:variableMeasured"] = [
        {"schema:name": "temperature", "schema:unitText": "degrees Celsius", "schema:description": "air temperature"}
    ]
    doc["prov:wasGeneratedBy"] = [{"prov:used": ["mass spectrometer"]}]
    doc["schema:funding"] = [{
        "@type": "schema:MonetaryGrant", "schema:name": "Grant 1",
        "schema:identifier": {"schema:propertyID": "https://example.org/grants", "schema:value": "G-1"},
    }]
    report = validate.check("CoreDiscovery", doc)
    assert [f for f in violations(report["findings"]) if "@type" in f["path"]] == []
    record = report["record"]
    assert record["schema:variableMeasured"][0]["@type"] == ["schema:PropertyValue"]
    assert record["prov:wasGeneratedBy"][0]["@type"] == ["prov:Activity"]
    assert record["schema:funding"][0]["schema:identifier"]["@type"] == ["schema:PropertyValue"]


def test_a_contributor_with_a_role_is_stored_as_the_role_with_the_person_inside():
    doc = filled()
    doc["schema:contributor"] = [
        {"@type": "schema:Person", "schema:name": "Joe Test", "schema:roleName": "editor"},
        {"@type": "schema:Organization", "schema:name": "A lab with no role given"},
    ]
    report = validate.check("CoreDiscovery", doc)
    assert violations(report["findings"]) == []
    with_role, without = report["record"]["schema:contributor"]
    assert with_role == {
        "@type": ["schema:Role"],
        "schema:roleName": "editor",
        "schema:contributor": {"@type": ["schema:Person"], "schema:name": "Joe Test"},
    }
    assert without == {"@type": ["schema:Organization"], "schema:name": "A lab with no role given"}


def test_either_a_landing_page_or_a_distribution_is_reported_once():
    doc = filled()
    del doc["schema:url"]
    found = violations(validate.check("CoreDiscovery", doc)["findings"])
    assert len(found) == 1 and "download or access the data" in found[0]["message"] and found[0]["property"] == "schema:url"


def test_a_nested_problem_says_where():
    doc = filled()
    doc["schema:license"][0]["schema:url"] = "not an address"
    doc["schema:dateModified"] = "last spring"
    found = violations(validate.check("CoreDiscovery", doc)["findings"])
    # the bad date is flagged against its own field (the format check is now the schema's pattern)
    assert any(f["property"] == "schema:dateModified" for f in found)
    # the schema and the rules both object to the address; it is reported once, with its place
    assert [f["where"] for f in found if f["path"][-1] == "schema:url"] == ["entry 1, url"]


def test_the_server_writes_the_catalog_record_and_reads_conformance_from_the_schema():
    doc = filled()
    doc["@context"]["schema"] = "https://schema.org/"  # the wrong form; it makes a record read as empty
    doc["schema:subjectOf"] = {"dcterms:conformsTo": [{"@id": "https://example.org/made-up"}],
                               "schema:maintainer": {"@type": "schema:Person", "schema:name": "A Curator"}}
    report = validate.check("CoreDiscovery", doc, "11111111-1111-1111-1111-111111111111")
    record = report["record"]
    assert report["valid"] is True
    assert record["@context"]["schema"] == "http://schema.org/"
    assert record["@id"] == "urn:uuid:11111111-1111-1111-1111-111111111111"
    about = record["schema:subjectOf"]
    assert about["schema:about"] == {"@id": record["@id"]}
    assert about["schema:maintainer"]["schema:name"] == "A Curator"  # the author's entry survives
    declared = [c["@id"] for c in about["dcterms:conformsTo"]]
    assert declared == CORE["conformance"] and len(declared) == 1  # the author's made-up claim is gone
    # no version number is written in the code: it comes from the pinned schema
    assert "/2.0" not in Path(validate.__file__).read_text(encoding="utf-8")


DISCOVERY_FIELDS = ["schema:variableMeasured", "schema:measurementTechnique", "schema:spatialCoverage",
                    "schema:temporalCoverage", "dqv:hasQualityMeasurement"]


def claims(report):
    return [c["@id"] for c in report["record"]["schema:subjectOf"]["dcterms:conformsTo"]]


def test_the_fields_that_raise_the_level_are_read_from_the_pinned_schemas():
    assert sorted(set(SPEC["fields"]) - set(CORE["fields"])) == sorted(DISCOVERY_FIELDS)
    assert set(CORE["conformance"]) < set(SPEC["conformance"])


def test_a_record_with_core_content_claims_core_only():
    doc = filled()
    doc["schema:variableMeasured"] = []  # untouched fields the form leaves behind do not count
    doc["schema:spatialCoverage"] = [{"@type": "schema:Place"}]
    report = validate.check("CoreDiscovery", doc)
    assert report["valid"] is True and claims(report) == CORE["conformance"]


@pytest.mark.parametrize("field", DISCOVERY_FIELDS)
def test_filling_a_discovery_field_adds_the_discovery_claim_and_its_checks(field):
    doc = filled()
    doc[field] = fixture("exampleCDIFDiscoveryComplete.json")[field]
    report = validate.check("CoreDiscovery", doc)
    assert violations(report["findings"]) == []
    assert claims(report) == SPEC["conformance"] and len(claims(report)) == 2


def test_a_discovery_field_filled_in_wrongly_is_still_reported():
    doc = filled()
    doc["schema:temporalCoverage"] = [17]
    found = violations(validate.check("CoreDiscovery", doc)["findings"])
    assert [f["property"] for f in found] == ["schema:temporalCoverage"]


def test_strip_empty():
    assert validate.strip_empty({"a": "", "b": [], "c": {"@type": "x"}, "d": {"@list": []}}) is None
    assert validate.strip_empty({"a": " x ", "b": [{"@type": "T", "n": 0}]}) == {"a": "x", "b": [{"@type": ["T"], "n": 0}]}


def test_endpoint():
    client = TestClient(app)
    ok = client.post("/api/validate", json={"profile": "CoreDiscovery", "document": filled()})
    assert ok.status_code == 200 and ok.json()["valid"] is True
    assert client.post("/api/validate", json={"profile": "../etc", "document": {}}).status_code == 422
    assert client.post("/api/validate", json={"profile": "Nope", "document": {}}).status_code == 422


def test_the_profile_to_check_against_follows_what_the_record_declares():
    core, discovery = "https://w3id.org/cdif/core/2.0", "https://w3id.org/cdif/discovery/2.0"
    assert set(validate.load("CoreDiscovery")["conformance"]) == {core, discovery}
    assert validate.profile_for([core, discovery, "https://w3id.org/cdif/data_description/2.0"], "Fallback") == "CoreDiscovery"
    assert validate.profile_for([core], "Fallback") == "cdifCore"
    assert validate.profile_for([discovery], "Fallback") == "cdifDiscovery"  # the discovery level is pinned too now
    assert validate.profile_for(["https://w3id.org/cdif/made-up/9.9"], "Fallback") == "Fallback"  # no profile asks for it
    assert validate.profile_for([], "Fallback") == "Fallback"


def rule_messages(profile):
    sh = validate.SH
    return {" ".join(str(o).split()) for o in validate.load(profile)["shapes"].objects(None, sh.message)}


PROFILES = [
    "CoreDiscovery", "cdifCore",
    # The rest of the CDIF 2.0 profiles, pinned from the same snapshot-2026-12-08 tag.
    "cdifAccess", "cdifCodelist", "cdifConceptScheme", "cdifDataDescription", "cdifDataStructure",
    "cdifDiscovery", "cdifManifest", "cdifProvenance", "cdifComplete", "cdifNIAID", "xasDocument",
    # CDIF 1.1 profiles, pinned from the metadataBuildingBlocks profiles-v1.1 tag.
    "CoreDiscovery-1.1", "cdifCore-1.1", "cdifDiscovery-1.1", "cdifDataDescription-1.1",
    "cdifDataStructure-1.1", "cdifManifest-1.1", "cdifProvenance-1.1", "cdifCodelist-1.1",
    "cdifConceptScheme-1.1", "cdifComplete-1.1", "xasDocument-1.1",
]


@pytest.mark.parametrize("profile", PROFILES)
def test_every_rule_message_has_a_plain_language_version(profile):
    # After the pinned rules are refreshed, a new or reworded message fails here until it is rewritten.
    plain = validate.plain_messages(profile)
    assert sorted(rule_messages(profile) - set(plain)) == []
    assert sorted(set(plain) - rule_messages(profile)) == []  # no entries for rules that are gone


@pytest.mark.parametrize("profile", PROFILES)
def test_plain_messages_use_no_schema_terms(profile):
    jargon = ("schema:", "dcterms:", "skos:", "prov:", "dcat:", "spdx:", "@id", "IRI", "PropertyValue", "DefinedTerm", "node")
    for message in validate.plain_messages(profile).values():
        assert not [word for word in jargon if word in message], message
        assert message[0].isupper() and message.endswith("."), message


def test_the_report_shows_the_plain_version_and_still_finds_the_field():
    report = validate.check("CoreDiscovery", {"@type": "schema:Dataset", "schema:name": "Only a name"})
    by_property = {f["property"]: f["message"] for f in report["findings"] if f["source"] == "rules"}
    assert by_property["schema:license"] == "Say how the data may be used: add a licence or the conditions of access."
    assert not [m for m in by_property.values() if "schema:" in m]
