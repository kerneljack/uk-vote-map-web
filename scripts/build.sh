#!/usr/bin/env bash
# Build the map data (site/data/*.geojson) from the downloaded sources in data/samples/.
# Run from anywhere: ./scripts/build.sh
# Exit codes: 0 built; 1 the data would make a wrong map (the reasons are printed, nothing is written);
#             2 an input is missing or unusable (nothing is written).
# To refresh next month: download the new files into data/samples/, update the names below, run again.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
S="$ROOT/data/samples"

cd "$ROOT"
PYTHONPATH="$ROOT/src" exec python3 -m votemap.cli \
  --price-paid "$S/price-paid/pp-2025.csv" "$S/price-paid/pp-2026.csv" \
  --nspl "$S/nspl-zip/NSPL_AUG_2026.zip" \
  --general-election "$S/candidate-level-results-general-election-04-07-2024.csv" \
  --local-election "$S/dc-candidates-election_date_2026-05-07__election_id_local__field_group_results-candidacy-election__results_true-2026-11-14T13-50-12.csv" \
  --constituencies "$S/Westminster_Parliamentary_Constituencies_July_2024_Boundaries_UK_BGC_4696363498501484599.geojson" \
  --wards "$S/WD_MAY_2026_UK_BGC_-6729380219658751476.geojson" \
  --divisions "$S/CED_MAY_2026_EN_BGC_6788475095189326009.geojson" \
  --counties "$S/Counties_and_Unitary_Authorities_December_2025_Boundaries_UK_BGC_-5508202910803968993.geojson" \
  --out "$ROOT/site/data" \
  "$@"
