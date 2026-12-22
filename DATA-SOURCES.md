# Where the data came from, and how to refresh it

Everything goes in `data/samples/` (not committed: large, third-party licensed). After downloading, edit the file names in
`scripts/build.sh`, run `./scripts/build.sh` (or, with Docker, rebuild the `tools` image so it has the edited script and run it:
see README), then `./scripts/test-all.sh`.
The build refuses to write a wrong map and says why, so a bad download shows up as an error, not a silently wrong page.
Licences and the required footer wording are in `ATTRIBUTION.md`.

Written 2026-11-15. Marked **(recorded)** = the address is exactly as used then; **(not recorded)** = the exact page was not
recorded, so the description below is how to find it again, not a verified link.

## What to refresh, and when

| Data | Changes | Why you would refresh |
|---|---|---|
| House prices (Land Registry) | monthly | the "median price" layer; `as_of` comes from the newest sale in the files |
| Postcode lookup (NSPL) | quarterly (Feb, May, Aug, Nov) | needed with new price data so new postcodes land in the right area |
| Local election results (Democracy Club) | after each May polling day | new results |
| General election results (Commons Library) | only after the next general election | new results |
| Boundary files (ONS) | only when boundaries change (new wards, new constituencies after a boundary review) | a new election with new areas will fail the build with "results with no shape" |

For just new prices: new `pp-*.csv` (and usually a newer NSPL), nothing else.

## The files used on 2026-11-14

### 1. House prices: HM Land Registry Price Paid Data
- Files: `data/samples/price-paid/pp-2025.csv`, `pp-2026.csv`. No header row, 16 columns.
- Downloaded from **(recorded)**:
  - https://price-paid-data.publicdata.landregistry.gov.uk/pp-2025.csv
  - https://price-paid-data.publicdata.landregistry.gov.uk/pp-2026.csv
- Refresh: download the same URLs again (the current-year file is updated monthly), e.g. `curl -fLO <url>` into
  `data/samples/price-paid/`. The calendar rolls over in January: add `pp-2027.csv` and name all the files needed to cover the
  last 12 months in `scripts/build.sh` (`--price-paid` takes several files).
- Check after download: the newest sale date in the file (the build prints `as of ...`). The newest month is always thin because
  sales are registered late; that is normal.
- Sizes then (they change with every monthly update, so these only identify the files used on 2026-11-14):
  - pp-2025 172,845,579 B, sha256 `efa08621a077079f59ac3de66cdb7688323310148c451dac0d0f1d72489f9749`
  - pp-2026 79,620,686 B, sha256 `568aa30f85cffad4582193d84d68d9491b97913c80c905e0d7b681ce32d04d71`
- Page about the data and licence: https://www.gov.uk/government/statistical-data-sets/price-paid-data-downloads

### 2. Postcode to area lookup: ONS National Statistics Postcode Lookup (NSPL)
- File: `data/samples/nspl-zip/NSPL_AUG_2026.zip` (185,109,467 B, sha256
  `f5d86a518d360cad67f0304f25574d3ce619f242d9ea6385a120abab7c15b15c`). Not extracted: the build reads the zip.
- Downloaded from **(recorded)**: https://www.arcgis.com/sharing/rest/content/items/9d8364ebae8b4439aa66cda440e54fc8/data
  (the August 2026 release's ArcGIS item). Its page: https://open-geography-portalx-ons.hub.arcgis.com/datasets/ons::national-statistics-postcode-lookup-august-2026
- Refresh: search "National Statistics Postcode Lookup" on the ONS Open Geography Portal
  (https://geoportal.statistics.gov.uk) and take the newest release (the page has a Download button; the item id changes each
  release, so the URL above is for August 2026 only). Put it in `data/samples/nspl-zip/` and update the name in `build.sh`.
- Check: the build reads the columns `pcds` (postcode), `doterm` (date terminated), `wd26cd` (ward), `pcon24cd` (constituency),
  `ced25cd` (county division), `east1m` and `north1m` (grid reference). A new release may rename the code columns (e.g. `wd27cd`):
  the build then stops with a message and `src/votemap/nspl.py` needs the new name.

### 3. Local election results (May 2026): Democracy Club
- File: `data/samples/dc-candidates-election_date_2026-05-07__election_id_local__field_group_results-candidacy-election__results_true-2026-11-14T13-50-12.csv`
- Source **(not recorded, exact page)**: Democracy Club's candidates data download, https://candidates.democracyclub.org.uk
  (the "data" / download area). The file name shows the filters used: election date 2026-05-07, election id `local`, and the
  field groups **Election, Candidacy and Results** ticked, with results only (`results_true`). Terms: https://candidates.democracyclub.org.uk/api/docs/terms/
- Refresh after a new polling day: use the same download page, set the new election date, `local` elections, tick Election,
  Candidacy and Results, results only. Check the new file has the columns `ballot_paper_id`, `gss`, `party_name`, `votes_cast`,
  `elected`, `post_label`. The page's "Local elections" selector and the build's `--local-election` argument expect one such file.

### 4. General election 2024 results: House of Commons Library
- File: `data/samples/candidate-level-results-general-election-04-07-2024.csv` (3,537,368 B, 4,515 rows, 650 seats).
- Downloaded from **(recorded)**: https://electionresults.parliament.uk/general-elections/6/candidacies.csv
- Refresh: only after the next general election. The `/general-elections/6/` part is that election's number: find the new one
  on https://electionresults.parliament.uk. The 650 seats must then match the new constituency boundary file; the build drops the 18 Northern Ireland ones, leaving the 632
  Great Britain seats on the map.

### 5. Boundaries: ONS Open Geography Portal (all four are GeoJSON, "BGC" = generalised clipped, British National Grid)
Source for all four **(not recorded, exact pages)**: https://geoportal.statistics.gov.uk (search by the name below, choose the
"BGC" version, Download, GeoJSON; the long number in each file name is added by the portal and changes per download).
- `Westminster_Parliamentary_Constituencies_July_2024_Boundaries_UK_BGC_*.geojson`: 650 constituencies (code `PCON24CD`).
- `WD_MAY_2026_UK_BGC_*.geojson`: wards, May 2026, UK-wide (code `WD26CD`).
- `CED_MAY_2026_EN_BGC_*.geojson`: county electoral divisions, England, May 2026 (code `CED26CD`).
- `Counties_and_Unitary_Authorities_December_2025_Boundaries_UK_BGC_*.geojson`: used to recover results that carry no code, and drawn as the white outlines behind the county divisions.
- Refresh: when the ONS publishes new ward / CED files for a new year, take the newest "BGC" versions and update the four
  names in `build.sh`. A new year's file may rename the code property (`WD27CD`...), which needs a small code change.

## After refreshing
1. `./scripts/build.sh` (about 2 minutes). Read what it prints: `as of`, how many seats and areas, and any listed problems.
2. `./scripts/test-all.sh`.
3. Copy or mount the new `site/data/` (with Docker: `data/site/data/`); the web container needs no restart.
4. Update `ATTRIBUTION.md` if a data year changed.
