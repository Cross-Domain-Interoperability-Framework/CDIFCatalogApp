# CDIF Catalog: a guide for new users

This guide is for someone who has not used the catalog before. It explains what the catalog is
for, the one idea you need to understand it (profiles that stack), and how to do each thing it
can do today.

The catalog is an early prototype. The last section lists what is not built yet, so you know
what not to look for.

## What the catalog is for

Research data is described in many metadata formats: ISO 19115, DataCite, schema.org, DDI,
RO-Crate and others. Each community has its own, and each catalog tends to speak one.

This catalog is an **aggregator**. It gathers metadata from many kinds of source, turns each
record into one common form, and offers all of it through a single set of addresses. The common
form is CDIF, the Cross-Domain Interoperability Framework: a way of writing metadata as JSON-LD
using schema.org and a few other shared vocabularies.

So whatever format a record arrived in, you read it from the catalog as CDIF, and you can also
ask for it as DCAT, the format other catalogs harvest.

## The one idea: profiles stack

CDIF does not ask every record to say everything. It defines **profiles**, each a set of rules
for one kind of content. A record states which profiles it meets, and it can meet several at
once. Each profile adds to the ones below it.

Everything starts from **core**. A richer record adds more profiles on top:

| Profile | What a record must hold to meet it | Its address |
|---|---|---|
| **Core** | The minimum for any resource: a name, an identifier, the date it was last changed, a licence or access conditions, somewhere to get it, and a description of the metadata record itself. | `https://w3id.org/cdif/core/2.0` |
| **Discovery** | What helps someone find it: what was measured and how, the area and the time span it covers, quality measures. | `https://w3id.org/cdif/discovery/2.0` |
| **Data description** | What is inside the files: each variable and its data type, and the character set and size of each file. | `https://w3id.org/cdif/data_description/2.0` |
| **Data structure** | How the data is organised: its dimensions, measures and attributes, described with reusable components. | `https://w3id.org/cdif/data_structure/2.0` |
| **Provenance** | How the data came to be: the activities that produced it, with their instruments, people and dates. This profile is still changing. | `https://w3id.org/cdif/provenance/1.0` |
| **Access** | The terms of access and use, written so that software can act on them. | `https://w3id.org/cdif/access/2.0` |
| **Manifest** | For a package: the parts that make up the dataset and where to fetch each. | `https://w3id.org/cdif/manifest/2.0` |

A community can then stack its own profile on top, for content only it needs. Examples:

- **XAS core** (`https://w3id.org/cdif/xasCore/1.2`) for X-ray absorption spectroscopy: the
  analysis, the x-ray source, the monochromator, the sample.
- **NIAID** (`https://w3id.org/cdif/niaid/1.0`) for records from the NIAID Data Discovery Portal.
- **DDE** profiles for geoscience resources, and **geochemistry** profiles for laboratory
  techniques. These are groups the catalog can be set to look for; see "For the person who runs
  the catalog" below.

A record's claims are a plain list. A well-described spectroscopy dataset might claim core,
discovery, data description, data structure, provenance and XAS core, all at once. A record
converted from a sparse source might claim core alone. Both are in the catalog, and the claims
tell you how much to expect from each.

