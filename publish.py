#!/usr/bin/env python3
"""Build the journal archive from issue records and explicitly released assets."""
import argparse
from contextlib import contextmanager
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from journal_site import write_site

ROOT = Path(__file__).resolve().parent
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MARKER = ".wlq-generated"
FORMATS = {"Word": "edition.docx", "EPUB": "edition.epub", "Markdown": "edition.md", "TEI XML": "source.xml"}


def positive(value):
    return type(value) is int and value > 0


def local(source, value):
    if not isinstance(value, str) or not value or "\\" in value or any(c in value for c in "?#%:"):
        raise ValueError(f"Invalid local asset name {value!r}")
    path = Path(value)
    if path.is_absolute() or any(part in {".", "..", ""} or part.startswith(".") for part in value.split("/")):
        raise ValueError(f"Invalid local asset path {value!r}")
    target = (source / path).resolve()
    if not target.is_relative_to(source.resolve()) or not target.is_file():
        raise ValueError(f"Missing or invalid file {source / value}")
    return target


def is_external(value):
    if not isinstance(value, str):
        raise ValueError("Resource locations must be strings")
    address = urlsplit(value)
    if address.scheme or address.netloc:
        if address.scheme not in {"http", "https"} or not address.netloc or "\\" in value:
            raise ValueError(f"Invalid resource URL {value!r}")
        return True
    return False


def assets(record):
    yield from (record[k] for k in ("pdf", "html") if record.get(k))
    yield from record.get("downloads", {}).values()
    yield from record.get("assets", [])


def check_record(record, source):
    if not SLUG.fullmatch(str(record.get("slug", ""))):
        raise ValueError(f"{source}: expected a lowercase slug")
    for k in ("record_url", "access_url", "external_url"):
        if record.get(k) and not is_external(record[k]):
            raise ValueError(f"{source}: {k} requires a full URL")
    for value in assets(record):
        if not is_external(value):
            local(source, value)
            if value in {"index.html", MARKER}:
                raise ValueError(f"{source}: {value} is reserved for the generated site")


def records(directory):
    issues = []
    numbers = set()
    for file in sorted(directory.glob("*/issue.json")):
        issue = json.loads(file.read_text(encoding="utf-8"))
        folder = file.parent
        check_record(issue, folder)
        if issue["slug"] != folder.name or type(issue.get("publish")) is not bool:
            raise ValueError(f"{file}: match the directory slug and specify a boolean publish flag")
        if not all(positive(issue.get(k)) for k in ("volume", "number", "year")):
            raise ValueError(f"{file}: supply positive integers for volume, number and year")
        if not all(isinstance(issue.get(k), str) and issue[k].strip() for k in ("season", "rights")):
            raise ValueError(f"{file}: supply season and rights")
        key = issue["volume"], issue["number"]
        if key in numbers:
            raise ValueError(f"{file}: duplicate volume and number")
        numbers.add(key)
        if "pdf_page_offset" in issue and type(issue["pdf_page_offset"]) is not int:
            raise ValueError(f"{file}: pdf_page_offset must be an integer")
        if not isinstance(issue.get("articles"), list):
            raise ValueError(f"{file}: supply an articles list")
        slugs = set()
        for a in issue["articles"]:
            if not isinstance(a, dict) or not all(isinstance(a.get(k), str) and a[k].strip() for k in ("slug", "title", "department")):
                raise ValueError(f"{file}: each article needs a slug, title and department")
            source = folder / a["slug"]
            check_record(a, source)
            if a["slug"] in slugs:
                raise ValueError(f"{file}: duplicate article slug {a['slug']}")
            slugs.add(a["slug"])
            if any(not positive(a[k]) for k in ("pdf_page", "page_start", "page_end") if k in a):
                raise ValueError(f"{source}: page numbers must be positive integers")
            if "page_end" in a and a["page_end"] < a.get("page_start", 1):
                raise ValueError(f"{source}: page_end precedes page_start")
            if a.get("tei"):
                if a["tei"] != "source.xml":
                    raise ValueError(f"{source}: name the TEI source source.xml")
                local(source, a["tei"])
                local(source, "edition.toml")
        issues.append(issue)
    return issues


def copy_assets(record, source, dest):
    for name in assets(record):
        if not is_external(name):
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(local(source, name), target)


def load_engine(option):
    candidates = [Path(option)] if option else [ROOT / ".editions-engine", ROOT.parent / "editions"]
    for candidate in candidates:
        if (candidate / "themes" / "wlq-folio.json").is_file():
            sys.path.insert(0, str(candidate.resolve()))
            return
    raise ValueError("Provide --engine PATH to the pinned Editions checkout with the wlq-folio theme")


def render_tei(source, dest, *, drafts=False, **context):
    from engine.metadata import load_edition
    from engine.packages import write_packages
    from engine.render import render
    from engine.site import load_theme
    entry = load_edition(source)
    if entry["theme"] not in {"wlq-folio", "wlq"}:
        raise ValueError(f"{source}: choose wlq-folio or wlq in edition.toml")
    if not entry["publish"] and not drafts:
        raise ValueError(f"{source}: the article edition.toml is still marked as a draft")
    entry.update(context)
    dest.mkdir(parents=True, exist_ok=True)
    render(source / "source.xml", dest, load_theme(entry["theme"]), entry)
    shutil.copy2(source / "source.xml", dest / "source.xml")
    if entry["logo"]:
        shutil.copy2(source / entry["logo"], dest / entry["logo"])
    write_packages(dest, source / "edition.toml", entry)
    downloads = FORMATS.copy()
    if entry["has_facsimiles"]:
        downloads.update({"Markdown with images": "edition-markdown.zip", "TEI with images": "edition-source.zip"})
    return downloads


