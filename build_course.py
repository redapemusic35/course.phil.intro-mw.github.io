#!/usr/bin/env python3
"""Build the generated parts of a course site from courses/<slug>.yml.

Writes:
  _quarto-<slug>.yml   Quarto profile: title, render list, output dir, sidebar, and the
                       course facts as `course:` metadata ({{< meta course.code >}} etc.)
  _post_render_<slug>.py   for courses not at the top of the site: makes /<slug>/ open the
                       course's own home page
  <folder>/weeks/weekNN/page.qmd and slides.qmd   ONLY if missing (never overwrites)

Courses with `layout: topics` (the default for new courses) are organized by topic instead:
  <folder>/topics/topicNN/notes.qmd   one notes page per topic, ONLY if missing
  <folder>/deck/slides.qmd            the whole course's slides in one file, ONLY if missing
  <folder>/deck/_metadata.yml         GENERATED: makes the deck a slideshow (theme, footer...)
The sidebar then shows "Course slides" (the deck) and one entry per topic.

On GitHub (or with --apply-settings) it also sets each week's page title, slide title,
slide subtitle and slide footer from the course file, and drops old date-meta lines, so
titles are managed in one place (the course file / the Hub) whatever the notes say.
Locally, without the flag, your files are left exactly as they are.

Usage:
  python3 build_course.py intro-2026
  python3 build_course.py logic-2027 --new --from intro-2026   # start a new course
  python3 build_course.py --list                               # all courses, root first
  python3 build_course.py intro-2026 --apply-settings          # preview titles locally
"""
import argparse
import os
import pathlib
import re
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent
COURSES = ROOT / "courses"
TEMPLATES = ROOT / "templates"


def load(slug):
    path = COURSES / f"{slug}.yml"
    if not path.exists():
        sys.exit(f"No course file at {path}")
    return yaml.safe_load(path.read_text())


def week_folder(week):
    return week.get("folder") or f"week{week['n']:02d}"


def topic_folder(topic):
    return topic.get("folder") or f"topic{int(topic['n']):02d}"


def is_topics(cfg):
    return cfg["course"].get("layout") == "topics"


def course_line(c):
    return f"{c['code']} -- {c['title']}" if c.get("code") else c["title"]


def sidebar(cfg):
    c = cfg["course"]
    base = c["folder"]
    contents = [
        {"href": p["href"].lstrip("/") if p["href"].startswith("/") else f"{base}/{p['href']}", "text": p["text"]}
        for p in cfg.get("extra_pages", [])
    ]
    if is_topics(cfg):
        contents.append({"href": f"{base}/deck/slides.qmd", "text": "📽️ Course slides"})
        topics = [
            {"href": f"{base}/topics/{topic_folder(t)}/notes.qmd", "text": f"{int(t['n']):02d}. {t['title']}"}
            for t in cfg.get("topics", []) if not t.get("hidden")
        ]
        contents.append({"section": f"📚 {c['title']}", "contents": topics})
        return {"style": "docked", "contents": contents}
    weeks = []
    for w in cfg["weeks"]:
        if w.get("hidden"):
            continue
        wf = f"{base}/weeks/{week_folder(w)}"
        children = [{"href": f"{wf}/page.qmd", "text": "👨‍🏫 Lecture Material"}]
        if w.get("summary"):
            children.append({"href": f"{wf}/summary.qmd", "text": "💻 Notes and Summary"})
        weeks.append({"href": f"{wf}/page.qmd", "text": f"Week {w['n']:02d}", "contents": children})
    contents.append({"section": f"🗓️ {c['title']}", "contents": weeks})
    return {"style": "docked", "contents": contents}


def site_url():
    """The site's web address, from CNAME (e.g. https://courses.mihlab.org/)."""
    cname = ROOT / "CNAME"
    host = cname.read_text().strip() if cname.exists() else "redapemusic35.github.io/course.phil.intro-mw.github.io"
    return f"https://{host}/"


