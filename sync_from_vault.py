#!/usr/bin/env python3
"""Copy course pages from the Obsidian vault into this repository.

The vault is where course pages are written. Each course keeps its site pages in folders
named "Course site <repo folder>" (for example 01-Schedule/Course site 2026_intro), one note
per file, named "<week folder> <file>.md":

    week09 page.md                    ->  2026_intro/weeks/week09/page.qmd
    topic04 notes.md                  ->  2027_intro/topics/topic04/notes.qmd
    week08-predicates slides.md       ->  2026_logic/weeks/week08-predicates/slides.qmd
    course site home page.md          ->  2026_intro/index.qmd
    rubric.md                         ->  2026_intro/weeks/rubric.qmd   (unless vault-sync.yml says otherwise)

A course organized by topic also names its one slide-deck note in vault-sync.yml (deck:);
it becomes <folder>/deck/slides.qmd, the "Course slides" link.

Obsidian-only syntax ([[links]], ![[images]], > [!note] callouts, ==highlights==, %%comments%%,
and Slides Extended speaker notes written as a "note:" line) is converted for Quarto on the way.
Images a page uses that are only in the vault are copied next to the page. Slide breaks (---) get blank lines around them, so Quarto
never mistakes a break for a settings block, and old date-meta lines are dropped.
The repository copy is replaced: edit in the vault, not here.

Usage:
    python sync_from_vault.py                 # dry run: lists what would change, writes nothing
    python sync_from_vault.py --write         # copy the changed pages into the repository
    python sync_from_vault.py intro-2026      # only one course (any command)
    python sync_from_vault.py --diff week09   # show the line-by-line changes for matching files

Settings, including where the vault is, live in vault-sync.yml.
"""
import argparse
import difflib
import fnmatch
import os
import pathlib
import re
import shutil
import sys
import urllib.parse

import yaml

ROOT = pathlib.Path(__file__).resolve().parent

# ---------- Obsidian -> Quarto ----------

CALLOUTS = {
    "note": "note", "info": "note", "abstract": "note", "summary": "note", "quote": "note", "example": "note",
    "todo": "note", "question": "note", "faq": "note", "help": "note", "tip": "tip", "hint": "tip",
    "success": "tip", "check": "tip", "done": "tip", "important": "important", "warning": "warning",
    "attention": "warning", "caution": "caution", "danger": "caution", "error": "caution", "failure": "caution",
    "bug": "caution",
}
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".jfif", ".avif")


def _embed(m):
    target, _, opt = m.group(1).partition("|")
    target = target.strip()
    if target.lower().endswith(IMAGE_EXT):
        size = f"{{width={opt.strip()}}}" if opt.strip().isdigit() else ""
        return f"![]({target.replace(' ', '%20')}){size}"
    return f"*{target}*"


def _wikilink(m):
    target, _, alias = m.group(1).partition("|")
    return (alias or target.split("#")[0]).strip()


def _callouts(text):
    out, lines, i = [], text.split("\n"), 0
    head = re.compile(r"^>\s*\[!(\w+)\]([+-]?)\s*(.*)$")
    while i < len(lines):
        m = head.match(lines[i])
        if not m:
            out.append(lines[i]); i += 1; continue
        attrs = f".callout-{CALLOUTS.get(m.group(1).lower(), 'note')}"
        if m.group(3).strip():
            attrs += ' title="' + m.group(3).strip().replace('"', "'") + '"'
        if m.group(2):
            attrs += f" collapse={'true' if m.group(2) == '-' else 'false'}"
        out.append("::: {" + attrs + "}")
        i += 1
        while i < len(lines) and lines[i].startswith(">"):
            out.append(re.sub(r"^>\s?", "", lines[i])); i += 1
        out.append(":::")
    return "\n".join(out)


def safe_breaks(text):
    """Blank lines around --- slide breaks; drop date-meta from the settings block.

    Quarto reads a '---' line followed by text as the start of a settings (YAML) block,
    so a slide break written straight above a heading breaks the build."""
    head, body = "", text
    m = re.match(r"^---[ \t]*\n(.*?)\n---[ \t]*(\n|$)", text, re.S)
    if m:
        settings = re.sub(r"^date-meta:.*\n?", "", m.group(1) + "\n", flags=re.M).rstrip("\n")
        head, body = "---\n" + settings + "\n---\n", text[m.end():]
    lines, out, in_code = body.split("\n"), [], False
    for i, line in enumerate(lines):
        if line.startswith("```"):
            in_code = not in_code
        if not in_code and line.rstrip() == "---":
            if out and out[-1].strip():
                out.append("")
            out.append("---")
            if i + 1 < len(lines) and lines[i + 1].strip():
                out.append("")
            continue
        out.append(line)
    return head + "\n".join(out)


