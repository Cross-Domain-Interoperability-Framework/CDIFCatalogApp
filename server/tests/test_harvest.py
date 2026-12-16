"""Harvest runs against a pretend web folder. These need a real PostgreSQL (DATABASE_URL) and
fail, not skip, without one. No network: the folder is served by an httpx mock transport."""
import datetime
import json
import os
from email.utils import format_datetime
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app import access, auth
from app.harvest import run
from app.main import app

FIXTURES = Path(__file__).parent / "fixtures" / "CoreDiscovery"
BASE = "https://repo.example/records/"
MINIMAL = (FIXTURES / "exampleCDIFDiscoveryMinimal.json").read_text(encoding="utf-8")
COMPLETE = (FIXTURES / "exampleCDIFDiscoveryComplete.json").read_text(encoding="utf-8")
INVALID = (FIXTURES / "name-fail.json").read_text(encoding="utf-8")


class Folder:
    """A web folder whose files and dates a test can change between runs."""

    def __init__(self, files):
        self.files = dict(files)  # name -> (modified date as "30-Mar-2024 12:01" or None, text)
        self.fetched = []  # files whose content was downloaded
        self.down = False
        self.broken = set()  # files that are listed but answer with an error
        self.robots = None  # the text of /robots.txt, or None for there being none

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            return httpx.Response(503)
        url = str(request.url)
        if request.url.path == "/robots.txt" and self.robots is not None:
            return httpx.Response(200, text=self.robots)
        if url == BASE:
            rows = "".join(f'<a href="{n}">{n}</a>\n' for n in self.files)
            return httpx.Response(200, text=f'<pre><a href="../">../</a>\n{rows}</pre>')
        name = url[len(BASE):]
        if name not in self.files:
            return httpx.Response(404)
        if name in self.broken:
            return httpx.Response(500)
        date, text = self.files[name]
        headers = {}
        if date:
            when = datetime.datetime.strptime(date, "%d-%b-%Y %H:%M").replace(tzinfo=datetime.timezone.utc)
            headers["last-modified"] = format_datetime(when, usegmt=True)
        if request.method == "HEAD":
            return httpx.Response(200, headers=headers)
        self.fetched.append(name)
        return httpx.Response(200, text=text, headers=headers)


@pytest.fixture
def db():
    assert os.environ.get("DATABASE_URL"), "DATABASE_URL must be set to run the harvest tests"
    with TestClient(app):  # startup creates the tables
        pass
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        conn.sources = []
        yield conn
        conn.rollback()
        conn.execute("DELETE FROM harvest_sources WHERE id = ANY(%s::uuid[])", (conn.sources,))


def new_source(conn, **fields):
    row = {"title": "Test folder", "url": BASE, "type": "waf", "organisation": "org-a", **fields}
    source = conn.execute(
        "INSERT INTO harvest_sources (title, url, type, organisation) VALUES (%(title)s, %(url)s, %(type)s, "
        "%(organisation)s) RETURNING *",
        row,
    ).fetchone()
    conn.commit()
    conn.sources.append(str(source["id"]))
    return source


def harvest(conn, source, folder, retry_of=None):
    job = conn.execute(
        "INSERT INTO harvest_jobs (source_id, retry_of) VALUES (%s, %s) RETURNING id", (source["id"], retry_of)
    ).fetchone()
    conn.commit()
    with httpx.Client(transport=httpx.MockTransport(folder)) as http:
        run.run_job(conn, run.claim(conn, job["id"]), http)
    errors = conn.execute("SELECT stage, message FROM harvest_errors WHERE job_id = %s", (job["id"],)).fetchall()
    status = conn.execute("SELECT status FROM harvest_jobs WHERE id = %s", (job["id"],)).fetchone()["status"]
    return {"id": job["id"], "status": status, "stats": run.stats(conn, job["id"]), "errors": errors}


def records(conn, source):
    rows = conn.execute("SELECT * FROM records WHERE source_id = %s", (source["id"],)).fetchall()
    return {r["source_identifier"][len(BASE):]: r for r in rows}


def test_a_first_run_adds_and_publishes_valid_records(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL), "b.json": ("30-Mar-2024 12:01", COMPLETE)})
    job = harvest(db, source, folder)
    assert job["status"] == "finished" and job["errors"] == []
    assert job["stats"]["added"] == 2
    a = records(db, source)["a.json"]
    assert a["status"] == "published" and a["labels"] == ["public", "member-org-a"]
    assert a["received"] == MINIMAL and a["received_format"] == "cdif-jsonld"
    assert a["profile"] == "CoreDiscovery" and "https://w3id.org/cdif/discovery/2.0" in a["validation"]["declared"]
    assert a["published"] == json.loads(MINIMAL) and a["validation"]["valid"] is True


def test_an_unchanged_modified_date_means_the_file_is_not_fetched_again(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)})
    harvest(db, source, folder)
    folder.fetched.clear()
    job = harvest(db, source, folder)
    assert job["stats"]["not modified"] == 1 and job["stats"]["added"] == 0
    assert folder.fetched == []


