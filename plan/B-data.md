# Epic B: cleaner labels

Goal: tag each catalogue value once, not in every running header or bibliography, so the model learns the right
places and runs get shorter.

Owns: `dataset/export`.

## Tasks

- [x] Tagging rule in `build.py:page_rows` / `bio.tags_for`: per field and catalogue value (`Location.target`), tag only
  the first match in page order whose box is outside the top and bottom 10% of the page (`y1 < 100` or `y0 > 900` in
  0-1000 coordinates are header/footer); every other match becomes `O`. Keep the title > author > date overlap order.
- [x] Add the tagging rule to the `input_version` hash so `build` writes new files beside the old ones.
- [x] Store the git commit in `exports.params` for new exports.
- [x] Tests: header copy becomes `O`, first body match kept, a value only in a header stays untagged, overlap order.
- [ ] On the data drive (`$IFAGE_DATA_DIR`, via `just` so `.env` is loaded): new SONAR export `s3` (same group split
  settings, seed 42) and build; rebuild DOAB `d1` files under the new `input_version` (new export name `d2`, same split
  settings, so `d1` stays). `s2` and its files stay untouched.
- [ ] Count, reading only label ids: tagged windows per document and share of all-`O` windows on `s3` train, against
  `s2` (5.1 tagged windows per document, 57.2% empty). Write the numbers to `JOURNAL.md`.
- [ ] Update `dataset/export/README.md` (tagging rule, `s3`).

## Done when

- `just export test` passes; `s3` and `d2` built with 0 failures; counts in the journal.
