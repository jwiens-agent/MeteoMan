# TEST_HANDOFF — T31 Data-licensing review (docs only)

No code, no setup. Files: `docs/DATA_LICENSING.md`. Branch `wt/t_24ced613` (push to `docs/t31-data-licensing`). CI is skipped by design.

## Checks
1. **Disclaimer:** the top says "Not legal advice".
2. **Every link resolves** (open each URL; note ones that 404 or block bots) and each quoted passage is on the cited page. Spot-check at least: POWER referencing page quotes (§2.1); AWS registry licence (§2.2); Earthdata forum t=82 quote (§2.3); CDS licence PDF §5.1.1/§5.1.2 quotes (§3.2); CDS catalogue JSON `license` = cc-by and DOI 10.24381/1cf1ad76 (§3.1); GSOD readme Res. 40 quote (§4.2); ghcnh-source-list.pdf: source codes and policies listed in §4.2 (count 126 rows, 79 "Open Access"); timezonefinder DATA_LICENSE says ODbL; timezone-boundary-builder README "Licenses"; OSMF tile policy quotes.
3. **Honesty flags:** the doc marks as *unverified* (a) the exact page behind the CC0 quote (§4.1), (b) the second-hand NCEI Res. 40 notice (§4.2), (c) the White Box 2012 statement, (d) the ERA5 web page not read. Confirm none of these is stated as fact. If you can find the official current NCEI Res. 40 page or the CDS dataset page "Citation" text, report it.
4. **Every claim has a link and access date (2026-12-08)**; report any claim lacking one (line, claim).
5. **Verdicts:** each source has allowed / allowed with conditions / unclear (§1), and the unclear GHCNh case lists options (a), (b), (c) (§4.3).
6. **Letter template (§7) and decision table (§8)** exist; the table is the last numbered section before limits.
7. **PLAN discrepancy:** confirm PLAN.md §2.2 uses DOI 10.24381/cds.adbb2d47 while the time-series dataset record shows 10.24381/1cf1ad76.
8. Only `docs/DATA_LICENSING.md` and `docs/tasks/t_24ced613/` changed: `git diff --stat origin/main...HEAD`.

Report mismatches precisely in `docs/tasks/t_24ced613/TEST_REPORT.md`, push `git push origin HEAD:docs/t31-data-licensing`, confirm `gh pr view <n> --json headRefOid` equals local HEAD. Full test suite: not applicable (no code).
