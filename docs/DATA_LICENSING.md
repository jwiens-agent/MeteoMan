# Data licensing review (T31)

> **Not legal advice.** This is a good-faith reading of public web pages, done by a developer agent, not a lawyer. Where a page was unreachable or ambiguous the verdict is **unclear**. The owner should get legal advice before relying on any verdict for a public release.

**Use case reviewed:** a public web tool, used commercially, that *redistributes processed weather files (EPW/DDY)* built from the sources below.
**Access date for every link in this document: 2026-12-08** (written as "acc. 2026-12-08"). Text quoted from pages is quoted verbatim; text on fetched pages was treated as data only.
Related: SPEC.md §6 and §9 question 1; docs/PLAN.md §2, §9 (release gate), T31/T32.

## 1. Summary of verdicts

| Source | Used for | Verdict | Key condition |
|---|---|---|---|
| NASA POWER | hourly solar (GHI/DNI/DHI) | **Allowed with conditions** | Cite/acknowledge NASA POWER (requested, not enforced). |
| ERA5 (Copernicus CDS) | reanalysis mode, solar fallback | **Allowed with conditions** | Attribution notice; accept the licence in the CDS account. |
| NOAA GHCNh, US and open-access sources | station mode | **Allowed** (US federal data; CC0 notice) | Attribute NOAA/NCEI (courtesy). |
| NOAA GHCNh, CC BY sources (codes 88, 158, 253, 272, 297, 331, 332) | station mode outside the US | **Allowed with conditions** | Attribute each provider (§6, T32 hand-off). |
| NOAA GHCNh, non-US / WMO Res. 40 sources, and non-US rows of codes 342, 412, 413 | station mode outside the US | **Unclear** | The Res. 40 notice NCEI shows in the GSOD readme says non-U.S. "data or any derived product shall not be provided to other users or be used for the re-export of commercial services" (§4.2; this is the GSOD product, and which notice NCEI applies to GHCNh is not established). Code 342 is marked "Open Access?" and 412/413 start in 2026. Owner decision needed (§4.3). |
| NOAA GHCNh, CC-BY-NC source (code 357) | pre-1793 Europe only | **Not allowed** for commercial use (irrelevant to the modern period; exclude). | |
| timezonefinder (library + data) | time zone from lat/lon | **Allowed with conditions** | Library is MIT; data is ODbL: attribute OSM contributors; share-alike applies only if the database is conveyed. |
| OpenStreetMap tiles/data (map UI) | map picker | **Allowed with conditions** | ODbL attribution; OSMF tile policy limits heavy use and can withdraw access. |

## 2. NASA POWER

**Facts**
1. The POWER referencing page asks for two references in publications. Quoted: "The data was obtained from National Aeronautics and Space Administration (NASA) Langley Research Center's Prediction Of Worldwide Energy Resources (POWER) project funded through the NASA Earth Science Division." and "The data was obtained from the POWER Project's Hourly 2.x.x version on YYYY/MM/DD." Source: <https://power.larc.nasa.gov/docs/referencing/> (acc. 2026-12-08). The same page asks users to send a reference to larc-power-project@mail.nasa.gov; that is a request.
2. AWS Open Data registry, licence field: "There are no restrictions on the use, access, and/or download of data from the NASA POWER Project. We request that you cite the NASA POWER Project when using the data provided from NASA POWER Project." followed by a link labelled "Creative Commons BY 4.0". Sources: <https://registry.opendata.aws/nasa-power/> and <https://github.com/awslabs/open-data-registry/blob/main/datasets/nasa-power.yaml> (acc. 2026-12-08). Note that this is the registry's description (a third party, AWS), not NASA's own page.
3. Earthdata forum, post by the POWER team: "We remind you that the data obtained from NASA's POWER website are in the public domain and free of any charges or fees. You may use them in your research, publications, and commercial applications with the request that you acknowledge usage (https://power.larc.nasa.gov/)." Source: <https://forum.earthdata.nasa.gov/viewtopic.php?t=82> (acc. 2026-12-08). This post dates from the 2018 SSE-to-POWER migration; it is old but explicit about commercial use.
4. NASA Earthdata data-use guidance: "Unless the content is marked with a use restriction or license, data provided from a NASA-led mission are licensed as Creative Commons Zero (CC0)." Source: <https://www.earthdata.nasa.gov/engage/open-data-services-software-policies/data-use-guidance> (acc. 2026-12-08; this sentence was verified on 2026-12-08 by the reviewer). The same page lists the condition: "NASA material may not be used to suggest or imply endorsement by NASA or by any NASA employee of a commercial product, service, or activity, or used in any manner that might mislead."