@contextmanager
def output_transaction(output, source):
    """Publish a complete generation, restoring the previous generation on failure."""
    import fcntl
    output = output.resolve()
    if ROOT.is_relative_to(output) or source.resolve().is_relative_to(output) or output.is_relative_to(source.resolve()):
        raise ValueError("Choose an output directory separate from source files")
    output.parent.mkdir(parents=True, exist_ok=True)
    lock = output.parent / ("." + output.name + ".lock")
    with lock.open("a") as handle, TemporaryDirectory(dir=output.parent, prefix=".wlq-build-") as tmp:
        fcntl.flock(handle, fcntl.LOCK_EX)
        if output.exists() and (not output.is_dir() or (any(output.iterdir()) and not (output / MARKER).is_file())):
            raise ValueError(f"{output} contains files unrelated to this publisher")
        staged = Path(tmp) / "site"
        staged.mkdir()
        yield staged
        (staged / MARKER).touch()
        backup = Path(tmp) / "previous"
        if output.exists():
            output.rename(backup)
        try:
            staged.rename(output)
        except OSError:
            if backup.exists():
                backup.rename(output)
            raise


class PublicationLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if fields.get("id"):
            self.ids.add(fields["id"])
        self.urls.extend(fields[key] for key in ("href", "src") if fields.get(key))


def verify_links(output):
    pages = {}
    for page in output.rglob("*.html"):
        links = PublicationLinks()
        links.feed(page.read_text(encoding="utf-8"))
        links.close()
        pages[page] = links
    for page, links in pages.items():
        for url in links.urls:
            address = urlsplit(url)
            if address.scheme or address.netloc:
                continue
            path = unquote(address.path)
            target = (page.parent / path).resolve() if path else page
            if target.is_dir():
                target = target / "index.html"
            if not target.is_relative_to(output) or not target.is_file():
                raise ValueError(f"{page.relative_to(output)}: broken local link {url!r}")
            if address.fragment and target in pages and unquote(address.fragment) not in pages[target].ids:
                raise ValueError(f"{page.relative_to(output)}: missing anchor in {url!r}")


def build(args, issues):
    selected = [issue for issue in issues if issue["publish"] or args.include_drafts]
    if args.with_style or any(a.get("tei") for issue in selected for a in issue["articles"]):
        load_engine(args.engine)
    with output_transaction(args.output, args.issues_dir) as output:
        if args.with_style:
            render_tei(ROOT / "style", output / "style", running_title="Journal design specimen")
        for issue in selected:
            source = args.issues_dir / issue["slug"]
            dest = output / "issues" / issue["slug"]
            copy_assets(issue, source, dest)
            journal = issue.get("journal_title", "Wisconsin Lutheran Quarterly")
            for a in issue["articles"]:
                target = dest / a["slug"]
                article = source / a["slug"]
                copy_assets(a, article, target)
                if a.get("tei"):
                    citation = f"{journal} {issue['volume']}, no. {issue['number']} ({issue['season']} {issue['year']})"
                    generated = render_tei(article, target, drafts=args.include_drafts, first_page=a.get("page_start", 1),
                                           running_title=a.get("running_title", a["title"]), journal_citation=citation)
                    if a.get("pdf"):
                        generated["Typeset PDF"] = "edition.pdf"
                    a.setdefault("pdf", "edition.pdf")
                    a.setdefault("html", "reading.html")
                    a["downloads"] = {**generated, **a.get("downloads", {})}
        write_site(output, selected, base_url=args.base_url)
        verify_links(output)
    print(f"Built {len(selected)} issue(s) into {args.output.resolve()}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Start a private issue record")
    for k in ("volume", "number", "year"):
        init.add_argument("--" + k, type=int, required=True)
    init.add_argument("--season", required=True)
    check = commands.add_parser("check", help="Check issue records and declared files")
    make = commands.add_parser("build", help="Build the static site")
    serve = commands.add_parser("serve", help="Preview a completed local build")
    for command in (init, check, make):
        command.add_argument("--issues-dir", type=Path, default=ROOT / "issues")
    for command in (make, serve):
        command.add_argument("--output", type=Path, default=ROOT / "_site")
    make.add_argument("--include-drafts", action="store_true")
    make.add_argument("--engine", default=os.getenv("EDITIONS_ENGINE"))
    make.add_argument("--with-style", action="store_true", help="Render the original WLQ design specimen")
    make.add_argument("--base-url", default="", help="Public site root for canonical and citation URLs")
    serve.add_argument("--port", type=int, default=8000)
    args = p.parse_args()
    if args.command == "init":
        if not all(positive(n) for n in (args.volume, args.number, args.year)) or not args.season.strip():
            p.error("Enter a positive volume, number and year, and a season")
        slug = f"{args.volume}-{args.number}"
        folder = args.issues_dir / slug
        folder.mkdir(parents=True, exist_ok=False)
        data = dict(slug=slug, volume=args.volume, number=args.number, year=args.year, season=args.season,
                    rights="Copyright Wisconsin Lutheran Seminary.", publish=False, articles=[])
        (folder / "issue.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(folder)
    elif args.command == "serve":
        if not (args.output / "index.html").is_file():
            p.error("Build the local site first")
        server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(SimpleHTTPRequestHandler, directory=str(args.output)))
        print(f"Serving the local preview at http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
    else:
        if not args.issues_dir.is_dir():
            p.error("The selected issue directory does not exist")
        issues = records(args.issues_dir)
        if args.command == "check":
            print(f"Checked {len(issues)} issue record(s) and their declared files")
        else:
            build(args, issues)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, ImportError) as exc:
        sys.exit(f"WLQ publisher: {exc}")
