# Owner guide — T31 Data-licensing review

**What changed:** one new document, `docs/DATA_LICENSING.md`: licence review of NASA POWER, ERA5, NOAA GHCNh, timezonefinder and OpenStreetMap. It is not legal advice. No code.

**Verdicts**
- NASA POWER: allowed with conditions (cite NASA POWER; no commercial restriction found).
- ERA5: allowed with conditions (CC-BY; notice "Contains modified Copernicus Climate Change Service information [Year]").
- GHCNh: US and open-access sources allowed. **Non-US sources marked WMO Resolution 40 (notably codes 220–223) are unclear**: the Res. 40 notice NCEI shows in the GSOD readme limits non-U.S. data ("the data or any derived product shall not be provided to other users or be used for the re-export of commercial services"; GSOD is a different product, and which notice NCEI applies to GHCNh is not established), while NCEI also publishes GHCNh as CC0. Code 342 ("Open Access?") and the 2026-onward codes 412/413 are unclear outside the US. Source 357 (CC-BY-NC) is excluded.
- timezonefinder (ODbL data) and OSM tiles: allowed with conditions (attribution; do not ship the database in a public image without review; OSM tile servers can cut off heavy use).

**The decision you must make:** pick option (a) allow all with notice, (b) US stations, plus non-US only when every value used is open-access/CC BY, rest reanalysis (recommended for launch), or (c) exclude restricted source codes per variable. Also decide whether to send the NCEI letter (template in §7), and whether to get legal review. The table is §8; your choice drives T32.

**How to check:** open `docs/DATA_LICENSING.md` on the PR; click the links in §2–§5; read §1 and §8.

**Limits:** the current official NCEI Res. 40 page and the CDS dataset web page could not be read directly; those points are marked unverified in the document.

Kanban card: t_24ced613