def test_a_newer_date_with_the_same_content_is_fetched_but_not_modified(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)})
    harvest(db, source, folder)
    folder.files["a.json"] = ("31-Mar-2024 08:00", MINIMAL)
    job = harvest(db, source, folder)
    assert job["stats"]["not modified"] == 1 and job["stats"]["updated"] == 0


def test_a_file_with_no_modified_date_is_fetched_each_run_and_recognised_by_its_content(db):
    source = new_source(db)
    folder = Folder({"a.json": (None, MINIMAL)})
    assert harvest(db, source, folder)["stats"]["added"] == 1
    folder.fetched.clear()
    job = harvest(db, source, folder)
    assert job["stats"]["not modified"] == 1 and folder.fetched == ["a.json"]


def test_changed_content_updates_the_record(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)})
    harvest(db, source, folder)
    changed = MINIMAL.replace("Sea water chemistry", "Sea water chemistry, second edition")
    folder.files["a.json"] = ("31-Mar-2024 08:00", changed)
    job = harvest(db, source, folder)
    assert job["stats"]["updated"] == 1
    assert records(db, source)["a.json"]["published"]["schema:name"] == "Sea water chemistry, second edition"


def test_a_file_gone_from_the_folder_withdraws_its_record(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL), "b.json": ("30-Mar-2024 12:01", COMPLETE)})
    harvest(db, source, folder)
    del folder.files["b.json"]
    job = harvest(db, source, folder)
    assert job["stats"]["deleted"] == 1
    b = records(db, source)["b.json"]
    assert b["status"] == "withdrawn" and "public" not in b["labels"]


def test_an_invalid_record_is_stored_reported_and_not_published(db):
    source = new_source(db)
    job = harvest(db, source, Folder({"bad.json": ("30-Mar-2024 12:01", INVALID)}))
    assert job["stats"]["errored"] == 1
    assert job["errors"][0]["stage"] == "import" and "must be fixed" in job["errors"][0]["message"]
    bad = records(db, source)["bad.json"]
    assert bad["status"] == "invalid" and "public" not in bad["labels"]
    assert bad["received"] == INVALID and bad["validation"]["counts"]["violation"] > 0


def test_a_record_that_did_not_publish_can_be_read_through_the_harvest_api(db, as_admin):
    source = new_source(db)
    job = harvest(db, source, Folder({"bad.json": ("30-Mar-2024 12:01", INVALID)}))
    bad = records(db, source)["bad.json"]
    db.commit()  # release the read lock, or the client's schema startup waits on it
    with TestClient(app) as client:
        # each problem in the run now names the record it is about
        errors = client.get(f"/api/harvest/jobs/{job['id']}").json()["errors"]
        assert any(e.get("record_id") == str(bad["id"]) for e in errors)
        # and the record can be read: its findings, its text as received, and the CDIF it became
        got = client.get(f"/api/harvest/records/{bad['id']}")
        assert got.status_code == 200
        held = got.json()
        assert held["status"] == "invalid"
        assert held["received"] == INVALID
        assert held["validation"]["counts"]["violation"] > 0
        assert held["cdif"] is not None  # it mapped, so it can be opened in the form
        # an unknown id is a 404
        assert client.get(f"/api/harvest/records/{uuid4()}").status_code == 404


def test_reading_a_harvested_record_needs_the_harvest_permission(db):
    # no as_admin: an anonymous caller is refused, as every harvest route is
    with TestClient(app) as client:
        assert client.get(f"/api/harvest/records/{uuid4()}").status_code in (401, 403)


def test_a_file_that_is_not_json_is_kept_as_received_and_reported(db):
    source = new_source(db)
    job = harvest(db, source, Folder({"broken.json": ("30-Mar-2024 12:01", "{not json")}))
    assert job["stats"]["errored"] == 1 and "not valid JSON" in job["errors"][0]["message"]
    assert records(db, source)["broken.json"]["received"] == "{not json"


CONVERTERS = Path(__file__).parents[1] / "converters"
CKAN = json.dumps({"name": "x", "resources": [], "owner_org": "y"})  # a CKAN package: a converter exists, not connected


def test_a_format_whose_converter_is_not_connected_is_recognised_kept_and_reported(db):
    source = new_source(db)
    job = harvest(db, source, Folder({"p.json": ("30-Mar-2024 12:01", CKAN), "a.json": ("30-Mar-2024 12:01", MINIMAL)}))
    assert job["stats"]["added"] == 1 and job["stats"]["errored"] == 1
    message = job["errors"][0]["message"]
    assert "CKAN package JSON" in message and "CKAN/ckan_to_cdif.py" in message
    kept = records(db, source)["p.json"]
    assert kept["received"] == CKAN and kept["received_format"] == "ckan-json" and kept["status"] == "invalid"


