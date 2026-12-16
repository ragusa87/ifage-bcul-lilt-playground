# Epic D: experiments

Goal: a few comparable runs that show what each knob does.

Runs on the Infomaniak GPU, started by the user, after B and C.

## Tasks

- [x] `baseline` on `s3`: stage 1 settings, 3 epochs, 20% of empty windows kept.
- [ ] Two or three `fast` variants (subset, 1 epoch, about 20-30 min each), one knob changed each: head first then
  unfreeze, learning rate, empty-window ratio.
- [ ] Evaluate each on SONAR test and DOAB `d2`; evaluate `stage1` on `s2` test and DOAB for comparison; run the regex
  year baseline on the same sets.
- [ ] Follow-ups (`just training followups` on the VM): `doab-ft` / `doab-scratch` with 50, 100, 200 DOAB train
  documents (data efficiency of transfer), `fast` with seeds 7 and 123 (noise level), `fast` with 1,000 and 6,000
  train documents (SONAR train size).
- [ ] `just training experiments`, plots for the slides, journal entry.

## Done when

- EXPERIMENTS.md has every run with what changed and why; numbers are in the journal and the slides.
