# MapLibre GL JS 6.15.0 (vendored, not installed)

- **What:** MapLibre GL JS, BSD-3-Clause, https://maplibre.org/ (licence text in `LICENSE.txt`).
- **Version:** 6.15.0, published to npm on 2026-10-18. Chosen because it was 27 days old when fetched (2026-11-14);
  the newest release then (6.18.0) was 3 days old and was deliberately not used.
- **How it was obtained:** `npm view maplibre-gl@6.15.0` for the registry's metadata, then the tarball
  `https://registry.npmjs.org/maplibre-gl/-/maplibre-gl-6.15.0.tgz` was downloaded with curl into an empty folder
  (nothing was installed, no scripts were run). The four files here were copied out of the tarball in memory.
- **Verification (2026-11-14):**
  - tarball sha512 `kxFetbvUHDOVaAP1CYb226Mdk2QhzIPddqM0xJTFD35wu78Mpd6NM7+H68ALjc6Oa0kAOX5EAdMKyvD2u3qfcg==` equals the
    registry's `dist.integrity`; sha1 `58e9c7d4eb37baad6e78a1a689930ce2c50d26b7` equals `dist.shasum`.
  - the tarball has no absolute paths, `..` paths, links or device files.
  - the sha256 of each file below equals the value jsDelivr lists for `maplibre-gl@6.15.0`.
    jsDelivr mirrors npm, so this catches corruption or substitution in transit, NOT a compromised upstream release.
  - the bundles contain no analytics or tracking hosts (only licence, documentation and XML-namespace links); no `eval(` in the
    main bundle; the single `globalThis.eval` in the worker is the optional external-plugin loader, which this site never uses.
- **Files (sha256):**
  - `maplibre-gl.mjs` `41198b23679a7d8892183408bbef2eabdc74745beb90261f6be0f660b7aeb2fd`
  - `maplibre-gl-worker.mjs` `1c69066368331aae63967ed24a9affcf962cf55fcc6d8f532a8b040f736dbcfa`
  - `maplibre-gl.css` `a90798a1953017790e590f7e1bd35ff103a8a4263972cb47290b78adf86f8c20`
  - `LICENSE.txt` `ee5fc05a0677eaf69601d2c7db0d9ecd6cc27c3abc1d0733bc9ed34707cf8ef2`
- `tests/test_vendor.py` pins these hashes and fails if any file changes or an unverified file appears in this folder.
- **Provenance (not yet checked for 6.15.0):** the hashes above catch corruption or substitution in transit, not a compromised
  upstream release. npm also publishes **provenance** for this package: on 2026-12-20 the registry listed a SLSA record for 6.15.0
  (`dist.attestations` at `https://registry.npmjs.org/maplibre-gl/6.15.0`; its attestations at
  `https://registry.npmjs.org/-/npm/v1/attestations/maplibre-gl@6.15.0`) saying it was built by the `release.yml` workflow of the
  `maplibre/maplibre-gl-js` repository on `refs/heads/main`. That record was READ, not cryptographically verified.
- **To upgrade:** repeat the whole check on a release at least ~3 weeks old, update the folder name, the hashes in
  `tests/test_vendor.py` and this file together. Add the provenance check: read `dist.attestations` for the new version and check
  the repository and workflow it names are still the project's own; then verify the signatures properly, in an empty throwaway
  folder outside this repository (`npm install --ignore-scripts maplibre-gl@<version>` followed by `npm audit signatures`, which
  checks the registry's signatures and any provenance attestations; not run for this project yet). If a release has no provenance
  where the previous one had, stop and find out why before using it.
- The package's long dependency list is for BUILDING MapLibre; the `dist` files are self-contained bundles, so none of those
  dependencies are installed or needed.