def test_a_record_that_cannot_be_stored_is_kept_as_invalid_and_does_not_crash_the_run(db, monkeypatch):
    from app.harvest import convert

    real = convert.to_cdif

    def maybe_nan(detected, content, url=None):
        record = real(detected, content, url)
        if "BADREC" in content:  # a converter can produce a NaN for a missing numeric bound
            return {**record, "schema:variableMeasured": [{"schema:name": "v", "schema:minValue": float("nan")}]}
        return record

    monkeypatch.setattr(convert, "to_cdif", maybe_nan)
    good = json.dumps({**json.loads(MINIMAL), "schema:name": "A good record"})
    bad = json.dumps({**json.loads(MINIMAL), "schema:name": "BADREC and its NaN"})

    source = new_source(db)
    job = harvest(db, source, Folder({"good.json": ("30-Mar-2024 12:01", good), "bad.json": ("30-Mar-2024 12:01", bad)}))

    assert job["status"] == "finished"  # the bad record did not take the run (or the worker) down
    assert job["stats"]["added"] == 1 and job["stats"]["errored"] == 1
    kept = records(db, source)
    assert kept["good.json"]["status"] == "published"
    assert kept["bad.json"]["status"] == "invalid" and kept["bad.json"]["received"] == bad
    assert kept["bad.json"]["source_cdif"] is None and kept["bad.json"]["published"] is None
    assert "not a finite number" in next(e["message"] for e in job["errors"])


def test_an_iso_record_is_converted_checked_and_published_with_the_catalogs_own_claim(db):
    examples = sorted((CONVERTERS / "ISO19115" / "examples").rglob("*.xml"))
    assert examples, "server/converters is empty: run `git submodule update --init`"
    iso = examples[0].read_text(encoding="utf-8")
    source = new_source(db)
    job = harvest(db, source, Folder({"record.xml": ("30-Mar-2024 12:01", iso)}))
    assert job["errors"] == [] and job["stats"]["added"] == 1
    record = records(db, source)["record.xml"]
    assert record["received"] == iso and record["received_format"].startswith("iso191")
    assert record["status"] == "published" and record["validation"]["valid"] is True
    declared = {c["@id"] for c in record["published"]["schema:subjectOf"]["dcterms:conformsTo"]}
    assert {"https://w3id.org/cdif/core/2.0", "https://w3id.org/cdif/discovery/2.0"} <= declared


def test_what_a_file_is_comes_from_its_content_not_its_name(db):
    source = new_source(db)
    harvest(db, source, Folder({"cdif-named-as.xml": ("30-Mar-2024 12:01", MINIMAL)}))
    record = records(db, source)["cdif-named-as.xml"]
    assert record["received_format"] == "cdif-jsonld" and record["status"] == "published"


CORE_11 = "https://w3id.org/cdif/core/1.1"
DISCOVERY_11 = "https://w3id.org/cdif/discovery/1.1"


def _scalar_types(value):
    """The inverse of validate.listify_types: collapse every one-item @type list to a bare string,
    the shape a converter or a JSON-LD compaction can leave behind."""
    if isinstance(value, dict):
        return {
            k: (value[k][0] if k == "@type" and isinstance(value[k], list) and len(value[k]) == 1 else _scalar_types(value[k]))
            for k in value
        }
    if isinstance(value, list):
        return [_scalar_types(v) for v in value]
    return value


def test_a_scalar_type_is_coerced_to_a_list_so_the_record_still_publishes(db):
    # A record whose @type is a bare string (not a one-item list) is the same JSON-LD, but the
    # profile schema requires a list; the catalog coerces it rather than reporting "should be a list".
    scalar = json.dumps(_scalar_types(json.loads(COMPLETE)))
    assert '"@type": "schema:Dataset"' in scalar  # the top-level @type really is a bare string now
    source = new_source(db)
    harvest(db, source, Folder({"a.json": ("30-Mar-2024 12:01", scalar)}))
    record = records(db, source)["a.json"]
    assert record["status"] == "published" and record["validation"]["valid"] is True
    assert record["published"]["@type"] == ["schema:Dataset"]  # stored as a list


def test_a_record_is_checked_against_the_cdif_version_it_declares(db):
    # A record declaring CDIF 1.1 is checked against the 1.1 profile, not the catalog's 2.0 default.
    rec = json.loads(MINIMAL)
    rec["schema:subjectOf"]["dcterms:conformsTo"] = [{"@id": CORE_11}, {"@id": DISCOVERY_11}]
    source = new_source(db)
    harvest(db, source, Folder({"a.json": ("30-Mar-2024 12:01", json.dumps(rec))}))
    record = records(db, source)["a.json"]
    assert record["profile"] == "CoreDiscovery-1.1"
    assert {CORE_11, DISCOVERY_11} == set(record["validation"]["declared"])


def test_a_cdif_record_whose_declared_conformance_is_unknown_is_claimed(db):
    # The record declares a conformance the catalog holds no profile for, so the catalog works out
    # which CDIF profiles the content actually reaches and checks (and claims) against those.
    rec = json.loads(COMPLETE)
    rec["schema:subjectOf"]["dcterms:conformsTo"] = [{"@id": "https://w3id.org/cdif/complexCitation/0.1"}]
    source = new_source(db)
    harvest(db, source, Folder({"a.json": ("30-Mar-2024 12:01", json.dumps(rec))}))
    record = records(db, source)["a.json"]
    assert record["profile"] == "CoreDiscovery" and record["status"] == "published"
    claimed = {c["@id"] for c in record["published"]["schema:subjectOf"]["dcterms:conformsTo"]}
    assert "https://w3id.org/cdif/core/2.0" in claimed