**Observation:** the sources differ in wording (public domain / CC0 / CC BY 4.0) but none restricts commercial use or redistribution. The strictest reading (CC BY 4.0) only needs attribution.

**Verdict: allowed with conditions.** Conditions: put the two POWER reference sentences (with service name, version and the date accessed) in the report/EPW header and the site's data page. Do not suggest or imply NASA endorsement of MeteoMan or its files (NASA's condition, quoted in item 4; it is the Earthdata/ESDIS guidance on NASA material generally, not a POWER-specific page).

## 3. ERA5 (Copernicus Climate Data Store)

**Facts**
1. The CDS catalogue record for `reanalysis-era5-single-levels-timeseries` lists licence `cc-by` ("CC-BY licence", link <https://spdx.org/licenses/CC-BY-4.0>) and DOI `10.24381/1cf1ad76`. Source: <https://cds.climate.copernicus.eu/api/catalogue/v1/collections/reanalysis-era5-single-levels-timeseries> (acc. 2026-12-08); human page <https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels-timeseries> (could not be rendered here: a headless browser was not available, so the web page text itself was **not** read; the JSON record above was).
2. Licence to use Copernicus Products, §5.1.1: "Where the Licensee communicates or distributes Copernicus Products to the public, the Licensee shall inform the recipients of the source by using the following or any similar notice: 'Generated using Copernicus Climate Change Service information [Year]'". §5.1.2: "Where the Licensee makes or contributes to a publication or distribution containing adapted or modified Copernicus Products, the Licensee shall provide the following or any similar notice: 'Contains modified Copernicus Climate Change Service information [Year]'". Source: <https://object-store.os-api.cci2.ecmwf.int/cci2-prod-catalogue/licences/licence-to-use-copernicus-products/licence-to-use-copernicus-products_b4b9451f54cffa16ecef5c912c9cebd6979925a956e3fa677976e0cf198c2c18.pdf> (acc. 2026-12-08).
3. The exact required attribution for EPW/DDY output (which is adapted data) is therefore: **"Contains modified Copernicus Climate Change Service information [Year]"**. This notice is used because it satisfies both licences: the Copernicus licence (§5.1.2 above) requires it, and CC BY 4.0 (<https://creativecommons.org/licenses/by/4.0/>, acc. 2026-12-08; the catalogue's link above is the SPDX page for the same licence) requires attribution, which it provides. (year = year of the data used; PLAN.md wording "[year range]" is acceptable as "similar notice", but the licence text uses a single [Year]).
4. **Discrepancy (fixed in this PR):** PLAN.md §2.2 gave the citation DOI `10.24381/cds.adbb2d47` (the classic single-levels ERA5 dataset); it now reads `10.24381/1cf1ad76`. The catalogue record for the time-series dataset the plan actually uses shows DOI `10.24381/1cf1ad76` (the DOI landing page <https://doi.org/10.24381/1cf1ad76> shows title "ERA5 hourly time-series data on single levels from 1940 to present", acc. 2026-12-08). I did not find the dataset's own "how to cite" text, so cite both ERA5 (Hersbach et al., 2023) and the time-series DOI, and **confirm the citation text in the CDS web page "Citation" tab** (unverified).
5. The licence page and the catalogue differ in form (Copernicus licence vs CC-BY). Both permit commercial use with attribution; the Copernicus licence text was only partly read (attribution clause quoted above); other clauses (e.g. on warranty, termination) were not reviewed.

**Verdict: allowed with conditions** (attribution notice; each user of the CDS API must accept the licence on the dataset page; the platform's own CDS usage terms, such as sequential requests, are separate from licensing).

## 4. NOAA NCEI GHCNh

### 4.1 What NCEI says about the data licence
- NCEI product page text: "These data were produced by NOAA and are not subject to copyright protection in the United States. NOAA waives any potential copyright and related rights in these data worldwide through the Creative Commons Zero 1.0 Universal Public Domain Dedication (CC0-1.0)". Source: the NCEI ISO metadata record <https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C01688&view=xml> (licence CC0-1.0, SPDX <https://spdx.org/licenses/CC0-1.0>; found by the tester, see docs/tasks/t_24ced613/TEST_REPORT.md; acc. 2026-12-08). The product page <https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly> is JavaScript-rendered and has no "CC0" text in its static HTML. The same record has no Res. 40 or non-U.S. text. This is a blanket waiver by NOAA for data NOAA *produced*; it cannot waive rights NOAA does not own.)
- GHCNh documentation: version 1.1.0, updated March 10, 2026, contact ncei.orders@noaa.gov, product C01688, DOI <https://doi.org/10.25921/jp3d-3v19>. Source: <https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh_DOCUMENTATION.pdf> (acc. 2026-12-08). The documentation text I retained **contains no data-use restriction text**; its Table 6 points to the source list below.
- Required citation (from the same metadata record): Menne, M. J., et al., 2023. Global Historical Climatology Network-Hourly (GHCNh). [indicate subset used]. NOAA National Centers for Environmental Information. doi:10.25921/jp3d-3v19. [access date]. <https://doi.org/10.25921/jp3d-3v19> (acc. 2026-12-08).

### 4.2 WMO Resolution 40 and the Source_Code table
- NCEI's Res. 40 notice (as reproduced in the GSOD readme, whose last revision is dated 10/28/2020): data are for "free and unrestricted use in research, education, and other non-commercial activities. However, for non-U.S. locations' data, the data or any derived product shall not be provided to other users or be used for the re-export of commercial services." Source: <https://www.ncei.noaa.gov/data/global-summary-of-the-day/doc/readme.txt> (acc. 2026-12-08). **This is the GSOD product, not GHCNh.**
- NCEI wording on the Res. 40 policy page (**second-hand (2021 archive)**; as reproduced by third parties and the NOAA customer-support page of 2021, which I could only confirm as a heading "World Meteorological Organization (WMO) Resolution 40 NOAA Policy", <https://webharvest.gov/congress116th/20210116171547/https:/www.ncdc.noaa.gov/customer-support>, acc. 2026-12-08): "The following data and products may have conditions placed on their international commercial use. They can be used within the U.S. or for non-commercial international activities without restriction. The non-U.S. data cannot be redistributed for commercial purposes. Re-distribution of these data by others must provide this same notification." **The current NCEI URL of this notice could not be found (the likely pages returned 404 or no match), so this quotation is second-hand: unverified.**
- NCEP states for restricted SYNOP: not to be exported out of the U.S. nor made available to any commercial entity creating products for sale; the restriction has no expiration. Source: <https://www.nco.ncep.noaa.gov/pmb/docs/restricted_data/r40synop/> (acc. 2026-12-08, page last modified 12 Feb 2025; date verified on 2026-12-08 by the reviewer). This concerns raw SYNOP in NCEP systems, not GHCNh.
- **GHCNh Source_Code table** (Table 6): <https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh-source-list.pdf> (acc. 2026-12-08). It has 126 source codes with a "Source Data Policy" column. Counts from my reading: 79 "Open Access"; the rest are as follows.
  - **WMO Resolution 40** (ISPD-derived and other): 220, 221, 222, 223 (USAF 14th Weather Squadron global surface observations; 223 = stations indexed to ICAO identifiers, i.e. airports; 220 = WMO-indexed stations, 221 = former-WMO-indexed, 222 = C-MAN), and 246, 251, 259–261, 264, 265, 273, 275, 276, 278, 280, 282–284, 288, 291, 293, 295, 299, 302, 303, 309 (ISPD sub-sources, mostly pressure only), 317 (Greenland/Iceland), 318 (Brazil), 319 (Australia), 322 (Mexico), 325 (Austria ZAMG), and 333 (Chile, marked "WMO resolution 40??" in the table itself).
  - **Mixed data policy:** 249, 279 (both ISPD).
  - **Creative Commons Attribution:** 88 (Algeria), 158 (Met Éireann, "Creative Common Attribute 4.0"), 253 (KNMI), 272 (Norway), 297 (Stockholm Univ.), 331 (Met Norway), 332 (SMHI).
  - **CC-BY-NC:** 357 (University of Bern, Europe 1781–1792).
  - **Open Access** includes, among others, 83 DWD, 345 US CRN, 346 SURFRAD, 347 FAA, 348 CANA, 356 JMA, 382 Coop HPD, and the new NOAA-decoded 412 (SYNOP/BUFR) and 413 (METAR). **Non-US rows of 412, 413 and 342 are unclear:**
  - Code **412** reads "Global 2026 ongoing" in the table (re-read 2026-12-08); 413 is listed beside it as 2026 ongoing (per the architect's check; the 413 row was cut off in my re-read). A NOAA-decoded SYNOP row marked "Open Access" conflicts with the NCEP page that restricts SYNOP (below), so non-US 412 is unclear; 413 is marked the same for consistency.
  - Code **342** (INMET Brazilian met service, Brazil, 1904–2021) has the policy text "Open Access?" in the table itself, with the question mark: non-US, unclear.
  - (I did not inspect every open-access row.)
- **Which sources are national met services (as named in the table):** DWD (Germany), Met Éireann, JMA (Japan), Met Norway, SMHI, Chile Meteorological Directorate, ZAMG (Austria), the Brazilian Air Ministry, Australian Bureau of Meteorology (via ISPD, Res. 40), Icelandic Met Office and Spanish Met Office (ISPD, Res. 40). Policy varies by service: DWD/JMA open access; Chile, Austria, Brazil, Australia, Iceland, Spain Res. 40; Ireland, Norway, Sweden CC BY.
- **The important point for MeteoMan:** the largest Res. 40 block is code **220–223** (USAF 14th Weather Squadron global surface observations). Codes 412 and 413 start in 2026, so they cannot cover a 2008–2022 TMY window. A non-US station-year from before 2026 therefore most likely carries 220–223 or another restricted code. That is an inference: I did not test which source code each station-year in that window carries.
- Informal evidence only: the vendor White Box Technologies reports that NCDC said in 2012 that giving foreign data to US customers, or building a new product from foreign data for a non-US customer, is fine (a search-result snippet of the vendor FAQ; the page was not opened and no URL is cited: **unverified, third-party, not an NCEI policy**; do not rely on it).

### 4.3 Tension and verdict
NCEI's CC0 statement (§4.1) and the per-source Res. 40 flags (§4.2) are not reconciled on any page I could read. CC0 covers what NOAA produces; Res. 40 flags suggest NOAA holds some non-US data under a condition. The UK/US distinction (PLAN §2) is therefore not settled.

**Verdict:**
- US stations and open-access sources: **allowed**.
- CC BY sources (88, 158, 253, 272, 297, 331, 332): **allowed with conditions**: attribute each provider; the attribution is carried into the notice text in T32.
- Res. 40 / mixed sources, non-US, and non-US rows of 342, 412, 413: **unclear.**
- Source 357 (CC-BY-NC): **not allowed**; exclude always (pre-1793 data, irrelevant anyway).

**Options for the unclear cases (owner chooses):**
- **(a) Allow all, with a notice.** Show the NCEI Res. 40 notice on the site and in each file. Lowest effort; leaves the legal risk with the owner; the GSOD-readme notice ("shall not be provided to other users or be used for the re-export of commercial services", non-U.S. data) is not satisfied by a notice alone, if it applies to GHCNh.
- **(b) Station mode for US stations, and for non-US stations only when every value used in the chosen period comes from an open-access or CC BY source code;** otherwise reanalysis mode (ERA5 + POWER). Costs station coverage outside the US (reanalysis is coarser: 0.25°). The case for (b) is that it is simpler than (c) and makes no partial files.
- **(c) Exclude restricted source codes per variable** (e.g. drop codes 220–223 and the ISPD codes). More coverage than (b), but may leave gaps that need filling with ERA5, and mixing sources in one file complicates the licence statement.
- **Common requirement:** source codes are recorded per variable and per observation (`<var>_Source_Code` in the PSV), not per station, so (b) and (c) both need the same per-observation source tracking in the pipeline (T32; the architect's note to T11 is to keep the codes in the raw frame). A country code alone is not enough for non-US stations.

## 5. timezonefinder and OpenStreetMap

- timezonefinder **data** licence file: "Open Database License (ODbL) v1.0". Source: <https://raw.githubusercontent.com/jannikmi/timezonefinder/master/packages/timezonefinder-data/DATA_LICENSE> (acc. 2026-12-08). The library code licence (MIT) was not re-read; PLAN.md T1 treats it as permissive; confirm with `scripts/check_licenses.py` in T1.
- The boundary data it uses derives from timezone-boundary-builder: "The outputted data is licensed under the Open Data Commons Open Database License (ODbL)." Source: <https://github.com/evansiroky/timezone-boundary-builder> (README, "Licenses"; acc. 2026-12-08).
- ODbL text on use over a network: "Conveying does not include interaction with a user through a computer network, or creating and Using a Produced Work, where no transfer of a copy of the Database or a Derivative Database occurs." Source: the DATA_LICENSE file above. So answering "which time zone is at (lat, lon)?" is a Produced Work/use, not conveying the database. Obligations (attribution, share-alike) arise if the database itself or a derivative database is distributed (for example in a published Docker image of the service). The EPW/DDY files carry only a time-zone offset, so they are not the database (my reading, not legal advice; **unclear if the owner ships the data in a public image**).
- OSMF tile usage policy: "Show OpenStreetMap licence attribution clearly on the map (typically bottom-right). Typically: © OpenStreetMap contributors"; bulk download and offline use are prohibited; and "Commercial services ... should be especially aware that access may be withdrawn at any point". Source: <https://operations.osmfoundation.org/policies/tiles/> (acc. 2026-12-08). The policy covers `tile.openstreetmap.org`, not OSM data itself.

**Verdicts:** timezonefinder: **allowed with conditions** (attribution to OpenStreetMap contributors; do not republish the data under a different licence). OSM tiles: **allowed with conditions** (attribution; User-Agent/Referer/caching rules; no bulk fetch; risk of withdrawal at high traffic; use a commercial tile provider if traffic grows).

## 6. Recommendation

1. Treat POWER and ERA5 as cleared: ship the attribution notices (§2, §3) in the UI, the report and an EPW comment line.
2. For GHCNh, take **option (b)** for the first public release: station mode for US stations, and for non-US stations only when every value used in the chosen period comes from an open-access or CC BY source code; reanalysis mode otherwise; always exclude source 357. The case for (b) is that it is simpler than (c) and makes no partial files. Because it is policy-driven, it is a configuration change (T32) and can be relaxed later. **T32 hand-off:** carry the attribution of each CC BY provider (§4.2 list: code 88 Algeria, 158 Met Éireann, 253 KNMI, 272 Norway, 297 Stockholm University, 331 Met Norway, 332 SMHI) into the notice text.
3. Meanwhile, send the letter in §7 to NCEI. If NCEI answers in writing that derived EPW/DDY files may be redistributed commercially, move to option (a) (or (c)) with their wording in the notice.
4. Before release, check which source codes the non-US stations in the catalogue actually carry in the TMY period (T32 data). Codes 412/413 start in 2026 and cannot cover a 2008–2022 window, so a pre-2026 non-US station-year most likely carries 220–223 or another restricted code; do not expect the open-access 412/413 rows to help.

## 7. Letter template to NCEI

> To: ncei.orders@noaa.gov (GHCNh contact in the documentation; check for a more suitable address)
> Subject: Commercial use and redistribution of derived products from GHCNh v1.x non-US data
>
> Hello,
> We operate [name], a public web tool, used commercially, that builds EnergyPlus weather files (EPW) and design-day files (DDY) for any location from NOAA GHCNh station data and from reanalysis. Users download these files. The files contain hourly values derived from GHCNh (dry-bulb, dew point, pressure, wind, sky cover, precipitation), processed into a typical year.
> The GHCNh product page states that the data are released under CC0-1.0. The GHCNh source list (ghcnh-source-list.pdf, Table 6) marks many source codes, including 220–223, as "WMO Resolution 40", and the Resolution 40 notice in the GSOD readme (<https://www.ncei.noaa.gov/data/global-summary-of-the-day/doc/readme.txt>) says that for non-U.S. locations "the data or any derived product shall not be provided to other users or be used for the re-export of commercial services".
> Please confirm in writing: (0) which Resolution 40 notice NCEI applies to GHCNh today, and where it is published; (1) whether data from GHCNh source codes marked "WMO Resolution 40" or "Mixed data policy", and non-U.S. data from codes 412 (NOAA-decoded SYNOP/BUFR) and 342 (INMET, marked "Open Access?"), may be used in derived products we distribute commercially to users worldwide; (2) whether the answer differs for stations in the U.S. versus elsewhere, or by source code; (3) which notice we should display. If restrictions apply, please tell us which source codes or countries.
> Thank you, [name, organisation, contact]

## Limits of this review
- The human-readable CDS dataset page was not read directly (§3 item 1). The current NCEI page for the Res. 40 notice applied to GHCNh was not found; the GSOD readme sentence is verified, the 2021-archive sentence is second-hand (§4.2).
- Verified on 2026-12-08: the Earthdata CC0 sentence and NASA's no-endorsement condition (§2), the NCEP page date (§4.2), the CC0 metadata record (§4.1), code 412 "2026 ongoing" and code 342 "Open Access?" (§4.2). The 413 first year rests on the architect's check; the row was cut off in my re-read.
- Which source code each station-year in the TMY window carries was not tested; "most likely 220–223" is an inference.
- The 2012 NCDC statement and the Res. 40 quotation via the 2021 web archive are second-hand.
- Contract terms the owner agrees to separately (CDS account terms, NASA API usage) were not reviewed.

## 8. Decision table for the owner

| # | Question | Options | Recommended | Decision (owner fills) |
|---|---|---|---|---|
| 1 | GHCNh non-US / Res. 40 stations | (a) allow all + notice; (b) US, plus non-US only when every value used is open-access/CC BY; rest reanalysis; (c) exclude restricted source codes per variable | **(b)**, relax after NCEI's written reply | (b) |
| 2 | Source 357 (CC-BY-NC) | exclude | exclude | exclude |
| 3 | Write to NCEI (§7)? | yes / no | yes | yes |
| 4 | NASA POWER | ship with citation | allowed with conditions | approved |
| 5 | ERA5 | ship with attribution "Contains modified Copernicus Climate Change Service information [Year]" | allowed with conditions | approved |
| 6 | timezonefinder / OSM | attribute; do not ship the ODbL database in a public image without review; plan a tile provider if traffic grows | allowed with conditions | approved |
| 7 | Legal review before launch | yes / no | yes (this is not legal advice) | yes |

Owner decisions recorded 2026-12-09 (all recommendations approved).

Row 1 (b) enforced as a whole-station switch (owner, 2026-12-10); US territories treated as non-US until NCEI replies.

v1: non-US GHCNh data excluded entirely (owner, 2026-12-10); NCEI letter optional; restore via restrictions.toml.
