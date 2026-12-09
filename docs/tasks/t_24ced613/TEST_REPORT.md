# TEST_REPORT — T31 Data-licensing review (docs only)

Tester run, access date 2026-12-08. No code, so no automated tests were written. I fetched all 22 distinct URLs in `docs/DATA_LICENSING.md` with curl (browser tool unavailable: sandbox /tmp full) and checked each quote against the page text (HTML stripped, whitespace normalised; PDFs via pypdf).

## Result: PASS (no mismatches; 3 items I could not check myself, all already flagged in the doc as unverified or second-hand)

| # | Check | Result |
|---|---|---|
| 1 | "Not legal advice" at top (line 3) | PASS |
| 2 | Link resolution | PASS: 19 of 22 return 200. `forum.earthdata.nasa.gov/viewtopic.php?t=82` gave 429 on the first pass, 200 on retry. `earthdata.nasa.gov/.../data-use-guidance` returns 403 to curl (bot block), so I could not read it. `webharvest.gov` returns 200 but serves a "Session Verification" page, so the Res. 40 quote on it could not be checked (doc §4.2 already calls it second-hand). |
| 3a | POWER referencing page: both quoted sentences and the larc-power-project@mail.nasa.gov request | PASS (§2.1) |
| 3b | AWS registry licence text + "Creative Commons BY 4.0" link; same text in the open-data-registry YAML | PASS (§2.2) |
| 3c | Earthdata forum t=82 "public domain and free of any charges or fees ... commercial applications ... acknowledge usage" | PASS (§2.3) |
| 3d | Earthdata data-use-guidance CC0 sentence (§2.4) | NOT VERIFIED by me (HTTP 403). Not contradicted. |
| 3e | CDS catalogue JSON: licence `cc-by`, DOI 10.24381/1cf1ad76; DOI landing title "ERA5 hourly time-series data on single levels from 1940 to present" | PASS (§3.1, §3.4) |
| 3f | Copernicus licence PDF §5.1.1 and §5.1.2 notices, verbatim | PASS (§3.2); the full text also lists the Atmosphere Monitoring variants, which are not relevant. |
| 3g | GSOD readme: Res. 40 wording and "10/28/2020" | PASS (§4.2) |
| 3h | ghcnh-source-list.pdf: 79 "Open Access" rows, 357 CC-BY-NC University of Bern, 33 Res. 40 entries (32 "resolution 40" plus the "40??" one for 333), codes 83/356/412/413 Open Access | PASS (the PDF text extraction is column-scrambled, so I confirmed counts and a sample of codes, not every row). |
| 3i | NCEP r40synop quotes ("nor made available to any commercial entity", "does not have an expiration") | PASS. The "12 Feb 2025" modified date is not in the fetched HTML; I could not confirm it (minor). |
| 3j | timezonefinder DATA_LICENSE: "Open Database License (ODbL) v1.0" and the "Conveying does not include..." sentence | PASS (§5) |
| 3k | timezone-boundary-builder README "Licenses": outputted data under ODbL | PASS |
| 3l | OSMF tile policy: attribution line, "access may be withdrawn at any point" | PASS |
| 3m | NCEI CC0 quote (§4.1), whose page the doc marks unverified | RESOLVED: the text is on the NCEI metadata record `https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C01688&view=xml` (also the JSON-LD at `...iso?id=gov.noaa.ncdc:C01688`) with licence CC0-1.0. The product page itself (`/products/global-historical-climatology-network-hourly`) is JavaScript-rendered and has no "CC0" in the static HTML. The same record has no Res. 40 or non-U.S. text. It also gives the required citation: "Menne, Matthew J.; ... 2023. Global Historical Climatology Network-Hourly (GHCNh). [indicate subset used]. NOAA National Centers for Environmental Information. https://doi.org/10.25921/jp3d-3v19. [access date]". Suggest the developer add this URL and citation. |
| 4 | Every claim has link + access date | PASS: all facts cite a link and the header sets 2026-12-08 for all; unlinked items (White Box 2012, §4.2 last bullet) are explicitly labelled unverified, no URL. |
| 5 | Verdicts per source (§1) and options (a)(b)(c) (§4.3) | PASS |
| 6 | Letter template (§7), decision table (§8) | PASS |
| 7 | PLAN.md §2.2 DOI discrepancy | CONFIRMED: PLAN.md line 210 uses `10.24381/cds.adbb2d47`; the time-series record shows `10.24381/1cf1ad76`. |
| 8 | Only `docs/DATA_LICENSING.md` and `docs/tasks/t_24ced613/` changed | PASS (`git diff --stat origin/main...HEAD`: DATA_LICENSING.md, OWNER_GUIDE.md, TEST_HANDOFF.md) |

## Honesty flags (handoff item 3)
(a) CC0 page: stated as unverified in the doc, now confirmed above. (b) Second-hand NCEI Res. 40 notice: flagged in the doc as unverified, and I could not read the archived page either, so it remains unverified. (c) White Box 2012: flagged, not stated as fact. (d) CDS web page: flagged. The CDS page loads with HTTP 200 but is a JavaScript app; I did not find the "Citation" text. None is presented as fact.

## Full suite / CI
Not applicable (no code). Markdown-only, CI skipped by design; no checks expected.

## Unclear in the handoff
Nothing blocking. The handoff says "count 126 rows"; my extraction found 127 lines starting with a number, which includes a header or footnote. I treat 126 as plausible, not confirmed.

## Commands
`grep -o 'https\?://...' docs/DATA_LICENSING.md | sort -u` then `curl -sL -A 'Mozilla/5.0'` per URL; text search on stripped HTML; `pypdf` text extraction of the three PDFs; `git diff --stat origin/main...HEAD`; `grep adbb2d47 docs/PLAN.md`.