def test_content_in_no_schema_we_know_is_rejected(db):
    # Parseable JSON, but not metadata in any schema the catalog recognises.
    source = new_source(db)
    job = harvest(db, source, Folder({"x.json": ("30-Mar-2024 12:01", '{"foo": "bar"}')}))
    assert job["stats"]["errored"] == 1
    assert "unrecognized metadata content" in job["errors"][0]["message"]
    rec = records(db, source)["x.json"]
    assert rec["status"] == "rejected" and "public" not in rec["labels"]
    assert rec["received"] == '{"foo": "bar"}' and rec["published"] is None and rec["source_cdif"] is None


def test_jsonld_that_reaches_no_cdif_profile_is_rejected(db):
    # Recognised as CDIF JSON-LD (it names a CDIF URI) and it converts, but it declares a profile
    # the catalog does not hold and its content reaches no CDIF profile we hold, so the catalog
    # cannot identify it as CDIF: it is rejected, not kept as an invalid CDIF record.
    doc = {
        "@context": {"schema": "http://schema.org/", "dcterms": "http://purl.org/dc/terms/"},
        "@type": "schema:Dataset",
        "schema:subjectOf": {
            "@type": "schema:Dataset",
            "dcterms:conformsTo": [{"@id": "https://w3id.org/cdif/complexCitation/0.1"}],
        },
    }
    source = new_source(db)
    job = harvest(db, source, Folder({"empty.json": ("30-Mar-2024 12:01", json.dumps(doc))}))
    assert job["stats"]["errored"] == 1 and "unrecognized metadata content" in job["errors"][0]["message"]
    rec = records(db, source)["empty.json"]
    assert rec["status"] == "rejected" and rec["published"] is None


def test_robots_txt_is_obeyed_unless_the_source_says_to_ignore_it(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)})
    folder.robots = "User-agent: *\nDisallow: /records/\n"  # the source's own starting point
    job = harvest(db, source, folder)
    assert [e["stage"] for e in job["errors"]] == ["gather"] and "robots.txt" in job["errors"][0]["message"]
    assert records(db, source) == {} and folder.fetched == []
    db.execute("UPDATE harvest_sources SET config = %s WHERE id = %s", (psycopg.types.json.Jsonb({"ignore_robots": True}), source["id"]))
    db.commit()
    assert harvest(db, source, folder)["stats"]["added"] == 1


def test_files_closed_by_robots_txt_are_left_out_and_the_rest_is_harvested(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL), "secret.json": ("30-Mar-2024 12:01", COMPLETE)})
    folder.robots = "User-agent: *\nDisallow: /records/secret.json\n"
    job = harvest(db, source, folder)
    assert job["errors"] == [] and job["stats"]["added"] == 1
    assert list(records(db, source)) == ["a.json"] and folder.fetched == ["a.json"]


def test_nothing_is_withdrawn_in_a_run_where_a_file_could_not_be_fetched(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL), "b.json": ("30-Mar-2024 12:01", COMPLETE), "c.json": ("30-Mar-2024 12:01", MINIMAL)})
    harvest(db, source, folder)
    del folder.files["b.json"]  # gone from the listing
    folder.files["c.json"] = ("31-Mar-2024 08:00", MINIMAL)
    folder.broken.add("c.json")  # and another file now fails: the source is misbehaving
    job = harvest(db, source, folder)
    assert job["stats"]["errored"] == 1 and job["stats"]["deleted"] == 0
    assert records(db, source)["b.json"]["status"] == "published"
    folder.broken.clear()  # once the source is well again, the missing record is withdrawn
    assert harvest(db, source, folder)["stats"]["deleted"] == 1
    assert records(db, source)["b.json"]["status"] == "withdrawn"


def test_a_retry_looks_again_at_only_the_records_that_failed(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL), "bad.json": ("30-Mar-2024 12:01", INVALID), "c.json": ("30-Mar-2024 12:01", COMPLETE)})
    folder.broken.add("c.json")
    first = harvest(db, source, folder)
    assert first["stats"]["added"] == 1 and first["stats"]["errored"] == 2
    folder.broken.clear()
    folder.fetched.clear()
    retry = harvest(db, source, folder, retry_of=first["id"])
    assert sorted(folder.fetched) == ["bad.json", "c.json"]  # a.json is left alone
    assert retry["stats"]["added"] == 1 and retry["stats"]["errored"] == 1  # c.json now in; bad.json still invalid
    assert retry["stats"]["deleted"] == 0 and records(db, source)["a.json"]["status"] == "published"


def test_a_retry_does_not_count_as_a_clean_full_run(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)})
    folder.broken.add("a.json")
    first = harvest(db, source, folder)
    folder.broken.clear()
    retry = harvest(db, source, folder, retry_of=first["id"])
    assert retry["errors"] == []
    later = db.execute("INSERT INTO harvest_jobs (source_id) VALUES (%s) RETURNING id", (source["id"],)).fetchone()
    assert run.last_error_free_start(db, source["id"], later["id"]) is None


