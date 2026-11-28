---
title: "Vintaj MY: an open archive of dated vintages of Malaysian monetary and financial statistics"
author: "Aiman Malib (Sasa Teguh, Perak, Malaysia) · ORCID 0009-0000-1719-9800"
date: "{{tarikh}} · Data descriptor, version {{versi_kertas}}"
---

## Abstract

Official statistics change after they are first published, and research on forecasting and policy needs the data as it was
known at the time. Archives of such real-time data exist for the United States (ALFRED, the Philadelphia Fed real-time data
set), but we found none for Malaysia. Vintaj MY archives every version of every dataset on the open data portal of Bank Negara
Malaysia (data.bnm.gov.my): {{dataset}} datasets on interest rates, exchange rates, money and credit, payments, insurance and
takaful, government finance and the external sector, with observations from {{obs_awal_tahun}}. Capture started on
{{vintaj_pertama}} and runs every 3 hours with conditional HTTP requests. Each dataset is stored as a row-level history in which
every row carries the time it was first seen and the time it was replaced or removed, together with a table of revised values,
a version index and the dataset definitions ({{medan_jumlah}} documented fields and {{glosari_jumlah}} glossary entries). Before
release, every stored version is rebuilt from the history and compared row by row with the original file ({{disahkan}} exact in
this release). The data, the archiver (MIT licence) and a read-only Model Context Protocol server for AI assistants are open.

## 1. Background

A published statistic is a statement about the past that can itself change: monthly figures are revised as late returns arrive,
series are rebased, tables are restructured and some datasets stop being served. Croushore and Stark [1] showed that forecast
evaluations depend on which vintage of the data is used, and Orphanides [2] showed that policy rules estimated on revised data
describe decisions that could not have been taken with the data available at the time. Researchers in the United States can
retrieve past vintages from ALFRED [3] and from the real-time data set of the Federal Reserve Bank of Philadelphia [4].

Bank Negara Malaysia publishes {{dataset}} datasets on a new open data portal (data.bnm.gov.my) with static Parquet and CSV files
and an API. The portal shows the current version of each dataset only. Its terms state that the bank "does not provide a guarantee that
any data will be provided continuously" [5], and its API documentation states that tables that stop updating are no longer
served and that the legacy API route will close [6]. On 28 November 2026 the Internet Archive held no captures of the portal
(CDX query), and searches of GitHub and Hugging Face found no archive of its files. A vintage that nobody saves cannot be
recovered later, so the archive described here starts with the portal itself.

## 2. Source data

The portal groups its datasets into {{n_seksyen}} sections. The largest sections are listed below; the full catalogue is part of
the release (`bnm/katalog.parquet`).

{{jadual_seksyen}}

{{jadual_kekerapan}}

Observations start in {{obs_awal_tahun}}, and {{dataset_sebelum_1990}} datasets start before 1990. The largest tables are
{{terbesar}}. Every dataset page publishes a definition with field names, types and descriptions (including units), a glossary,
a methodology note, the time of the last update and a citation; these definitions are archived with the data.

The data are published under the Terms of Use for BNM Datasets [5], which allow copying, redistribution, commercial use and
combination with other data, provided that the source is attributed ("Source: Bank Negara Malaysia"), the terms are linked and
the user does not imply endorsement or reproduce the bank's name or emblem on the data. Vintaj MY follows these conditions; it is
not affiliated with or endorsed by Bank Negara Malaysia.

## 3. Methods

**Capture.** Every 3 hours the archiver reads the catalogue and requests every dataset file with the `ETag` and `Last-Modified`
values of the previous response. Unchanged files are answered with HTTP 304 and cost no transfer. A changed file is stored once
under its SHA-256 digest and appended to an index (`catatan/fail.jsonl`) with the capture time, the digest of the previous
version, the size and the server headers. Requests are spaced one second apart. Temporary errors (HTTP 403, 429, 5xx and network
errors) are retried and are never recorded as versions; after six consecutive temporary errors the run pauses once and then stops
early, and the next run continues. HTTP 404 and 410 are recorded as the removal of a dataset. Dataset definitions are captured
once a day; a new definition object is stored only when its content changes, while update stamps are logged.

**History.** For each dataset, every new version is compared with the open rows of its history using multiset difference on the
full row. Rows that disappeared receive `vintaj_hingga`; rows that appeared are inserted with `vintaj_dari`. The result is a type 2
slowly changing dimension [7], so the dataset as it stood at time t is the set of rows with `vintaj_dari <= t` and either no
`vintaj_hingga` or `vintaj_hingga > t`. A revision is recorded when a disappearing row and an appearing row share the same key and
differ in a value column; the key is the smallest set of non-numeric columns that is unique within the version. When the columns
of a dataset change, its history is closed and continued in a new segment. Times are capture times in UTC.

