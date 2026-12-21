# Slides

Rules for editing or adding slides in the jury deck (22 December 2026). This file holds rules only, not slide
content: the slides themselves live in `index.html`. Do not list or describe slides here.

The IFAGE jury grades the approach: goal and problem, dataset, challenges, metrics, method and code (see
[EVALUATION.md](../EVALUATION.md)). Every slide should serve one of these, and the talk lasts about 10 minutes.

## Format

- `index.html` is a standalone [reveal.js](https://revealjs.com) 5.1 deck. Keep it a single file the user can adapt
  by hand. reveal.js 5.1.0 (with the notes plugin and the white theme's fonts) and mermaid 10.9.1 are copied in
  `assets/vendor/`, so the deck works offline and on GitHub Pages without a CDN; never link a CDN again.
- `.github/workflows/slides-pages.yml` publishes `index.html` and `assets/` to GitHub Pages on every push to `main`,
  so the deck must keep working on its own with paths relative to `slides/`.
- `just serve` shows it at `/slides`. The portal sends it with `no-cache` and copies the deck's hash into the page URL,
  so a refresh shows the latest edit on the same slide.
- Figures live in `assets/` as static SVG. Regenerate them with `uv run --no-project python slides/figures.py` from the
  repo root (reads `dataset/sonar.ch/sonar.db` read-only). Its tests run with `cd slides && uvx pytest test_figures.py`.
- Demo clips live in `assets/` as silent MP4: recorded with Playwright on the model page of `just serve` (1280×720,
  page zoom 1.25, model cards hidden, split list hidden or filtered to the shown document before it appears, so no other
  title is ever on screen), sped up 3× with ffmpeg, last frame held 2 s. They play once with
  `controls` (pause, restart), never `loop`.

## Structure

- Every slide is `<section id="slug">`. The id is the `<h2>` in lowercase ASCII, words joined by `-`, at most six
  words (`<section id="split-par-groupes">`), and unique. reveal.js then puts `#/split-par-groupes` in the URL, so a
  refresh stays on the slide when others are added or removed. Keep an id when you reword a title, so links keep working.
- Two levels: the main talk (about 13 minutes) is the top-level horizontal slides. Optional detail goes in children:
  a plain `<section>` (no id) wraps the parent slide and its children, shown below it (down arrow). Never nest deeper.
  One slide per idea; put detail in the speaker notes (`<aside class="notes">`, `S` in reveal.js), a child, or cut it.
  A `<pre>` inside a slide must not be re-indented when slides are wrapped.
- Each slide has a kicker (`<p class="kicker">N · Section</p>`) and a short `<h2>`. When a section is added or moved,
  renumber the kickers after it. A series of slides shows its position in the kicker (`· 2/7`); update every count when
  one is added.
- The footer bar (one clickable dash per top-level slide, grouped by chapter with a wider gap between chapters, the
  current slide highlighted) and the slide count are built from the kicker numbers. Children share their parent's dash
  and show as `N.v` in the count, with `↓` while more children follow. Keep the same number and name for every slide
  of a chapter, children included. A slide without a numbered kicker (the title) hides the footer.

## Language and content

- Every slide text and note is in French. Use French typography: a space before `:`, `;`, `?` and `%`, guillemets
  `« »`, and `&nbsp;` between a number and its unit (`76&nbsp;Go`). Prefer plain French words ("mentions d'édition", not
  "impressum"). Keep the course term "epoch" (plural "epochs"), never "époque".
- Numbers come from [JOURNAL.md](../JOURNAL.md), the code or counts on the source DBs. Check each claim against the code
  before writing it, and say on the slide when it only holds in part.
- Never put document text, titles or names on a slide or in its notes, not even a fragment. Examples are invented and
  marked "Valeurs illustratives". Numbers not known yet are marked "à compléter". One exception: the demo slides may
  show DOAB books or SONAR documents under CC BY or CC BY-SA, each credited on the slide with title, authors or editors,
  publisher or institution, year and licence.

## Layout

- Links to other sites take `target="_blank" rel="noopener"`: the portal shows the deck in an iframe, and sites such as
  GitHub and Hugging Face refuse to load inside one.
- Classes: `.box` (`.good` green, `.bad` red), `.cols` (2 columns; add `.even` for equal widths and heights),
  `.cols3` (3 columns, or 4 with `style="grid-template-columns: repeat(4, 1fr)"`), `.group` (full-width box below the
  columns), `.legend`, `.small`, `.muted`, `.stat`.
- Diagrams are [Mermaid](https://mermaid.js.org) text in `<pre class="mermaid">`, rendered once fonts are loaded and
  before reveal.js starts.
  - Write `&amp;` for `&`.
  - `direction` inside a linked subgraph is ignored, so a list inside a diagram is one node with `<br/>` lines,
    aligned with `<code>` and `&nbsp;` padding.
  - A subgraph with `style X fill:transparent,stroke:#000000` draws a plain frame around a group of nodes.
  - Colours: `classDef new` (green) for our additions, `classDef black` for the pretrained model as a black box,
    `classDef future` (dashed grey) for future work.

## Workflow

1. Edit `index.html`, and these rules when a convention changes.
2. Render each changed slide at 1280×720 with Playwright (uvx, local Chromium in `~/.cache/ms-playwright`, open
   `/slides/deck/#/<id>`). Look at the screenshot and fix overflow, clipped labels, overlap with the navigation arrows
   and console errors.
3. Commit each change on its own with a short message (`Slides: ...`). Do not push.