def test_a_source_that_cannot_be_listed_is_a_gather_error_and_withdraws_nothing(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)})
    harvest(db, source, folder)
    folder.down = True
    job = harvest(db, source, folder)
    assert job["status"] == "finished"
    assert [e["stage"] for e in job["errors"]] == ["gather"]
    assert records(db, source)["a.json"]["status"] == "published"


def test_only_a_run_without_errors_counts_as_the_last_clean_one(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)})
    clean = harvest(db, source, folder)
    folder.down = True
    failed = harvest(db, source, folder)
    third = db.execute("INSERT INTO harvest_jobs (source_id) VALUES (%s) RETURNING id", (source["id"],)).fetchone()
    since = run.last_error_free_start(db, source["id"], third["id"])
    started = db.execute("SELECT gather_started FROM harvest_jobs WHERE id = %s", (clean["id"],)).fetchone()
    assert failed["errors"] and since == started["gather_started"]


def test_an_overlay_survives_a_change_elsewhere_and_conflicts_on_the_same_property(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)})
    harvest(db, source, folder)
    db.execute(
        "UPDATE records SET overlay = %s WHERE source_id = %s",
        (psycopg.types.json.Jsonb({"schema:name": "A better title"}), source["id"]),
    )
    db.commit()
    # the source changes a property that is not overridden: the edit is reapplied
    folder.files["a.json"] = ("31-Mar-2024 08:00", MINIMAL.replace("2025-06-15", "2025-07-01"))
    assert harvest(db, source, folder)["stats"]["updated"] == 1
    a = records(db, source)["a.json"]
    assert a["published"]["schema:name"] == "A better title" and a["published"]["schema:dateModified"] == "2025-07-01"
    # the source now changes the overridden property: a conflict, and the published record stays
    folder.files["a.json"] = ("01-Apr-2024 08:00", MINIMAL.replace("Sea water chemistry", "Renamed upstream"))
    job = harvest(db, source, folder)
    assert job["stats"]["errored"] == 1 and "schema:name" in job["errors"][0]["message"]
    a = records(db, source)["a.json"]
    assert a["status"] == "conflict" and a["published"]["schema:name"] == "A better title"


def test_scheduled_sources_get_a_job_when_due_and_manual_ones_never(db):
    daily = new_source(db, title="Daily")
    manual = new_source(db, title="Manual")
    db.execute("UPDATE harvest_sources SET frequency = 'DAILY' WHERE id = %s", (daily["id"],))
    db.commit()
    run.schedule_due(db)
    run.schedule_due(db)  # a second pass must not queue a second job
    jobs = lambda s: db.execute("SELECT count(*) AS n FROM harvest_jobs WHERE source_id = %s", (s["id"],)).fetchone()["n"]
    assert jobs(daily) == 1 and jobs(manual) == 0
    next_run = db.execute("SELECT next_run > now() AS later FROM harvest_sources WHERE id = %s", (daily["id"],)).fetchone()
    assert next_run["later"] is True


def test_a_job_with_no_progress_past_the_timeout_is_aborted(db):
    source = new_source(db)
    job = db.execute(
        "INSERT INTO harvest_jobs (source_id, status, gather_started) VALUES (%s, 'running', now() - interval '3 hours') "
        "RETURNING id",
        (source["id"],),
    ).fetchone()
    db.commit()
    assert run.abort_stale(db, timeout_minutes=240) == 0
    assert run.abort_stale(db, timeout_minutes=60) == 1
    row = db.execute("SELECT status FROM harvest_jobs WHERE id = %s", (job["id"],)).fetchone()
    assert row["status"] == "aborted"


def test_reprocess_rederives_a_record_whose_routing_went_stale(db):
    # A record harvested before a profile existed keeps the routing it was given then. Simulate
    # that by moving a published record to a stale profile and status by hand, then reprocess:
    # it is re-derived from the text already stored and put right, with no second fetch.
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)})
    harvest(db, source, folder)
    folder.fetched.clear()
    old = datetime.datetime(2020, 1, 1, tzinfo=datetime.timezone.utc)
    db.execute(
        "UPDATE records SET status = 'invalid', profile = 'cdifCore', published = NULL, "
        "labels = '{}', changed_at = %s WHERE source_id = %s",
        (old, source["id"]),
    )
    db.commit()
    summary = run.reprocess_source(db, source)
    assert summary == {"reprocessed": 1, "changed": 1, "by_status": {"published": 1}}
    a = records(db, source)["a.json"]
    assert a["status"] == "published" and a["profile"] == "CoreDiscovery"
    assert a["published"] == json.loads(MINIMAL) and a["labels"] == ["public", "member-org-a"]
    assert a["changed_at"] > old  # the published view changed, so its timestamp moved
    assert folder.fetched == []  # nothing was fetched


def test_reprocess_leaves_an_up_to_date_record_untouched(db):
    source = new_source(db)
    harvest(db, source, Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)}))
    before = records(db, source)["a.json"]["changed_at"]
    summary = run.reprocess_source(db, source)
    assert summary == {"reprocessed": 1, "changed": 0, "by_status": {"published": 1}}
    assert records(db, source)["a.json"]["changed_at"] == before  # unchanged, so not bumped


