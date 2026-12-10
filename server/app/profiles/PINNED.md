# Validation files

One folder per profile the server can validate. Each holds two files taken from
[metadataBuildingBlocks](https://github.com/Cross-Domain-Interoperability-Framework/metadataBuildingBlocks):

| File | Source |
|---|---|
| `schema.json` | `_sources/profiles/cdifCompositeProfile/<profile>/resolvedSchema.json`, copied unchanged. For a single level (`cdifCore`): `_sources/profiles/cdifProfile/<profile>/resolvedSchema.json` |
| `rules.shacl` | generated there with `python tools/validate_shacl.py <profile> --emit-shapes rules.shacl` |
| `conformance.json` | single levels only: `_sources/profiles/cdifProfile/<profile>/conformance.json`, copied unchanged. It holds the level's conformance address, which a single level's schema does not name |

- **Pinned commit:** tag `snapshot-2026-12-08` = `c9478bec81` (2026-12-08). The form files in
  `web/public/forms/` are pinned to the same tag. `rules.shacl` was regenerated at this tag with
  `pyshacl`/`PyYAML`; `schema.json` and `conformance.json` are the tag's files copied unchanged.
- The profile's examples and failing test cases, from the same commit, are in
  `server/tests/fixtures/<profile>/` and are what the tests check the validator against.

`cdifCore` was added on 20 November 2026 from the same commit. Its rules were generated from files
taken out of that commit with Unix line endings; the `CoreDiscovery` rules were generated from a
Windows checkout and hold `\r\n` inside their query text. Regenerated the same way, the two
`CoreDiscovery` files have the same statements, so the difference is only in that white space.

The server compares the profiles to decide what a record claims: a record claims the profile with
the fewest conformance addresses that has every field the record fills. Pin all profiles of **one
CDIF version** from one commit, or that comparison is between two different snapshots of the same
version. Profiles of different CDIF versions may be pinned side by side (see below): the comparison
stays correct because a version's conformance addresses (`.../core/2.0`) never overlap another's
(`.../core/1.1`), so `profile_for` and `level_for` never mix versions.

## CDIF 2.0 profiles

`CoreDiscovery` and `cdifCore` are the two the submission form needs; the rest of the CDIF 2.0
profiles are pinned here too, from the same `snapshot-2026-12-08` tag, so a harvested 2.0 record is
validated against the level its own catalog record declares (`validate.profile_for`), the same way
1.1 records are.

- **Pinned (13):** `CoreDiscovery`, `cdifCore`, `cdifAccess`, `cdifCodelist`, `cdifConceptScheme`,
  `cdifDataDescription`, `cdifDataStructure`, `cdifDiscovery`, `cdifManifest`, `cdifProvenance`,
  `cdifComplete`, `cdifNIAID`, `xasDocument`. Single levels take their `conformance.json` from
  `_sources/profiles/cdifProfile/<profile>/`; composites take `schema.json` from
  `_sources/profiles/cdifCompositeProfile/<profile>/` and name their conformance in the schema.
- **Not pinned:** `DiscoveryDataDescription` and `DiscoveryDataDescriptionStructure` — in this
  snapshot both declare exactly `core/2.0` + `discovery/2.0` under `schema:subjectOf` (the
  data-description and data-structure levels contribute no conformance address of their own), which
  is identical to `CoreDiscovery`, so `profile_for` could never tell the three apart. Pin them when
  the upstream schema gives them a distinct conformance declaration. (An mBB quirk.)
- **Messages:** `server/app/messages/<profile>.json` — entries shared with the existing 2.0 and 1.1
  wording are reused verbatim; the rest were authored in plain British English. Every 2.0 profile is
  in the `PROFILES` list in `test_validate.py`.

## CDIF 1.1 profiles (`<profile>-1.1`)

A harvested record is validated against the profile its own catalog record declares
(`validate.profile_for`). Records still in the wild declare CDIF **1.1** conformance, so the 1.1
profiles are pinned here beside the 2.0 ones, in folders suffixed `-1.1`. A 1.1 record then
validates against the 1.1 schema and rules; `profile_for` matches by exact conformance address, so
the suffix is only a label (it marks the `profiles-v1.1` snapshot, not necessarily each level's
conformance version — `xasDocument-1.1` conforms to `xasCore/1.0`).

- **Pinned tag:** `profiles-v1.1` = `4127821137`. `schema.json` is that tag's `resolvedSchema.json`
  copied unchanged; `rules.shacl` was generated at that tag with `python tools/validate_shacl.py
  <dir> --emit-shapes rules.shacl` (`pyshacl`/`PyYAML`); `conformance.json` is copied for single
  levels only.
- **Pinned (11):** `CoreDiscovery`, `cdifCore`, `cdifDiscovery`, `cdifDataDescription`,
  `cdifDataStructure`, `cdifManifest`, `cdifProvenance`, `cdifCodelist`, `cdifConceptScheme`,
  `cdifComplete`, `xasDocument`.
- **Not pinned:** `DiscoveryDataDescription` and `DiscoveryDataDescriptionStructure` — their
  `resolvedSchema.json` declares nothing under `schema:subjectOf`'s `dcterms:conformsTo`, so
  `profile_for` could never select them. Add them when the upstream schema declares its
  conformance. (An mBB issue.)
- **Quirks noted upstream:** `cdifConceptScheme-1.1` emits no SHACL shapes (validation against it
  is a no-op); `cdifComplete-1.1`'s schema declares only `manifest/1.1` + `provenance/1.1` under
  `subjectOf`.
- **Loader:** several 1.1 schemas (manifest, provenance, data_structure) carry no top-level
  `@context` or `properties`; `validate.load` reads those defensively. The schema-pinned prefixes
  it would hold are used only by `prepare` on the form path, which runs against the 2.0 composite
  profiles that do carry a `@context`.
- **Messages:** `server/app/messages/<profile>-1.1.json` — entries shared with the 2.0 wording are
  reused verbatim; the rest were authored in plain British English. Every `-1.1` profile is in the
  `PROFILES` list in `test_validate.py`, so the message-coverage and no-jargon tests hold it.

Refresh the 1.1 set the same way as the 2.0 set, from a later `profiles-v1.1`-line tag: copy each
`resolvedSchema.json`, regenerate `rules.shacl`, re-seed the message files from the 2.0 wording and
author new gaps, and run the suite.

## Content rules for working out a converted record's claim

These moved to `server/app/conformance/cdif/`, with the files that describe each profile. See
`server/app/conformance/PINNED.md`. Pin them from the same commit as the profiles here.

Do not edit these files here. To refresh: copy `schema.json`, regenerate `rules.shacl`, copy the
examples and `tests/*-fail.json` into the fixtures folder, update the commit above, and run the
tests. Refresh the form files at the same time so the form and the validator agree.

The conformance addresses the server writes into each record are read from `schema.json`, so they
change with it.
