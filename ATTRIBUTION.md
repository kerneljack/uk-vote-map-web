# Required attributions

The page footer must show the statements below whenever the data is used (`tests/test_site.py` checks the page against this
file). The licence terms were read on 2026-11-14; re-check them when a dataset is refreshed.

## ONS boundaries and the postcode lookup (NSPL)

From the ONS licence pages (https://www.ons.gov.uk/methodology/geography/licences) and the Open Government Licence v3.0.
Replace `[year]` with the year given in the release notes of the downloaded file. The footer links the licence text:
https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/

- Contains OS data © Crown copyright and database right [year]
- Contains Royal Mail data © Royal Mail copyright and database right [year]
- Source: Office for National Statistics licensed under the Open Government Licence v.3.0

The NSPL user guide (inside the August 2026 zip) puts postcode products under the Open Government Licence and requires these
three lines "whenever the owners' data is used" (OS, Royal Mail, ONS). Northern Ireland (BT) data is excluded from re-use and
needs a separate Land and Property Services licence for commercial use: this project never uses BT postcodes (test-enforced:
none reach the output). It also leaves Northern Ireland's boundaries and results out of the map (test-enforced: no code starting
with N reaches any data file), because the same ONS page excludes "Northern Ireland data" from its free re-use permission and it is
not clear whether that covers the boundary shapes.

Not required for the datasets used here (the ONS page applies it to UPRN products only): "Contains GeoPlace data © Local
Government Information House Limited copyright and database right [year]". If UPRN data is ever added, it becomes mandatory.

## Democracy Club (local election results)

Licence: CC BY 4.0 (https://candidates.democracyclub.org.uk/api/docs/terms/). Required: credit "Democracy Club" on the same page
as the data, with a link to https://democracyclub.org.uk (the footer also links the licence:
https://creativecommons.org/licenses/by/4.0/). Excluded from the licence: party logos (Electoral Commission) and candidate
photos. Do not show either. CC BY 4.0 also requires saying the data was changed: the footer says votes are totalled by party
for each ward or division and some party names are shortened (`src/votemap/local_results.py`); keep that sentence true if the
build changes the data in another way.

## House of Commons Library (2024 general election results)

Licence: the Open Parliament Licence v3.0 (not the OGL; text at https://spdx.org/licenses/OPL-UK-3.0.html, which the footer links
to). Required: "Contains Parliamentary information licensed under the Open Parliament
Licence v3.0." with a link to the licence where possible. Not covered by the licence: personal data in the information (so do not
publish candidate names that are not needed), third-party rights, the Royal Arms and Crowned Portcullis (do not use them). No
implied official status or endorsement. The source site says "(c) House of Commons 2026" and offers candidate-level data at
https://electionresults.parliament.uk/general-elections/6/candidacies.csv

## HM Land Registry (Price Paid Data)

Licence: Open Government Licence v3.0 (https://www.gov.uk/government/statistical-data-sets/price-paid-data-downloads). Required
wording: "Contains HM Land Registry data © Crown copyright and database right 2021. This data is licensed under the Open
Government Licence v3.0." (the year in the statement is as the page gives it). The footer links the licence text:
https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/

The file also contains Royal Mail and OS address data (the "Address Data" fields: Postcode, PAON, SAON, Street, Locality, Town,
District, County). The page says Royal Mail and OS permit its use "for personal and/or non-commercial use" or "to display for the
purpose of providing residential property price information services"; any other use means contacting Royal Mail. The postcode
counts as Address Data: the build uses it to place each sale in an area. The code is MIT-licensed and the data is not part of it:
check these terms before deploying the map anywhere public. The map publishes only area medians and counts, never an address.