def test_reprocess_leaves_withdrawn_records_alone(db):
    source = new_source(db)
    folder = Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL), "b.json": ("30-Mar-2024 12:01", COMPLETE)})
    harvest(db, source, folder)
    del folder.files["b.json"]
    harvest(db, source, folder)  # b.json is now withdrawn
    assert records(db, source)["b.json"]["status"] == "withdrawn"
    summary = run.reprocess_source(db, source)
    assert summary["reprocessed"] == 1  # only a.json; the withdrawn record is skipped
    assert records(db, source)["b.json"]["status"] == "withdrawn"  # not resurrected


def test_the_api_reprocesses_a_source(db, as_admin):
    source = new_source(db)
    harvest(db, source, Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)}))
    db.execute(
        "UPDATE records SET status = 'invalid', profile = 'cdifCore', published = NULL WHERE source_id = %s",
        (source["id"],),
    )
    db.commit()
    with TestClient(app) as client:
        sid = str(source["id"])
        res = client.post(f"/api/harvest/sources/{sid}/reprocess")
        assert res.status_code == 200
        assert res.json() == {"reprocessed": 1, "changed": 1, "by_status": {"published": 1}}
        assert client.post(f"/api/harvest/sources/{uuid4()}/reprocess").status_code == 404
        # not while a run is in progress for the source
        db.execute("INSERT INTO harvest_jobs (source_id, status) VALUES (%s, 'new')", (source["id"],))
        db.commit()
        assert client.post(f"/api/harvest/sources/{sid}/reprocess").status_code == 409


SOCRATA = "https://data.test"


def socrata_view(vid, name="Example dataset"):
    return {
        "id": vid, "viewType": "tabular", "name": name, "description": "A test dataset.",
        "createdAt": 1555435581, "rowsUpdatedAt": 1700000000,
        "columns": [{"fieldName": "x", "name": "X", "dataTypeName": "number"}], "metadata": {},
    }


class Portal:
    """A pretend Socrata portal: its Discovery API listing and its views."""

    def __init__(self, views, stories=0):
        self.views = dict(views)  # id -> view dict
        self.stories = stories  # how many non-dataset entries the catalog also lists
        self.fetched = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404)
        if path == "/api/catalog/v1":
            results = [
                {"resource": {"id": vid, "type": "dataset", "updatedAt": "2026-01-01T00:00:00.000Z"}}
                for vid in self.views
            ]
            results += [{"resource": {"id": f"story-{i}", "type": "story"}} for i in range(self.stories)]
            return httpx.Response(200, json={"results": results, "resultSetSize": len(results)})
        if path.startswith("/api/views/") and path.endswith(".json"):
            vid = path[len("/api/views/"):-len(".json")]
            if vid not in self.views:
                return httpx.Response(404)
            self.fetched.append(vid)
            return httpx.Response(200, json=self.views[vid])
        return httpx.Response(404)


def test_socrata_harvests_datasets_skips_stories_and_supplies_the_host(db):
    source = new_source(db, url=SOCRATA, type="socrata")
    portal = Portal({"aaaa-0001": socrata_view("aaaa-0001")}, stories=2)
    job = harvest(db, source, portal)
    assert job["status"] == "finished"
    assert portal.fetched == ["aaaa-0001"]  # only the dataset's view was fetched, not the stories
    rows = db.execute("SELECT * FROM records WHERE source_id = %s", (source["id"],)).fetchall()
    assert len(rows) == 1  # one dataset became one record; the two stories were left out
    r = rows[0]
    assert r["source_identifier"] == f"{SOCRATA}/api/views/aaaa-0001.json"
    assert r["received_format"] == "socrata" and r["source_cdif"] is not None
    # the portal host, which the view does not carry, reached the converter via the record's URL
    assert r["source_cdif"]["@id"] == f"{SOCRATA}/d/aaaa-0001"


def test_socrata_takes_at_most_the_configured_limit(db):
    source = new_source(db, url=SOCRATA, type="socrata")
    db.execute("UPDATE harvest_sources SET config = %s::jsonb WHERE id = %s", (json.dumps({"limit": 1}), source["id"]))
    db.commit()
    portal = Portal({"aaaa-0001": socrata_view("aaaa-0001"), "bbbb-0002": socrata_view("bbbb-0002")})
    harvest(db, source, portal)
    n = db.execute("SELECT count(*) AS n FROM records WHERE source_id = %s", (source["id"],)).fetchone()["n"]
    assert n == 1  # capped at the limit; only one of the two datasets was taken


NIAID = "https://api.niaid.test/v1"


def niaid_hit(rid):
    """A real portal record from the converters' examples, given the live API's schema.org
    @context and the test's _id, so it detects and converts as a live API record would."""
    for f in sorted((CONVERTERS / "NIAID" / "niaidExamples").glob("*.json")):
        record = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(record, dict) and record.get("@type") == "Dataset":
            return {"@context": "http://schema.org/", **record, "_id": rid, "date": "2024-01-01"}
    raise AssertionError("server/converters NIAID examples are missing; run `git submodule update --init`")