def speaker_notes(text):
    """Slides Extended's 'note:' line -> Quarto's ::: {.notes} block, ending at the next slide break."""
    lines, out, in_code, open_ = text.split("\n"), [], False, False
    for line in lines:
        if line.startswith("```"):
            in_code = not in_code
        if not in_code:
            # only a line that is just "note:" (Slides Extended); "Note: ..." in a sentence stays text
            if not open_ and re.match(r"^\s*notes?:\s*$", line, re.I):
                out.append("::: {.notes}")
                open_ = True
                continue
            if open_ and line.rstrip() == "---":
                while out and not out[-1].strip():
                    out.pop()
                out += [":::", ""]
                open_ = False
        out.append(line)
    if open_:
        while out and not out[-1].strip():
            out.pop()
        out.append(":::")
    return "\n".join(out)


IMAGE_LINK = re.compile(r"(!\[[^\]]*\]\()(<[^>]+>|[^)\s]+)((?:\s+\"[^\"]*\")?\))")
_vault_images = None


def vault_images(vault):
    """Image files anywhere in the vault, by lower-case file name."""
    global _vault_images
    if _vault_images is None:
        _vault_images = {}
        skip = {".git", ".obsidian", ".trash"}
        for dirpath, dirs, files in os.walk(vault):
            dirs[:] = [d for d in dirs if d not in skip]
            for name in files:
                if name.lower().endswith(IMAGE_EXT):
                    _vault_images.setdefault(name.lower(), []).append(pathlib.Path(dirpath) / name)
    return _vault_images


def attach_images(text, note, target, vault):
    """Point images that only exist in the vault at a copy next to the page.

    Returns the new text and [(vault image, repository path)] to copy."""
    page_dir = (ROOT / target).parent
    copies = []

    def fix(m):
        raw = m.group(2).strip("<>")
        if re.match(r"^(https?:|data:|/|#|\{\{)", raw):
            return m.group(0)
        rel = urllib.parse.unquote(raw)
        if (page_dir / rel).exists():
            return m.group(0)  # already in the repository (e.g. figures/)
        found = note.parent / rel
        if not found.is_file():
            hits = vault_images(vault).get(pathlib.Path(rel).name.lower(), [])
            same = [h for h in hits if h.parent == note.parent]
            found = (same or hits or [None])[0]
        if not found:
            return m.group(0)  # not found anywhere: leave it for Quarto to report
        dest = page_dir.relative_to(ROOT) / found.name
        copies.append((found, str(dest).replace("\\", "/")))
        return m.group(1) + urllib.parse.quote(found.name) + m.group(3)

    return IMAGE_LINK.sub(fix, text), copies


def to_quarto(text):
    """Convert A course organized by topic also names its one slide-deck note in vault-sync.yml (deck:);
it becomes <folder>/deck/slides.qmd, the "Course slides" link.

Obsidian-only syntax, leaving code blocks and Quarto syntax alone."""
    parts = re.split(r"(^```.*?^```[ \t]*$)", text, flags=re.M | re.S)
    for n in range(0, len(parts), 2):
        p = parts[n]
        p = re.sub(r"%%.*?%%", "", p, flags=re.S)
        p = re.sub(r"!\[\[([^\]]+)\]\]", _embed, p)
        p = re.sub(r"(?<!\{)\[\[([^\]]+)\]\](?!\})", _wikilink, p)
        p = re.sub(r"(?<![=!<>])==(?=\S)([^=\n]+?)(?<=\S)==(?!=)", r"[\1]{.mark}", p)
        parts[n] = _callouts(p)
    return safe_breaks(speaker_notes("".join(parts)))


# ---------- mapping ----------

def load_settings():
    path = ROOT / "vault-sync.yml"
    if not path.exists():
        sys.exit("vault-sync.yml is missing.")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def repo_path(course, name):
    """Repository path for a vault note called `name` (without .md), or None to skip it."""
    folder = course["folder"]
    for pattern in course.get("skip", []) + SETTINGS.get("skip", []):
        if fnmatch.fnmatch(name, pattern):
            return None
    special = course.get("paths", {})
    if name in special:
        return f"{folder}/{special[name]}" if special[name] else None
    m = re.match(r"^((week|topic)\S*) (.+)$", name)
    if m:
        return f"{folder}/{m.group(2)}s/{m.group(1)}/{m.group(3)}.qmd"
    if name == "course site home page":
        return f"{folder}/index.qmd"
    return f"{folder}/weeks/{name}.qmd"