def course_menu(current):
    """The top-bar Courses menu: every course on the site, newest term first."""
    items = []
    for f in COURSES.glob("*.yml"):
        c = yaml.safe_load(f.read_text())["course"]
        if c.get("hidden"):
            continue
        href = site_url() + ("" if c.get("root") else f"{c['slug']}/")
        text = f"{c['title']} ({c['term']})" if c.get("term") else c["title"]
        if c["slug"] == current:
            text = "✓ " + text
        items.append((str(c["slug"]), {"text": text, "href": href}))
    def order(item):
        slug = item[0]
        year = max((int(y) for y in re.findall(r"\d{4}", slug)), default=0)
        return (-year, item[1]["text"])
    return [i for _, i in sorted(items, key=order)]


def write_profile(cfg):
    c = cfg["course"]
    project = {
        "title": f"{c['title']}, {c['term']}",
        # root: true publishes at the top of the site (keeps existing links working);
        # every other course gets its own folder, with its own home page.
        "render": (["index.qmd"] if c.get("root") else []) + [f"{c['folder']}/**/*.qmd"],
        "output-dir": "_output" if c.get("root") else f"_output/{c['slug']}",
    }
    if c.get("root") and (ROOT / "CNAME").exists():
        project["resources"] = ["CNAME"]  # the site's own address (courses.mihlab.org) for GitHub Pages
    if not c.get("root"):
        script = ROOT / f"_post_render_{c['slug']}.py"
        script.write_text(
            "# GENERATED by build_course.py -- makes /<slug>/ open this course's home page.\n"
            "import os, pathlib\n"
            "out = pathlib.Path(os.environ.get('QUARTO_PROJECT_OUTPUT_DIR', '.'))\n"
            f"target = '{c['folder']}/index.html'\n"
            "(out / 'index.html').write_text(\n"
            "    f'<!DOCTYPE html><meta charset=\"utf-8\"><meta http-equiv=\"refresh\" content=\"0; url={target}\">'\n"
            "    f'<link rel=\"canonical\" href=\"{target}\"><a href=\"{target}\">Go to the course</a>')\n")
        project["post-render"] = [script.name]
    website = {"title": c["term"], "sidebar": sidebar(cfg)}
    menu = course_menu(c["slug"])
    if len(menu) > 1:
        website["navbar"] = {"left": [{"text": "📚 Courses", "menu": menu}]}
        # links to the other courses are part of this site: same tab, no "external link" icon
        host = re.escape(site_url().split("//", 1)[1].split("/", 1)[0])
        profile_format = {"html": {"link-external-filter": rf"^(?:http:|https:)\/\/(?:{host}|localhost)"}}
    else:
        profile_format = None
    profile = {
        "project": project,
        "website": website,
        **({"format": profile_format} if profile_format else {}),
        "course": c,  # available on every page as {{< meta course.* >}}
    }
    out = ROOT / f"_quarto-{c['slug']}.yml"
    header = f"# GENERATED by build_course.py from courses/{c['slug']}.yml -- do not edit by hand.\n"
    out.write_text(header + yaml.safe_dump(profile, sort_keys=False, allow_unicode=True))
    print(f"wrote {out.name}")


DECK_SETTINGS_HEADER = "# GENERATED by build_course.py from the course file -- do not edit by hand.\n"


