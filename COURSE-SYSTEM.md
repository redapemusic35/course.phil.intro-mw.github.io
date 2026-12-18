# Running courses from this repo

The design (theme, CSS, logos, fonts) lives in `_quarto.yml`, `css/` and `figures/` and is
shared by every course. Everything specific to one course lives in one file: `courses/<slug>.yml`.

## Weekly update

1. Edit the week's line in `courses/intro-2026.yml` (title, `summary: true`, `hidden: true`).
2. Write the content in `2026_intro/weeks/weekNN/page.qmd` and `slides.qmd`.
3. `python3 build_course.py intro-2026` (rebuilds the sidebar, creates any missing week folders).
4. `quarto preview --profile intro-2026` to check, then commit and push. GitHub publishes it.

You never edit the sidebar by hand. `_quarto-intro-2026.yml` is generated: don't edit it.

## Adding a week

Add a line to `weeks:` and run step 3. The folder, `page.qmd` and `slides.qmd` appear,
pre-filled with the right week number, title, course code and Canvas link.
Existing files are never overwritten.

## Courses organized by topic (new courses)

A course file with `layout: topics` lists `topics:` instead of `weeks:`. The sidebar then shows
**📽️ Course slides** (one slideshow for the whole course) and one notes page per topic.

- Topic notes: in the vault, `Course site <folder>/topicNN notes.md` -> `<folder>/topics/topicNN/notes.qmd`.
- The deck: one vault note, named by `deck:` in vault-sync.yml -> `<folder>/deck/slides.qmd`.
  Only `---` starts a new slide (headings stay inside their slide), as in Obsidian.
- `<folder>/deck/_metadata.yml` is generated from the course file (title, theme, footer): don't edit it.
- New courses (`--new`, or "New term from this course" in the Hub) are organized by topic;
  the old course's weeks become its topics.

## Starting another course

    python3 build_course.py logic-2027 --new --from intro-2026

Edit `courses/logic-2027.yml` (code, title, term, Canvas link, week titles), then
`python3 build_course.py logic-2027`. It publishes at `.../logic-2027/`.
Intro has `root: true`, so it stays at the top of the site; only one course can.

## Course facts inside any page

    {{< meta course.code >}}  {{< meta course.term >}}  {{< meta course.lms >}}
    {{< meta course.meets >}}  {{< meta course.email >}}

Change them once in the course file and every page and slide deck follows.
