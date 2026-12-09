# Test report — T31 fix round 1 (t_9c963f8c)

Docs only; no automated tests and no CI exist for this change (markdown only, no checks expected). Head tested: 6774921.

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | M1 "cannot be redistributed" no longer stated as current NCEI wording; letter question (0) | PASS | `grep -n "cannot be redistributed"` gives only §4.2 line 54, labelled "second-hand (2021 archive)". §1 row, §7 and OWNER_GUIDE line 8 quote the GSOD readme sentence. I fetched the GSOD readme: it contains "to other users or be used for the re-export of commercial services" and revision date 10/28/2020. |
| 2 | M2 412/413/342 unclear; letter Q(1); rec 4 and "important point" rewritten; USAF-origin sentence gone | PASS | I downloaded the source-list PDF and read it: 342 "Open Access?" (INMET, Brazil, 1904–2021); 412 Global 2026 ongoing; **413 Global 2026 ongoing** (resolves the developer's unverified point). §1 row 3, §4.2 (lines 61–63, 66), §4.3 line 75, rec 4 (line 98) and letter line 108 are all present. `grep historically` finds nothing. The "USAF/14th Weather Squadron" label for 220–223 is in the PDF table itself. |
| 3 | m1 CC BY codes allowed with conditions; T32 hand-off lists providers | PASS | §1 line 16; §6 T32 hand-off lists 88, 158, 253, 272, 297, 331, 332. The PDF shows those codes as Creative Commons Attribution. |
| 4 | m2/m3/m4 | PASS | §3 has the CC-BY-4.0 link and "satisfies both licences". §4.1 has the ISO metadata URL and Menne et al. doi:10.25921/jp3d-3v19. §2 and §4.2 say "verified on 2026-12-08 by the reviewer". The POWER verdict has the no-implied-endorsement condition. The Earthdata page returned HTTP 403 to direct fetch, so I checked a web.archive.org copy: it has "licensed as Creative Commons Zero (CC0)" and "imply endorsement by NASA or by any NASA employee of a commercial product, service, or activity". Both DOIs resolve (HTTP 200). |
| 5 | Options in §4.3 | PASS | (b) wording is exactly as required (line 96). The per-variable/per-observation `<var>_Source_Code` statement is present. `grep "literal reading"` finds nothing. |
| 6 | Limits before decision table; doc ends with table | PASS | Headings end `## Limits of this review` then `## 8. Decision table`; the table is the last content. |
| 7 | PLAN.md ERA5 DOI; rec 5 and "Also found" removed | PASS | `git diff d6a9881 HEAD -- docs/PLAN.md` is one line: `cds.adbb2d47` to `1cf1ad76`, Hersbach et al. kept. |
| F | Only allowed files changed | PASS | `git diff --name-only d6a9881 HEAD`: docs/DATA_LICENSING.md, docs/PLAN.md, docs/tasks/t_24ced613/OWNER_GUIDE.md, docs/tasks/t_9c963f8c/TEST_HANDOFF.md. |

## Notes
- Full suite: n/a (docs only). Uncovered criteria: none among items 1–7.
- Handoff accuracy: matches. The Limits line saying the 413 first year rests on the architect's check could now be updated, since the PDF row shows 2026. This does not block, because the claim is true.
- Heading numbering skips from §7 to an unnumbered Limits, then §8. Acceptable.
- Tester environment: /tmp was full, so the PDF text was read via the file reader.