def write_deck_settings(cfg):
    """Settings for every file in <folder>/deck/: render it as one reveal.js slideshow.

    slide-level 0 means only --- starts a new slide, as in Obsidian (headings stay inside
    their slide)."""
    c = cfg["course"]
    d = ROOT / c["folder"] / "deck"
    d.mkdir(parents=True, exist_ok=True)
    line = course_line(c)
    meta = {
        "title": c["title"],
        "subtitle": f"{line} · {c['term']}" if c.get("term") else line,
        "author": "Prof. [Reynolds](#)",
        "institute": c.get("institution", ""),
        "from": "markdown+emoji",
        "format": {"revealjs": {
            "theme": slide_theme(c, d),
            "slide-level": 0,
            "slide-number": True,
            "incremental": False,
            "auto-play-media": True,
            "preview-links": "auto",
            "logo": "/figures/icons/course_favicon.png",
            "css": "/css/styles_slides.css",
            "footer": line,
            "hash-type": "number",
            "menu": {"numbers": True},
        }},
    }
    (d / "_metadata.yml").write_text(DECK_SETTINGS_HEADER + yaml.safe_dump(meta, sort_keys=False, allow_unicode=True))


def slide_theme(c, deck_dir):
    """The course's slide theme. A built-in name (moon, dark...) is used as is; a path that starts
    with / (e.g. /css/mihlab-slides.scss) means "from the top of this repo" and is rewritten relative
    to the deck, because Quarto reads theme files relative to the document."""
    theme = c.get("slide_theme") or "/css/mihlab-slides.scss"
    if isinstance(theme, str) and theme.startswith("/"):
        return os.path.relpath(ROOT / theme.lstrip("/"), deck_dir).replace(os.sep, "/")
    return theme


def write_missing_topics(cfg):
    c = cfg["course"]
    notes_t = (TEMPLATES / "notes.qmd").read_text()
    home = ROOT / c["folder"] / "index.qmd"
    if not home.exists():
        home.write_text((TEMPLATES / "home.qmd").read_text())
        print(f"created {home.relative_to(ROOT)}")
    deck = ROOT / c["folder"] / "deck" / "slides.qmd"
    if not deck.exists():
        deck.write_text((TEMPLATES / "deck.qmd").read_text().replace("{{TITLE}}", c["title"]))
        print(f"created {deck.relative_to(ROOT)}")
    for t in cfg.get("topics", []):
        f = ROOT / c["folder"] / "topics" / topic_folder(t) / "notes.qmd"
        if f.exists():
            continue
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(notes_t.replace("{{N}}", f"{int(t['n']):02d}").replace("{{TITLE}}", t["title"]))
        print(f"created {f.relative_to(ROOT)}")


def write_missing_weeks(cfg):
    c = cfg["course"]
    page_t = (TEMPLATES / "page.qmd").read_text()
    slides_t = (TEMPLATES / "slides.qmd").read_text()
    for w in cfg["weeks"]:
        d = ROOT / c["folder"] / "weeks" / week_folder(w)
        fill = {"N": f"{w['n']:02d}", "TITLE": w["title"]}
        for name, tmpl in (("page.qmd", page_t), ("slides.qmd", slides_t)):
            f = d / name
            if f.exists():
                continue  # never touch existing content
            d.mkdir(parents=True, exist_ok=True)
            text = tmpl
            for k, v in fill.items():
                text = text.replace("{{" + k + "}}", v)
            f.write_text(text)
            print(f"created {f.relative_to(ROOT)}")


PLACEHOLDER = re.compile(r"^\s*(Week \d+ topic)?\s*$", re.I)


def _front_matter(text):
    m = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(\r?\n|$)", text, re.S)
    if not m:
        return None, text
    try:
        data = yaml.safe_load(m.group(1))
    except yaml.YAMLError:
        return None, text
    return (data if isinstance(data, dict) else None), text[m.end():]


def _write_front_matter(path, data, body):
    head = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=10_000)
    path.write_text("---\n" + head + "---\n" + body, encoding="utf-8")