The profiles are defined in the
[metadataBuildingBlocks](https://github.com/Cross-Domain-Interoperability-Framework/metadataBuildingBlocks)
repository, under `_sources/profiles`. That repository is the authority; this table is a summary.

### What the catalog does with profiles today

- For a record **converted from another format**, the catalog works out the claims itself, from
  what the record holds. It claims every profile the content fits.
- For a record **that arrived as CDIF**, the catalog keeps the claims the record made.
- The catalog then **checks** the record, and publishes it only if it passes. Today it holds the
  full rules for core and discovery only. A claim to any other profile means the record has the
  content that marks that profile, not that every rule of the profile has been checked.

## Getting to the catalog

Open **http://127.0.0.1:5173** in a browser when the catalog is running on your own machine. Use
that exact address, not `localhost`: sign-in does not work from `localhost`.

If someone else runs the catalog for you, use the address they give you in place of
`http://127.0.0.1:5173` throughout this guide.

To run it yourself you need Docker. The steps are in the [README](../README.md#run-it).

You do not need an account to look at records or to fill in the form. You need to sign in, and
to be an administrator, to harvest.

## Looking at what the catalog holds

The catalog's first page offers four choices: browse records, create a new record, harvest
records, and search the catalog.

**Browse records** lists the published records, newest first, 20 to a page. Each title opens
that record's page. **Search catalog** is the same list with a box for words: it keeps the
records whose title, keywords, creators, measured variables or description hold what you type,
and shows the best match first. A word matches whatever its ending, so "ages" finds "age"; put
"two words" in quotes to keep them together, and -word to leave a word out. The list can be
ordered by best match, by what changed most recently, or by title. Down the left are the filters:
chips that narrow the results by where a record came from, who published it, how detailed it is,
and its keywords and kind (the number on each chip is how many records it would leave), and the
"Data covering" dates, which keep only records
whose own time span overlaps that window; a record that gives no time span is left out while a
date is set.

The map beside the results shows the area each record on the page covers; point at a record in
the list and its area lifts on the map. Draw a box on the map to keep only records whose own area
overlaps it. The filters in force are listed as chips above the results, each with a cross to drop
it.

Programs reach records through the catalog feed and through each record's own address.

**The feed** lists every published record:

- http://127.0.0.1:5173/catalog.ttl (Turtle)
- http://127.0.0.1:5173/catalog.jsonld (JSON-LD)
- http://127.0.0.1:5173/catalog.xml (RDF/XML)

The feed is written in DCAT, so another catalog can harvest this one from it. It is paged, 100
records to a page; add `?page=2` for the next. Add `?modified_since=2026-11-01` to list only
records changed since a date.

**The sitemap** at http://127.0.0.1:5173/sitemap.xml lists every published record's address with
the date it last changed, in the sitemaps.org form that search engines and schema.org harvesters
read. It is an index pointing to one or more child sitemaps (`/sitemap/1.xml` and so on), so a
harvester can fetch only the records that changed.

**A record's address** looks like `http://127.0.0.1:5173/records/` followed by a long identifier.
Copy one from the feed, from a line beginning `dcat:record`. Opened in a browser it shows a plain
summary page. To get the record in another form, add one of these to the end of the address:

| Add this | You get |
|---|---|
| `?format=cdif` | The CDIF record, as JSON-LD. This is the record the catalog stores. |
| `?format=dcat-jsonld` | The same record as DCAT-AP, in JSON-LD. |
| `?format=dcat-ttl` | The same record as DCAT-AP, in Turtle. |
| `?format=geodcat-jsonld` | The same record as GeoDCAT-AP, in JSON-LD (offered when the record has a geographic extent). |
| `?format=geodcat-ttl` | The same record as GeoDCAT-AP, in Turtle (offered when the record has a geographic extent). |
| `?format=html` | The summary page. |

Software can ask for the form it wants with an `Accept` header instead. The summary page lists the
forms a record is offered in at its foot, so GeoDCAT-AP shows there only for records that have an area.

**To see which profiles a record claims**, open it with `?format=cdif` and find `schema:subjectOf`,
then `dcterms:conformsTo` inside it. That list is the record's claims.

### Opening a record in the form

At the foot of a record's summary page is a link, **Open a copy of this record in the form**. It
opens the form filled in from that record, as a new record of your own. Changing the copy does
not change the record in the catalog; editing a harvested record itself is not built yet.

The form shows less than a record can hold. Where a record says something in a way the form has
no field for, the copy is simplified: a keyword taken from a vocabulary becomes its label, for
example. Parts the form has no fields for at all, such as how the data were structured, are
kept in the copy unchanged but cannot be seen or edited there.

If you already have a record in progress in the same browser, you are asked first, because
opening the copy takes its place.

## Describing a dataset with the form

The page at http://127.0.0.1:5173 is a form for describing one dataset. It follows the core and
discovery profiles.

1. **Start from a DOI, if the dataset has one.** Paste it into the "Start from a DOI" box and
   choose "Fill from DOI". The catalog fills in what the DOI's registry knows: title, authors,
   publisher, dates, description, licence, keywords. It fills only fields that are still empty.
   Check each one; registries are sometimes out of date.
2. **Work through the five tabs**: Basic Info, Attribution, Access & Distribution, Coverage &
   Quality, and Metadata Record. Each field has a line of help under it.
3. **Pick people and organisations from the lists.** Typing a name in an author field searches
   ORCID; typing in a publisher or funder field searches ROR. Picking from the list stores the
   person's or organisation's identifier, not just the name.
4. **You do not need to save.** The record saves as you type, and comes back if you close the
   page and return to it in the same browser.
5. **Choose "Check my record"** under "Check and submit". The catalog lists what it found, in
   three groups:
   - **Must be fixed before you can submit**
   - **Recommended**
   - **Worth considering**

   Each finding links to the field it is about.
6. **Choose "Submit record"** when nothing must be fixed.

Two things to know:

- A submitted record is **not published yet**. It does not appear in the feed. Review and
  publishing of submitted records is not built.
- A record you save while signed in is yours. Nobody else can open it, and when you sign in on
  another computer it is listed under "Your records", above the form, with a button to open it.
- A record you start without signing in is kept only by the browser you started it in, and
  anyone who has its address can read and change it. Sign in and change something in it, and it
  becomes yours.

"Start a new record" clears the form for another dataset.

## Signing in

Choose "Sign in with ORCID" at the top of the page and sign in on ORCID's own page. ORCID sends
you back to the catalog, which then shows your name. The catalog never sees your ORCID password.

Signing in does not change what you can read. It matters for harvesting, which is for
administrators. The person who runs the catalog decides who is an administrator.

If there is no "Sign in with ORCID" link, sign-in has not been set up on that copy of the catalog.

## Harvesting: gathering records from a source

Harvesting is how most records get into the catalog. You point the catalog at a source, and it
fetches each metadata file, turns it into CDIF and checks it.

Today the catalog harvests these kinds of source. You must be signed in as an administrator.

- A **web folder** is a web address that lists metadata files as links.
- A **GitHub folder** is a folder in a GitHub repository. Give the address of the folder as it
  appears in your browser, such as
  `https://github.com/owner/repo/tree/main/examples` (or just
  `https://github.com/owner/repo` for the repository's default branch and its root). The catalog
  lists the folder through GitHub's own interface and fetches each file in its raw form, so the
  HTML that GitHub wraps around a file is not mistaken for the file. Files in subfolders are
  picked up too. Without a sign-in, GitHub limits how often its listing can be asked, so very
  large repositories may need to be harvested a folder at a time.
- A **sitemap** is the file a site publishes to list its pages, usually at `/sitemap.xml`. Each
  page it lists is either a metadata file or a web page that carries its metadata inside it, as
  many data repositories' dataset pages do. A sitemap lists every page of a site, so you can
  give a piece of text that the wanted addresses hold, such as `/dataset/`; other pages are
  left alone. A page with no metadata in it is reported as a problem and nothing is stored.
- A **CSW catalogue** is another catalogue that offers the CSW search interface, as GeoNetwork,
  pycsw and Esri Geoportal do. Give the address of its CSW service, which for GeoNetwork ends in
  `/srv/eng/csw`. The catalog asks it for the list of its records, then for each record in
  full, as ISO metadata. It stops at 5,000 records unless the source's `limit` setting says
  otherwise; that setting can only be given through the address list described below
  (`"config": {"limit": 40000}`). While a list is cut short by the limit, no record is withdrawn
  for being missing from it.
- An **OAI-PMH repository** is a repository that offers OAI-PMH, the interface Zenodo, Dataverse,
  DSpace and DataCite use to hand their metadata to aggregators. Give the address of its
  OAI-PMH service (for Zenodo, `https://zenodo.org/oai2d`). The catalog asks for the list of
  record identifiers, then for each record, as Dublin Core. Two settings, given through the
  address list described below, change that: `prefix` names another form the repository offers
  (`"datacite"` gives fuller records where it is offered), and `set` names one collection of the
  repository instead of all of it. The same 5,000 record `limit` applies. A record the
  repository marks as deleted is withdrawn here.
- A **STAC catalogue** describes satellite imagery and other data laid out in space and time.
  Give the address of a STAC service (such as `https://earth-search.aws.element84.com/v1`), of
  its list of collections, or of a catalogue file (`catalog.json`). The catalog takes each
  **collection** as one record. The single scenes or files inside a collection, which STAC
  calls items, are not harvested. A collection rarely says when it last changed, so each is
  fetched on every run and recognised as unchanged by its content.
- A **DCAT catalogue** is one document, or a run of pages, that describes many datasets. Open
  data portals publish these for each other: a CKAN portal at `/catalog.ttl`, a United States
  agency at `/data.json`, and this catalog's own feed. Give the address of the document. The
  catalog takes each dataset in it as one record, with its downloads, publisher and contact,
  and follows the pages to the end. A dataset that has no web address of its own, only a short
  identifier, is given the catalogue's address followed by that identifier.
- A **Socrata open-data portal** is a government or civic data portal running Socrata software,
  such as `https://data.cdc.gov` and many United States state and city portals. Give the
  portal's web address. The catalog lists the portal's datasets through its own interface and
  takes each as one record, with the columns it describes; stories and other non-dataset assets
  are left out. The same 5,000-record `limit` applies.
- The **NIAID Data Discovery Portal** aggregates several million dataset records from dozens of
  repositories. Give the address of its API, `https://api.data.niaid.nih.gov/v1`. The portal is
  large, so you will usually narrow it: a search query (for example
  `healthCondition.name:"influenza"`) and a single repository name (for example `Zenodo`) are
  optional settings, and the `limit` (1,000 by default) caps how many records a run takes. Some
  of the portal's records do not yet meet the catalog's rules and are kept without being
  published, the same as any other record that falls short.
- An **SDMX structure API** is the interface statistical agencies such as the BIS, the ECB and
  the ABS publish their data through. Give the address of its SDMX-REST service (for the BIS,
  `https://stats.bis.org/api/v1/`). The catalog lists the service's dataflows and takes each as
  one record, describing its variables and the data download. An optional setting narrows the
  list to one agency, and the `limit` caps a run. As with NIAID, records that do not meet the
  catalog's rules are kept without being published.

**The quick way** is the harvest page: sign in, then choose "Harvest records" on the catalog's
first page. Give the source a name and the web address of the source, choose its kind, and
press "Add". Each
source then has two buttons: "Harvest now" starts a run and shows its progress and its
problems; "Retry failed" looks again at only the files that failed in the last run. Beside each
problem is a "View" button: it shows what needs fixing in that record and the record as it was
received, and, where the record could be read into the form, opens a copy there to be corrected.

**Files on your own computer** can be uploaded on the same page, under "Upload files". Give the
batch a name, choose the files, and press "Upload". They go through the same steps as
harvested files: the catalog works out what each one is, converts it, checks it and publishes
it if it passes, and the batch then shows what happened to each file. A batch has an
"Add files" button in place of "Harvest now": a file added under a name already in the batch
replaces the earlier one. Up to 200 files can be sent at a time, each no larger than about
5 MB. Files must be text (JSON, JSON-LD, XML or Turtle); a zip file is not unpacked.

The steps below do the same through the catalog's interactive address list at
**http://127.0.0.1:8000/docs**, which lets you fill in and send each request from the browser,
and offers a few things the page does not (clearing a source, stopping a run). Sign in at
http://127.0.0.1:5173 first, in the same browser.

### 1. Register the source

Open `POST /api/harvest/sources`, choose "Try it out", and send:

```json
{
  "title": "Example data centre: ISO records",
  "url": "https://data.example.org/metadata/iso/",
  "type": "waf",
  "frequency": "MANUAL"
}
```

- `title` is your name for the source.
- `url` is the folder's address.
- `type` is `waf`, for a web folder.
- `frequency` is how often to harvest on its own: `MANUAL` (only when you ask), `DAILY`,
  `WEEKLY`, `BIWEEKLY` or `MONTHLY`.

The answer includes the source's `id`. Keep it.

By default the catalog picks up files ending in `.json`, `.jsonld`, `.xml`, `.ttl` and `.rdf`,
and follows sub-folders three levels down.

### 2. Start a run

Open `POST /api/harvest/sources/{source_id}/jobs`, give the source's `id`, and send it. The
answer includes the run's `id`. A worker picks the run up within a few seconds.

### 3. Read the result

Open `GET /api/harvest/jobs/{job_id}` with the run's `id`. When its `status` is `finished`, the
`stats` say what happened to each file:

| Count | Meaning |
|---|---|
| `added` | A new record was stored. |
| `updated` | The file had changed, and its record was replaced. |
| `not modified` | The file had not changed since the last run. Nothing was done. |
| `deleted` | The file is gone from the source, so its record was withdrawn. |
| `errored` | Something went wrong with this file. The `errors` list says what, for each one. |

A record that was converted but did not pass the check counts under `errored`. It is still
stored, so you can see what is wrong with it, but it is not published. Each error names the
`record_id` it is about; `GET /api/harvest/records/{record_id}` returns that record's findings,
the text as it was received, and the CDIF it became, so an admin can read it or open it in the form.

If some files failed for a passing reason, such as the source being briefly unreachable,
`POST /api/harvest/jobs/{job_id}/retry` looks again at only the ones that failed.

### Managing a source

On the harvest page each source has these further buttons:

- **Edit** changes the source's name, its web address, how often it harvests, and its settings
  (the filters and limits that depend on the kind — a web folder or GitHub folder has the file
  endings to pick up and how many folders deep to go; a sitemap has the text an address must
  hold; a CSW or OAI-PMH source has the most records to take). The kind itself cannot change;
  make a new source for another kind.
- **Reprocess** re-checks the source's stored records against the profiles the catalog looks for
  now, without fetching anything. You need it after a profile is added or changed; see "For the
  person who runs the catalog" below. It asks you to confirm, then says how many records it
  re-checked and how many changed.
- **Clear records** removes every record and run of the source but keeps the source, so you can
  harvest it again from scratch.
- **Delete** removes the source and everything harvested from it.

A source's record counts are shown as small tags. The ones for records that did not publish
(**invalid** and **conflict**) can be clicked to list those records, each with a one-line reason,
and **View** on any one shows the full problems and the record as it was received — the same view
the last run's problem list offers. So you can always see what is failing and why, without
re-running the harvest.

### What happens to each file

1. **It is recognised.** The catalog works out the format from the file's content, never from
   its name.
2. **It is converted to CDIF**, if the catalog has a converter connected for that format.
3. **It is given its claims**: every profile its content fits.
4. **It is checked** against the rules for the profile it reaches.
5. **It is published** if it passes, and then appears in the feed.

### Formats the catalog converts

| Format | Notes |
|---|---|
| CDIF JSON-LD | Stored as it is. |
| ISO 19139, ISO 19115-2, ISO 19115-3 | Also a CSW response holding one record. |
| DataCite XML | One record per file. |
| schema.org JSON-LD | |
| RO-Crate | |
| Croissant | |
| FAIR2 | A large record can take over a minute. |
| NASA UMM-C | |
| DDI 1.2.2, DDI Codebook 2.5 | Checking a large record can take up to 80 seconds. |
| DDI-CDI, as XML or JSON-LD | |
| Dublin Core | As a CSW record or an OAI-PMH record, one per file. |
| EML | |
| FGDC | |
| STAC | Collections only. |
| OGC service descriptions | WMS and WFS. Most are stored but not published yet: they break one rule of the profile the catalog checks against. |

One record per file is expected. A file holding several is reported and not stored.

More formats are **recognised but not converted**, among them SDMX, ArcGIS metadata and
CKAN. Such a file is kept as received and reported with its format's name, so nothing
is lost; it can be converted later, once a converter is connected.

Converting does not guarantee passing. Several converters produce records that fail the check
on a detail, and those are stored but not published. The table in
[design.md](design.md) records how each converter does on its own examples.

### Good manners

The catalog obeys each site's `robots.txt`, including any delay it asks for between requests.
If a site closes an address to robots, the catalog skips it.

A record is withdrawn only when its file is missing from a run in which every fetch worked. A
run with failures never withdraws anything.

## Reading a problem report

Problems are written in plain language where the catalog has wording for them, for example:

> Give an identifier for the dataset, such as its DOI.

Each problem names the part of the record it is about, as a path such as `schema:distribution`,
`0`, `schema:contentUrl`: the first distribution's download address.

Some messages are still the raw text of a rule, such as "Less than 1 values on …". They mean the
same kind of thing, a required value is missing, but have not been given plain wording yet.

## For the person who runs the catalog

**Which profiles the catalog looks for** is set in `server/app/profile-sources.yaml`. It lists
groups of profiles by the repository that defines them: `cdif` (on), `dde` (off) and `geochem`
(off). Change `enabled` to switch a group on or off, then restart the `api` and `worker`
services. The geochemistry group claims nothing yet; its files are waiting on a change in their
home repository.

**After you add or change a profile**, records already in the catalog keep the profile they were
given when they were harvested. The catalog decides a record's profile once, as it comes in, and
an ordinary re-harvest skips a record whose file has not changed — so a newly added profile does
not reach older records on its own. To apply it, **reprocess** the source: the catalog re-checks
each of its stored records against the profiles installed now, using the text it already holds,
without fetching anything. Reprocessing can move a record to a different profile, publish one that
could not be checked before, or — because a new profile may be stricter — unpublish one that no
longer passes, so it is something you ask for, not something that happens by itself. It skips
records that have been withdrawn. It is the **Reprocess** button on each source on the harvest
page (`POST /api/harvest/sources/{source_id}/reprocess` through the API); it reports how many
records it looked at, how many changed, and how many are now at each status.

**Who is an administrator** is set with the `ADMIN_ORCIDS` setting: a list of ORCID iDs. A
person on the list becomes an administrator the next time they sign in.

Setting up sign-in is described in [setup-sandboxes.md](setup-sandboxes.md).

## What is not built yet

- **A geologic-age range.** "Search catalog" ranks records by your words and narrows them by
  source, publisher, detail level, keyword, kind, a box drawn on the map and the time the data
  covers, but it has no geologic-age range in millions of years.
- **A CKAN source.** A CKAN portal that publishes a DCAT feed can be harvested as a DCAT
  catalogue today; one without such a feed cannot yet.
- **Publishing a submitted record**, and any review step before it.
- **Full checking of the profiles beyond core and discovery.**
- **Forms for the richer profiles.** The form covers core and discovery.

## Words used in this guide

| Word | Meaning |
|---|---|
| **CDIF** | The Cross-Domain Interoperability Framework: an agreed way to write metadata so that it can be understood across subject areas. |
| **Profile** | A set of rules for one kind of content in a record. |
| **Claim** | A record's statement that it meets a profile. |
| **Catalog record** | The part of a record that describes the metadata itself: who made it, when, and what it claims. |
| **Harvest** | To fetch metadata records from another site, on request or on a schedule. |
| **Source** | A place the catalog harvests from. |
| **Run** | One harvest of one source. |
| **Feed** | The catalog's list of its published records, for other catalogs to read. |
| **DCAT** | A widely used vocabulary for describing catalogs and datasets. |
| **JSON-LD** | A way of writing linked data as JSON. CDIF records are JSON-LD. |
| **ORCID** | A registry of identifiers for researchers. |
| **ROR** | A registry of identifiers for research organisations. |
| **DOI** | A permanent identifier for a dataset or publication. |