def plan(vault, slug, course):
    """[(vault file, repo path, new text)] for one course; plus notes skipped."""
    base = vault / course["vault"]
    if not base.is_dir():
        sys.exit(f"{slug}: no folder {base}")
    label = f"Course site {course['folder']}"
    found, skipped = {}, []
    if course.get("deck"):
        # the whole course's slides, one note anywhere in the course's vault folder
        f = base / course["deck"]
        if not f.is_file():
            sys.exit(f"{slug}: deck note not found: {f}")
        target = f"{course['folder']}/deck/slides.qmd"
        text = f.read_text(encoding="utf-8").replace("\r\n", "\n")
        text, images = attach_images(to_quarto(text), f, target, vault)
        found[target] = (f, text, images)
    for d in sorted(base.rglob(label)):
        if not d.is_dir() or any(part in course.get("ignore_dirs", ["_archive"]) for part in d.relative_to(base).parts):
            continue
        for f in sorted(d.glob("*.md")):
            target = repo_path(course, f.stem)
            if target is None:
                skipped.append(f.relative_to(vault))
                continue
            if target in found:
                sys.exit(f"{slug}: two vault notes map to {target}:\n  {found[target][0]}\n  {f}")
            text = f.read_text(encoding="utf-8").replace("\r\n", "\n")
            text, images = attach_images(to_quarto(text), f, target, vault)
            found[target] = (f, text, images)
    return found, skipped


def main():
    ap = argparse.ArgumentParser(description="Copy course pages from the Obsidian vault into this repository.")
    ap.add_argument("courses", nargs="*", help="course slugs (default: all in vault-sync.yml)")
    ap.add_argument("--write", action="store_true", help="copy changed pages into the repository")
    ap.add_argument("--diff", metavar="TEXT", help="show line changes for files whose path contains TEXT")
    ap.add_argument("--vault", help="vault folder (default: vault in vault-sync.yml)")
    a = ap.parse_args()

    vault = pathlib.Path(os.path.expanduser(a.vault or SETTINGS["vault"]))
    if not vault.is_dir():
        sys.exit(f"Vault not found: {vault}\nSet vault: in vault-sync.yml or pass --vault.")
    slugs = a.courses or list(SETTINGS["courses"])
    totals = {"new": 0, "changed": 0, "same": 0}
    for slug in slugs:
        course = SETTINGS["courses"].get(slug) or sys.exit(f"{slug} isn't in vault-sync.yml")
        found, skipped = plan(vault, slug, course)
        new, changed, same, pictures = [], [], 0, {}
        for target, (src, text, images) in sorted(found.items()):
            for img, dest_img in images:
                d = ROOT / dest_img
                if not d.exists() or d.read_bytes() != img.read_bytes():
                    pictures[dest_img] = img
            dest = ROOT / target
            old = dest.read_text(encoding="utf-8").replace("\r\n", "\n") if dest.exists() else None
            if old == text:
                same += 1
                continue
            (new if old is None else changed).append(target)
            if a.diff and a.diff in target:
                print(f"\n--- {target}")
                sys.stdout.writelines(l + "\n" for l in difflib.unified_diff(
                    (old or "").splitlines(), text.splitlines(), "repository", "vault", lineterm="", n=1))
            if a.write:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(text, encoding="utf-8", newline="\n")
        for dest_img, img in sorted(pictures.items()):
            if a.write:
                (ROOT / dest_img).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(img, ROOT / dest_img)
        print(f"\n{slug} ({course['folder']}): {len(new)} new, {len(changed)} changed, {same} unchanged"
              + (f", {len(pictures)} images to copy" if pictures else ""))
        for t in new:
            print(f"  + {t}")
        for t in changed:
            print(f"  ~ {t}")
        for t in sorted(pictures):
            print(f"  image: {t}")
        for s in skipped:
            print(f"  skipped: {s}")
        totals["new"] += len(new); totals["changed"] += len(changed); totals["same"] += same
        totals["images"] = totals.get("images", 0) + len(pictures)
    verb = "Copied" if a.write else "Would copy"
    imgs = totals.get("images", 0)
    print(f"\n{verb} {totals['new']} new and {totals['changed']} changed pages ({totals['same']} already match)"
          + (f" and {imgs} images." if imgs else "."))
    if not a.write and totals["new"] + totals["changed"] + imgs:
        print("Nothing was written. Run again with --write to copy them.")


SETTINGS = load_settings()

if __name__ == "__main__":
    main()