def apply_settings(cfg):
    """Set titles, slide subtitles and footers from the course file; drop date-meta."""
    c = cfg["course"]
    line = course_line(c)
    changed = 0
    if is_topics(cfg):
        for t in cfg.get("topics", []):
            f = ROOT / c["folder"] / "topics" / topic_folder(t) / "notes.qmd"
            if not f.exists():
                continue
            data, body = _front_matter(f.read_text(encoding="utf-8"))
            if data is None:
                data, body = {}, f.read_text(encoding="utf-8")
            data.pop("date-meta", None)
            data["title"] = f"📚 {int(t['n']):02d}. {str(t['title']).strip()}"
            _write_front_matter(f, data, body)
            changed += 1
        deck = ROOT / c["folder"] / "deck" / "slides.qmd"
        if deck.exists():
            data, body = _front_matter(deck.read_text(encoding="utf-8"))
            if data is not None:
                # the deck takes its title, subtitle and format from deck/_metadata.yml
                for k in ("title", "subtitle", "footer", "format", "date-meta"):
                    data.pop(k, None)
                _write_front_matter(deck, data, body)
                changed += 1
        print(f"applied course settings to {changed} files")
        return
    for w in cfg["weeks"]:
        d = ROOT / c["folder"] / "weeks" / week_folder(w)
        n = f"{int(w['n']):02d}"
        topic = "" if PLACEHOLDER.match(str(w.get("title") or "")) else str(w["title"]).strip()
        for name in ("page.qmd", "slides.qmd", "summary.qmd"):
            f = d / name
            if not f.exists():
                continue
            data, body = _front_matter(f.read_text(encoding="utf-8"))
            if data is None:
                print(f"  left as is (no readable settings block): {f.relative_to(ROOT)}")
                continue
            data.pop("date-meta", None)
            if name == "page.qmd":
                data["title"] = f"🗓️ Week {n} - {topic}" if topic else f"🗓️ Week {n}"
            elif name == "slides.qmd":
                data["title"] = (f"<font style='font-size:1em;'>🗓️ Week {n}<br/> {topic}</font>" if topic
                                 else f"<font style='font-size:1em;'>🗓️ Week {n}</font>")
                data["subtitle"] = line
                fmt = data.get("format")
                if isinstance(fmt, dict) and isinstance(fmt.get("revealjs"), dict):
                    fmt["revealjs"]["footer"] = line
            _write_front_matter(f, data, body)
            changed += 1
    print(f"applied course settings to {changed} files")


def new_course(slug, source):
    cfg = load(source)
    cfg["course"]["slug"] = slug
    cfg["course"]["folder"] = slug.replace("-", "_")
    cfg["course"].pop("root", None)  # only one course can sit at the top of the site
    if not is_topics(cfg):
        # new courses are organized by topic, with one slide deck; the old weeks become topics
        cfg["course"]["layout"] = "topics"
        cfg["topics"] = [{"n": w["n"], "title": w["title"]} for w in cfg.get("weeks", [])]
    cfg.pop("weeks", None)
    (COURSES / f"{slug}.yml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    print(f"created courses/{slug}.yml -- edit it, then run: python3 build_course.py {slug}")


def list_courses():
    """Print course slugs, the root course first (it must be rendered before the others)."""
    slugs = []
    for f in sorted(COURSES.glob("*.yml")):
        c = yaml.safe_load(f.read_text())["course"]
        slugs.append((0 if c.get("root") else 1, f.stem))
    print(" ".join(s for _, s in sorted(slugs)))


def main():
    if sys.argv[1:] == ["--list"]:
        list_courses()
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--new", action="store_true", help="create courses/<slug>.yml from --from")
    ap.add_argument("--from", dest="source")
    ap.add_argument("--apply-settings", action="store_true",
                    help="set week/topic titles, slide subtitles and footers from the course file (automatic on GitHub)")
    a = ap.parse_args()
    if a.new:
        new_course(a.slug, a.source or sys.exit("--new needs --from <existing-slug>"))
        return
    cfg = load(a.slug)
    write_profile(cfg)
    if is_topics(cfg):
        write_deck_settings(cfg)
        write_missing_topics(cfg)
    else:
        write_missing_weeks(cfg)
    if a.apply_settings or os.environ.get("GITHUB_ACTIONS") == "true":
        apply_settings(cfg)


if __name__ == "__main__":
    main()