class Niaid:
    """A pretend NIAID Data Discovery Portal API: a scrolled listing and fetch-by-_id."""

    def __init__(self, hits):
        self.hits = {h["_id"]: h for h in hits}
        self.fetched = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path != "/v1/query":
            return httpx.Response(404)
        params = request.url.params
        if "scroll_id" in params:
            return httpx.Response(200, json={"hits": []})  # end of the scroll
        q = params.get("q", "")
        if q.startswith('_id:'):
            rid = q[len('_id:'):].strip('"')
            self.fetched.append(rid)
            hit = self.hits.get(rid)
            return httpx.Response(200, json={"hits": [hit] if hit else [], "total": 1 if hit else 0})
        lite = [{"_id": r, "date": "2024-01-01"} for r in self.hits]  # the light listing
        return httpx.Response(200, json={"hits": lite, "_scroll_id": "s1", "total": len(lite)})


def test_niaid_lists_by_scroll_and_fetches_each_record_by_id(db):
    source = new_source(db, url=NIAID, type="niaid")
    portal = Niaid([niaid_hit("abc1"), niaid_hit("def2")])
    job = harvest(db, source, portal)
    assert job["status"] == "finished"
    assert sorted(portal.fetched) == ["abc1", "def2"]  # each record fetched by its _id
    rows = {r["source_identifier"]: r for r in
            db.execute("SELECT * FROM records WHERE source_id = %s", (source["id"],)).fetchall()}
    assert set(rows) == {"abc1", "def2"}
    r = rows["abc1"]
    assert r["received_format"] == "niaid-json" and r["source_cdif"] is not None
    assert "schema:Dataset" in r["source_cdif"]["@type"]


def test_niaid_takes_at_most_the_configured_limit(db):
    source = new_source(db, url=NIAID, type="niaid")
    db.execute("UPDATE harvest_sources SET config = %s::jsonb WHERE id = %s", (json.dumps({"limit": 1}), source["id"]))
    db.commit()
    portal = Niaid([niaid_hit("abc1"), niaid_hit("def2")])
    harvest(db, source, portal)
    n = db.execute("SELECT count(*) AS n FROM records WHERE source_id = %s", (source["id"],)).fetchone()["n"]
    assert n == 1  # capped at the limit; only one of the two records was taken


SDMX = "https://sdmx.test/api/v1/"
SDMX_MES = "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message"
SDMX_STR = "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/structure"


def sdmx_example():
    """A real single-dataflow structure message from the converters' examples. It contains one
    str:Dataflow, so it serves both as a listing (one dataflow) and as a per-dataflow fetch."""
    for f in sorted((CONVERTERS / "SDMX" / "examples").glob("*.xml")):
        return f.read_text(encoding="utf-8")
    raise AssertionError("server/converters SDMX examples are missing; run `git submodule update --init`")


def sdmx_listing(*flows):
    """A minimal structure message listing dataflow stubs (agency, id, version)."""
    items = "".join(f'<str:Dataflow agencyID="{a}" id="{i}" version="{v}"/>' for a, i, v in flows)
    return (f'<mes:Structure xmlns:mes="{SDMX_MES}" xmlns:str="{SDMX_STR}">'
            f'<mes:Structures><str:Dataflows>{items}</str:Dataflows></mes:Structures></mes:Structure>')


class Sdmx:
    """A pretend SDMX-REST structure API: a dataflow listing and per-dataflow structure messages."""

    def __init__(self, listing, flow):
        self.listing = listing  # the dataflow-list message
        self.flow = flow  # the per-dataflow structure message to return for any dataflow fetch
        self.fetched = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404)
        xml = {"content-type": "application/xml"}
        if path.endswith("/dataflow/all/all/latest"):
            return httpx.Response(200, text=self.listing, headers=xml)
        if "/dataflow/" in path:
            self.fetched.append(path)
            return httpx.Response(200, text=self.flow, headers=xml)
        return httpx.Response(404)


def test_sdmx_lists_dataflows_and_fetches_each_with_its_structure(db):
    source = new_source(db, url=SDMX, type="sdmx")
    example = sdmx_example()
    # the example is itself a one-dataflow message, so it serves as both the listing and the fetch
    portal = Sdmx(listing=example, flow=example)
    job = harvest(db, source, portal)
    assert job["status"] == "finished"
    assert len(portal.fetched) == 1  # the one dataflow was fetched with references
    rows = db.execute("SELECT * FROM records WHERE source_id = %s", (source["id"],)).fetchall()
    assert len(rows) == 1
    r = rows[0]
    assert r["received_format"] == "sdmx-ml" and r["source_cdif"] is not None
    assert r["source_identifier"].startswith(SDMX + "dataflow/")  # the dataflow's REST URL
    # the endpoint, which the message does not carry, reached the converter via the record's URL
    assert r["source_cdif"]["@id"].startswith(SDMX + "dataflow/")


