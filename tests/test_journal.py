"""Exercise public journal publication through the same CLI used by its editors."""
import json
import os
from html.parser import HTMLParser
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


class HTMLPage(HTMLParser):
    def __init__(self, file):
        super().__init__(convert_charrefs=True)
        self.urls = []
        self.links = []
        self.ids = set()
        self.viewport = False
        self.metadata = {}
        self.words = []
        self.feed(file.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        if tag == "meta" and attrs.get("name") == "viewport":
            self.viewport = "width=device-width" in attrs.get("content", "")
        if tag == "meta" and "name" in attrs and "content" in attrs:
            self.metadata.setdefault(attrs["name"], []).append(attrs["content"])
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])
        for key in ("href", "src"):
            if attrs.get(key):
                self.urls.append(attrs[key])

    def handle_data(self, data):
        self.words.append(data)

    def text(self):
        return " ".join(" ".join(self.words).split())


def tiny_pdf():
    """A valid, self-contained, three-page PDF whose page numbers match the fixture."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 3 /Kids [3 0 R 4 0 R 5 0 R] >>",
    ]
    page = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 432 648] /Resources <<>> >>"
    objects.extend([page] * 3)
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, item in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{i} 0 obj\n".encode() + item + b"\nendobj\n")
    xref = len(data)
    data.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(data)


class JournalPublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.checkout = Path(self.tmp.name) / "wlq"
        shutil.copytree(ROOT, self.checkout, ignore=shutil.ignore_patterns(
            ".git", "_site", "issues", "__pycache__", ".venv", ".editions-engine", "tests"))
        self.issues = self.checkout / "issues"
        self.issues.mkdir()
        self.site = self.checkout / "_site"

    def cli(self, *arguments, success=True):
        env = os.environ.copy()
        env.pop("EDITIONS_ENGINE", None)
        command = [sys.executable, "publish.py", *arguments]
        result = subprocess.run(command, cwd=self.checkout, env=env,
                                capture_output=True, text=True, timeout=120)
        if success:
            self.assertEqual(result.returncode, 0, f"{command}\n{result.stdout}\n{result.stderr}")
        else:
            self.assertNotEqual(result.returncode, 0, f"{command} unexpectedly succeeded")
        return result

    def create_issue(self, slug, number, publish=True, articles=(), **extra):
        directory = self.issues / slug
        directory.mkdir()
        record = dict(slug=slug, volume=125, number=number, year=2028,
                      season=("Winter", "Spring", "Summer", "Fall")[number - 1],
                      rights="Copyright Test Publisher.",
                      publish=publish, articles=list(articles), **extra)
        (directory / "issue.json").write_text(json.dumps(record), encoding="utf-8")
        return directory

    def check_site_links(self):
        pages = {p.resolve(): HTMLPage(p) for p in self.site.rglob("*.html")}
        self.assertTrue(pages)
        neighbors = {file: set() for file in pages}
        for file, page in pages.items():
            for href in page.urls:
                parsed = urlsplit(href)
                if parsed.scheme or parsed.netloc:
                    continue
                path = unquote(parsed.path)
                self.assertFalse(path.startswith("/"), f"{file.name}: nonportable link {href!r}")
                target = (file.parent / path).resolve() if path else file
                if target.is_dir():
                    target /= "index.html"
                self.assertTrue(target.is_relative_to(self.site), f"{file}: {href!r}")
                self.assertTrue(target.exists(), f"{file}: broken {href!r}")
                if target in pages and parsed.fragment:
                    self.assertIn(unquote(parsed.fragment), pages[target].ids, f"{file}: {href!r}")
                if href in page.links and target in pages:
                    neighbors[file].add(target)
        reached = set()
        pending = [self.site / "index.html"]
        while pending:
            file = pending.pop()
            if file not in reached:
                reached.add(file)
                pending.extend(neighbors[file] - reached)
        self.assertEqual(set(pages) - reached, set(), "Every public page must be reachable from home")
        return pages

    def test_metadata_pdf_and_external_issues(self):
        external = "https://publisher.example/records/entry"
        self.create_issue("125-1", 1, articles=[{
            "slug": "types-and-sorts", "title": "Types and Sorts", "author": "June Harrington",
            "department": "Articles", "page_start": 2, "page_end": 3, "external_url": external,
        }])
        issue = self.create_issue("125-2", 2, pdf="whole.pdf", pdf_page_offset=1, articles=[
            {"slug": "the-upper-shelf", "title": "The Upper Shelf", "author": "Clara Parks",
             "department": "Articles", "page_start": 1, "page_end": 1},
            {"slug": "bound-volumes", "title": "Bound Volumes", "author": "Sam Hill",
             "department": "News and Comments", "page_start": 2, "page_end": 2,
             "pdf": "article.pdf", "html": "reading.html"},
            {"slug": "new-sheets", "title": "New Sheets", "author": "Nat Rose",
             "department": "News and Comments", "page_start": 3, "page_end": 3, "pdf_page": 3},
        ])
        pdf = tiny_pdf()
        (issue / "whole.pdf").write_bytes(pdf)
        article = issue / "bound-volumes"
        article.mkdir()
        (article / "article.pdf").write_bytes(pdf)
        (article / "reading.html").write_text("<!doctype html><html lang='en'><title>Bound Volumes</title>"
                                              "<main><p>Fictional reading.</p></main></html>")
        # Unlisted files in a public record can contain editorial working material.
        (issue / "unlisted-proof.pdf").write_bytes(pdf)
        self.cli("check")
        self.cli("build")
        pages = self.check_site_links()
        archive = pages[self.site / "archive" / "index.html"]
        self.assertIn("2028", archive.text())
        self.assertFalse(any(self.site.rglob("unlisted-proof.pdf")))
        public = self.site / "issues"
        first = pages[public / "125-1" / "types-and-sorts" / "index.html"]
        self.assertIn(external, first.urls)
        self.assertIn("June Harrington", first.text())
        self.assertNotIn("article-shortcuts", (public / "125-1" / "types-and-sorts" / "index.html").read_text())
        self.assertEqual(first.metadata.get("citation_author"), ["June Harrington"])
        self.assertEqual(first.metadata.get("citation_firstpage"), ["2"])
        self.assertEqual(first.metadata.get("citation_lastpage"), ["3"])
        self.assertFalse(list((public / "125-1").rglob("*.pdf")))
        external_contents = public / "125-1" / "index.html"
        self.assertIn(external, pages[external_contents].links)
        self.assertIn("types-and-sorts/index.html", pages[external_contents].links)
        self.assertIn('aria-label="Types and Sorts — full text on another site"', external_contents.read_text())
        native = pages[public / "125-2" / "bound-volumes" / "index.html"]
        self.assertIn("Fictional reading.", native.text())
        self.assertLess(native.text().index("Fictional reading."), native.text().index("Other formats and sources"))
        table = pages[public / "125-2" / "index.html"]
        for word in ("Articles", "News and Comments", "The Upper Shelf", "Bound Volumes"):
            self.assertIn(word, table.text())
        article_page = pages[public / "125-2" / "the-upper-shelf" / "index.html"]
        self.assertTrue(any(url.endswith("whole.pdf#page=2") for url in article_page.urls), article_page.urls)
        override_page = pages[public / "125-2" / "new-sheets" / "index.html"]
        self.assertTrue(any(url.endswith("whole.pdf#page=3") for url in override_page.urls), override_page.urls)
        self.assertEqual((public / "125-2" / "whole.pdf").read_bytes(), pdf)
        self.assertEqual((public / "125-2" / "bound-volumes" / "article.pdf").read_bytes(), pdf)
        for page in (archive, table, first, article_page):
            self.assertTrue(page.viewport, "journal pages need a mobile viewport")

    def test_new_issue_draft_preview_and_release(self):
        self.create_issue("125-1", 1, articles=[{
            "slug": "first-item", "title": "First Item", "department": "Articles",
        }])
        self.cli("init", "--volume", "125", "--number", "2", "--year", "2028", "--season", "Spring")
        [draft] = [p.parent for p in self.issues.glob("*/issue.json") if p.parent.name != "125-1"]
        manifest = draft / "issue.json"
        data = json.loads(manifest.read_text())
        self.assertFalse(data["publish"])
        data["articles"] = [{"slug": "quiet-room", "title": "The Quiet Room",
                             "department": "Articles", "author": "Dana Hooper"}]
        manifest.write_text(json.dumps(data))
        slug = data["slug"]
        self.cli("build", "--include-drafts")
        self.assertTrue((self.site / "issues" / slug / "quiet-room" / "index.html").is_file())
        self.cli("build")
        self.assertFalse((self.site / "issues" / slug).exists())
        for file, page in self.check_site_links().items():
            self.assertNotIn("The Quiet Room", page.text(), str(file))
            self.assertFalse(any(f"issues/{slug}/" in url for url in page.links), str(file))
        data["publish"] = True
        manifest.write_text(json.dumps(data))
        self.cli("build")
        self.check_site_links()
        self.assertTrue((self.site / "issues" / slug / "quiet-room" / "index.html").is_file())
        self.assertTrue((self.site / "issues" / "125-1" / "index.html").is_file())
        # A retry cannot delete the editor's populated release.
        self.cli("init", "--volume", "125", "--number", "2", "--year", "2028", "--season", "Spring", success=False)
        self.assertEqual(data, json.loads(manifest.read_text()))

    def test_authored_html_in_nested_folder(self):
        article = dict(slug="evidence", title="Evidence", department="Articles", html="files/reading.html",
                       assets=["files/leaf.svg", "files/addendum.css"])
        issue = self.create_issue("125-1", 1, articles=[article])
        source = issue / "evidence" / "files"
        source.mkdir(parents=True)
        (source / "leaf.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 3 3"/>')
        (source / "addendum.css").write_text(".wlq-reading img { display: block }")
        (source / "reading.html").write_text(
            '<!doctype html><html lang="de"><head><title>Evidence</title>'
            '<link data-reading-style rel="stylesheet" href="addendum.css"></head><body>'
            '<header>Standalone masthead</header><main><article data-reading-body><p id="main">'
            'Die <em>Quelle</em> ist lesbar.<sup><a href="#note">1</a></sup></p>'
            '<figure><img src="leaf.svg" alt="Leaf"></figure><aside id="note">Anmerkung.</aside>'
            '</article></main></body></html>')
        self.cli("build")
        src = self.site / "issues" / "125-1" / "evidence" / "index.html"
        page = self.check_site_links()[src]
        canonical = src.read_text()
        self.assertIn("Die Quelle ist lesbar.", page.text())
        self.assertIn("Anmerkung.", page.text())
        self.assertNotIn("Standalone masthead", canonical)
        self.assertIn('class="wlq-reading" lang="de"', canonical)
        self.assertIn("files/leaf.svg", page.urls)
        self.assertIn("files/addendum.css", page.urls)
        self.assertIn("#note", page.links)
        self.assertIn("#journal-main", page.links)
        self.assertEqual(canonical.count('id="main"'), 1)
        self.assertIn("files/reading.html", page.links)

    def test_missing_declared_attachment_fails_check(self):
        self.create_issue("125-1", 1, pdf="missing.pdf", articles=[{
            "slug": "first-item", "title": "First Item", "department": "Articles",
        }])
        self.cli("check", success=False)

    def test_tei_article_beside_original_pdf(self):
        try:
            version("open-processing-model")
        except PackageNotFoundError:
            self.skipTest("Install the Editions requirements to test typesetting")
        candidates = [ROOT / ".editions-engine", ROOT.parent / "editions"]
        if os.getenv("EDITIONS_ENGINE"):
            candidates.insert(0, Path(os.environ["EDITIONS_ENGINE"]))
        engine = next((p.resolve() for p in candidates if (p / "themes" / "wlq-folio.json").is_file()), None)
        if not engine:
            self.skipTest("Set EDITIONS_ENGINE to the pinned checkout to test typesetting")

        item = {"slug": "card-filed-under-voice", "title": "A Card Filed under Voice",
                "department": "Articles", "author": "Editions Project", "page_start": 19,
                "tei": "source.xml", "pdf": "print.pdf"}
        issue = self.create_issue("125-1", 1, articles=[item])
        article = issue / item["slug"]
        shutil.copytree(ROOT / "style", article)
        original = tiny_pdf()
        (article / "print.pdf").write_bytes(original)
        self.cli("build", "--engine", str(engine))
        pages = self.check_site_links()
        out = self.site / "issues" / "125-1" / item["slug"]
        download_urls = pages[out / "index.html"].links
        for name in ("print.pdf", "edition.pdf", "edition.docx", "edition.epub", "edition.md",
                     "reading.html", "source.xml"):
            self.assertIn(name, download_urls)
            self.assertGreater((out / name).stat().st_size, 0)
        self.assertEqual(original, (out / "print.pdf").read_bytes())
        self.assertNotEqual(original, (out / "edition.pdf").read_bytes())
        canonical = (out / "index.html").read_text()
        self.assertIn('class="wlq-reading"', canonical)
        self.assertEqual(canonical.count("<h1>"), 1)
        self.assertIn("φω", canonical)
        self.assertIn('rel="footnote"', canonical)
        self.assertIn(item["title"], pages[out / "reading.html"].text())
        self.assertIn("index.html", pages[out / "reading.html"].links)


if __name__ == "__main__":
    unittest.main()