**Release.** A release copies the history, revision and version tables, the latest catalogue and definitions, and the capture
logs. All numbers in the dataset card and in this descriptor are generated from the files of the release.

## 4. Data records

| Path | Content |
|---|---|
| `bnm/sejarah/<dataset>.parquet` | dataset columns plus `vintaj_dari` and `vintaj_hingga` (UTC) |
| `bnm/revisi/<dataset>.parquet` | `vintaj`, `kunci` (key as JSON), `lajur` (column), `lama` (old value), `baru` (new value) |
| `bnm/versi.parquet` | one row per version: SHA-256, capture time, server `Last-Modified`, rows, rows added, removed and revised |
| `bnm/katalog.parquet` | catalogue at the latest capture |
| `bnm/meta/<dataset>.json` | definition at the latest capture |
| `bnm/catatan/*.jsonl` | logs of versions, catalogue changes, definition changes and capture runs |

This release holds {{versi}} versions of {{dataset}} datasets, {{baris_semasa}} rows in the latest vintage and {{baris_sejarah}}
rows in the history tables ({{saiz_mb}} MB). The data as published at a given time can be read with one query:

```sql
SELECT * EXCLUDE (vintaj_dari, vintaj_hingga)
FROM 'bnm/sejarah/opr_decisions.parquet'
WHERE vintaj_dari <= TIMESTAMP '2026-12-01 00:00:00'
  AND (vintaj_hingga IS NULL OR vintaj_hingga > TIMESTAMP '2026-12-01 00:00:00');
```

## 5. Technical validation

**Exact rebuild.** For every version whose original file is still stored, the archiver rebuilds the dataset as of the capture
time from the history and compares it with the original file in both directions (multiset difference). In this release
{{disahkan}} versions match exactly. The test suite (21 tests) covers new versions, revised values, removed and duplicated rows,
schema changes, missing objects, HTTP 304, 403, 404 and 410 responses, the disk-space guard and the query server, and runs on
every commit.

**Server timestamps do not date releases.** At the first capture, all {{umur_90h}} of {{umur_n}} files carried a `Last-Modified`
time within 90 days before capture (median age {{umur_median_h}} days; {{umur_7h}} within 7 days, {{umur_30h}} within 30 days).
Datasets reaching back to {{obs_awal_tahun}} therefore show the time the portal generated the file, not the time the figures were
first released. The archive uses its own capture times for this reason and keeps the server value separately.

**Blocking.** The portal sits behind a content delivery network that occasionally refuses requests from data-centre addresses.
At most {{larian_ralat_maks}} of {{larian_diperiksa_maks}} requests in one run were refused with HTTP 403 in the runs of this
release; these requests were retried and are not part of the version index.

## 6. Usage notes and limits

- No vintage exists before {{vintaj_pertama}}. Capture times are bounded by the 3 hour schedule and by outages of the archiver;
  `catatan/larian.jsonl` lists every run.
- Revisions are detected from the data, not from release notes. The authoritative figures are those on the portal.
- Releases are versioned on Zenodo; the Hugging Face copy is updated more often. The `vintaj` package answers as-of queries
  directly and provides a Model Context Protocol server [8] with dataset search in English and Malay.

## 7. Availability

- Data: https://huggingface.co/datasets/sasateguh/vintaj-my and the Zenodo record of this release. Dataset values: Terms of Use
  for BNM Datasets; tables and logs created by the project: CC BY 4.0.
- Code: https://github.com/sasateguh/vintaj (MIT).

## 8. Use of AI

The archiver, the tests and the first draft of this descriptor were written with the help of Claude (Anthropic). The author
reviewed the code and the text, ran the tests, and checked every stored version against the original files. All numbers in this
descriptor are generated by a script from the released files.

## References

1. Croushore, D. and Stark, T. (2001). A real-time data set for macroeconomists. *Journal of Econometrics*, 105(1), 111–130.
2. Orphanides, A. (2001). Monetary policy rules based on real-time data. *American Economic Review*, 91(4), 964–985.
3. Federal Reserve Bank of St. Louis. ALFRED: Archival Federal Reserve Economic Data. https://alfred.stlouisfed.org
4. Federal Reserve Bank of Philadelphia. Real-Time Data Set for Macroeconomists. https://www.philadelphiafed.org/surveys-and-data/real-time-data-research
5. Bank Negara Malaysia. Terms of Use for BNM Datasets. https://data.bnm.gov.my/terms-of-use
6. Bank Negara Malaysia. Open API: Versioning. https://data.bnm.gov.my/openapi/versioning
7. Kimball, R. and Ross, M. (2013). *The Data Warehouse Toolkit*, 3rd edition. Wiley.
8. Model Context Protocol. Specification. https://modelcontextprotocol.io