def test_sdmx_takes_at_most_the_configured_limit(db):
    source = new_source(db, url=SDMX, type="sdmx")
    db.execute("UPDATE harvest_sources SET config = %s::jsonb WHERE id = %s", (json.dumps({"limit": 1}), source["id"]))
    db.commit()
    listing = sdmx_listing(("BE2", "DF_ONE", "1.0"), ("BE2", "DF_TWO", "1.0"))
    portal = Sdmx(listing=listing, flow=sdmx_example())
    harvest(db, source, portal)
    n = db.execute("SELECT count(*) AS n FROM records WHERE source_id = %s", (source["id"],)).fetchone()["n"]
    assert n == 1  # capped at the limit; only one of the two dataflows was taken


@pytest.fixture
def as_admin():
    # Sign-in itself is tested in test_auth.py; here an admin is simply assumed.
    admin = access.User(id="test-admin", permissions=access.GROUPS[access.ADMINS])
    app.dependency_overrides[auth.current_user] = lambda: admin
    yield
    app.dependency_overrides.pop(auth.current_user)


def test_the_api_registers_a_source_queues_one_run_at_a_time_and_clears(db, as_admin):
    with TestClient(app) as client:
        bad = client.post("/api/harvest/sources", json={"title": "x", "url": BASE, "type": "ftp"})
        assert bad.status_code == 422
        res = client.post("/api/harvest/sources", json={"title": "Folder", "url": BASE, "type": "waf"})
        assert res.status_code == 201
        source = res.json()
        db.sources.append(source["id"])
        assert source["config"] == {"extensions": [".json", ".jsonld", ".xml", ".ttl", ".rdf"], "depth": 3}
        job = client.post(f"/api/harvest/sources/{source['id']}/jobs")
        assert job.status_code == 201 and job.json()["status"] == "new"
        assert client.post(f"/api/harvest/sources/{source['id']}/jobs").status_code == 409
        assert client.post(f"/api/harvest/jobs/{job.json()['id']}/abort").json() == {"aborted": True}
        read = client.get(f"/api/harvest/jobs/{job.json()['id']}").json()
        assert read["status"] == "aborted" and read["errors"][0]["stage"] == "job"
        assert client.post(f"/api/harvest/jobs/{job.json()['id']}/retry").status_code == 422  # nothing failed in it
        assert client.post(f"/api/harvest/sources/{source['id']}/clear").json()["jobs_removed"] == 1


def test_editing_a_source_changes_its_settings(db, as_admin):
    source = new_source(db, url=BASE, type="waf")
    db.commit()  # release the read lock before the client's schema startup
    with TestClient(app) as client:
        sid = str(source["id"])
        res = client.patch(f"/api/harvest/sources/{sid}", json={
            "title": "Renamed", "url": "https://new.example/files/", "frequency": "WEEKLY",
            "config": {"depth": 1}})
        assert res.status_code == 200
        got = res.json()
        assert got["title"] == "Renamed" and got["url"] == "https://new.example/files/"
        assert got["frequency"] == "WEEKLY" and got["config"]["depth"] == 1
        # a bad address, a bad frequency and a bad config are each refused
        assert client.patch(f"/api/harvest/sources/{sid}", json={"url": "ftp://x"}).status_code == 422
        assert client.patch(f"/api/harvest/sources/{sid}", json={"frequency": "HOURLY"}).status_code == 422
        assert client.patch(f"/api/harvest/sources/{sid}", json={"config": {"depth": 99}}).status_code == 422
        # an empty change leaves it as it was, and an unknown source is a 404
        assert client.patch(f"/api/harvest/sources/{sid}", json={}).json()["title"] == "Renamed"
        assert client.patch(f"/api/harvest/sources/{uuid4()}", json={"title": "x"}).status_code == 404


def test_deleting_a_source_removes_it_and_its_records(db, as_admin):
    source = new_source(db)
    harvest(db, source, Folder({"a.json": ("30-Mar-2024 12:01", MINIMAL)}))
    assert records(db, source)  # a record is there
    db.commit()
    with TestClient(app) as client:
        sid = str(source["id"])
        res = client.delete(f"/api/harvest/sources/{sid}")
        assert res.status_code == 200 and res.json()["records_removed"] == 1
        assert client.get(f"/api/harvest/sources/{sid}").status_code == 404
        assert client.delete(f"/api/harvest/sources/{uuid4()}").status_code == 404
    assert records(db, source) == {}  # the records went with it


def test_a_sources_failed_records_can_be_listed_with_the_reason(db, as_admin):
    source = new_source(db)
    harvest(db, source, Folder({
        "good.json": ("30-Mar-2024 12:01", MINIMAL), "bad.json": ("30-Mar-2024 12:01", INVALID)}))
    db.commit()
    with TestClient(app) as client:
        sid = str(source["id"])
        assert len(client.get(f"/api/harvest/sources/{sid}/records").json()) == 2
        bad = client.get(f"/api/harvest/sources/{sid}/records", params={"status": "invalid"}).json()
        assert len(bad) == 1 and bad[0]["identifier"].endswith("bad.json")
        assert bad[0]["status"] == "invalid" and isinstance(bad[0]["reason"], str) and bad[0]["reason"]
        good = client.get(f"/api/harvest/sources/{sid}/records", params={"status": "published"}).json()
        assert len(good) == 1 and good[0]["reason"] is None
