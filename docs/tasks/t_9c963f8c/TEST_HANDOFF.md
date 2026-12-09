# Test handoff — T31 fix round 1 (card t_9c963f8c)

Docs only; no code, no CI. Verify items 1–7 of the architect's comment (https://github.com/jwiens-agent/MeteoMan/pull/7#issuecomment-7535703464) only.

## Setup
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/<your worktree>
git fetch origin && git reset --hard origin/docs/t31-data-licensing
git diff --name-only d6a9881 HEAD
```
Expected files only: `docs/DATA_LICENSING.md`, `docs/PLAN.md`, `docs/tasks/t_24ced613/OWNER_GUIDE.md`, `docs/tasks/t_9c963f8c/TEST_HANDOFF.md` (plus your own TEST_REPORT.md later).

## Cases
1. **M1.** `grep -n "cannot be redistributed" docs/DATA_LICENSING.md docs/tasks/t_24ced613/OWNER_GUIDE.md`: the only hit is DATA_LICENSING.md §4.2 and it is labelled "second-hand (2021 archive)". §1 row "non-US / WMO Res. 40", §7 letter and OWNER_GUIDE line 8 quote the GSOD readme sentence instead ("shall not be provided to other users or be used for the re-export of commercial services"); check it against <https://www.ncei.noaa.gov/data/global-summary-of-the-day/doc/readme.txt>. The letter has question (0): which Res. 40 notice NCEI applies to GHCNh today.
2. **M2.** In the PDF <https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh-source-list.pdf> confirm: 412 "Global 2026 ongoing"; 413 first year 2026 (my fetch cut the 413 row off; the architect confirmed it); 342 policy "Open Access?" (INMET, Brazil, 1904 2021). In the doc: §1 row 3, §4.2 and §4.3 mark non-US 412/413/342 unclear; letter question (1) names 412 and 342; recommendation 4 and the §4.2 "important point" say 412/413 start in 2026 and cannot cover 2008–2022, pre-2026 non-US most likely 220–223 or another restricted code (marked an inference); the "which is what most non-US … ISD historically came from" sentence is gone (`grep -n "historically" docs/DATA_LICENSING.md` → no hit).
3. **m1.** Codes 88, 158, 253, 272, 297, 331, 332 are "Allowed with conditions" in §1 (own row) and §4.3; §6 recommendation 2 has the "T32 hand-off" naming the providers.
4. **m2/m3/m4.** §3 item 3 has the CC-BY-4.0 link and says the notice satisfies both licences. §4.1 has the NCEI ISO metadata URL and the Menne et al. 2023 citation (doi:10.25921/jp3d-3v19). §2 item 4 and §4.2 NCEP bullet say "verified on 2026-12-08 by the reviewer". §2 verdict has the no-implied-endorsement condition; check the quote on <https://www.earthdata.nasa.gov/engage/open-data-services-software-policies/data-use-guidance>.
5. **Options.** §4.3 (b) wording is exactly "station mode for US stations, and for non-US stations only when every value used in the chosen period comes from an open-access or CC BY source code"; the "Common requirement" bullet says codes are per variable and per observation (`<var>_Source_Code`); "only option consistent with a literal reading" is gone (`grep -n "literal reading"` → no hit); the case for (b) is simpler / no partial files.
6. **AC.** `tail -n 12 docs/DATA_LICENSING.md` ends with the §8 decision table; the unnumbered "Limits of this review" comes before it and lists what is now verified.
7. **PLAN.md.** `git diff d6a9881 HEAD -- docs/PLAN.md` shows one line changed: `doi:10.24381/cds.adbb2d47` → `doi:10.24381/1cf1ad76`, Hersbach et al. kept. Recommendation 5 deleted in §6; "Also found" line deleted from the owner guide; §3 item 4 says the DOI was fixed in this PR.

## Edge checks
- `grep -c "unverified" docs/DATA_LICENSING.md` — remaining "unverified" labels should be only for items still unverified (CDS page, 2012 NCDC statement, 2021 archive).
- All new claims have a link and "acc. 2026-12-08".

## Suite
No tests exist for docs; no CI run expected. Expected pass count: n/a.
