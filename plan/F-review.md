# Epic F: hand-checked labels

Goal: measure how often the catalogue labels are wrong and score the models against what the PDF prints, on a small
set of documents checked by hand.

Started 2026-12-16, after the gap analysis (priority 6). The tool is done; the rest is review work and scoring.

## Tasks

- [x] `review_labels` table and `dataset/dashboard/review.py`.
- [x] Review section in the portal (`/data/review`): pick source, export and split, filter, edit beside the embedded PDF.
- [x] `just db-pull` refuses to drop unpushed reviews.
- [x] `just training eval --reviewed`, `baseline --reviewed`, `label-noise`; own section in `EXPERIMENTS.md`.
- [ ] Review 50-100 SONAR `s3` test documents, French and English, born-digital and scanned; if time allows 20-30
  DOAB `d2` documents.
- [ ] `just db-push sonar`, then `just training db-local sonar` (or `data-pull` on the GPU).
- [ ] `label-noise` on the reviewed set; `eval --reviewed` for `baseline` (and `stage1` on DOAB if reviewed there).
- [ ] Journal entry with the counts and rates only, slide with the label noise.

## Done when

- The journal and the slides give the catalogue label noise per field and the model accuracy on hand-checked labels.
