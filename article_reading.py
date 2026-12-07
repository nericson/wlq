"""Place a standalone reading in the journal while retaining its native, selectable HTML."""
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


@dataclass
class Element:
    tag: str
    attrs: dict
    start: int
    inner: int
    end: int
    after: int


class Document(HTMLParser):
    """Locate element ranges without rewriting accents, entities, embedded images or scripts."""
    def __init__(self, source):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.offsets = [0, *(m.end() for m in re.finditer("\n", source))]
        self.elements = []
        self.stack = []
        self.feed(source)
        self.close()

    def source_offset(self):
        row, column = self.getpos()
        return self.offsets[row - 1] + column

    def handle_starttag(self, tag, attrs):
        start = self.source_offset()
        inner = start + len(self.get_starttag_text())
        element = Element(tag, dict(attrs), start, inner, len(self.source), len(self.source))
        self.elements.append(element)
        if tag in VOID:
            element.end = element.after = inner
        else:
            self.stack.append(element)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        element = self.elements[-1]
        if tag not in VOID:
            self.stack.pop()
            element.end = element.after = element.inner

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i].tag == tag:
                start = self.source_offset()
                for element in self.stack[i:]:
                    element.end = element.after = start
                self.stack[i].after = self.source.index(">", start) + 1
                del self.stack[i:]
                break

    def raw(self, element):
        return self.source[element.start:element.after]

    def content(self, element):
        return self.source[element.inner:element.end]


def attributes(fields):
    return "".join(" " + k if v is None else f' {k}="{escape(v, quote=True)}"' for k, v in fields.items())


def rebased(value, source):
    if not value or value.startswith("#") or urlsplit(value).scheme or value.startswith(("/", "//")):
        return value
    return urljoin(source, value)


def relative_markup(doc, element, source):
    attrs = element.attrs.copy()
    for key in ("href", "src", "poster", "cite"):
        if key in attrs:
            attrs[key] = rebased(attrs[key], source)
    if attrs == element.attrs:
        return doc.source[element.start:element.inner]
    return "<" + element.tag + attributes(attrs) + ">"


@dataclass
class Reading:
    body: str = ""
    styles: str = ""
    scripts: str = ""
    ids: frozenset = frozenset()

    def available_id(self, name):
        while name in self.ids:
            name = "journal-" + name
        return name


def load_reading(folder: Path, source: str, language: str) -> Reading:
    if not source or urlsplit(source).scheme or urlsplit(source).netloc:
        return Reading()
    path = folder / source
    doc = Document(path.read_text(encoding="utf-8"))
    marked = [el for el in doc.elements if "data-reading-body" in el.attrs]
    if len(marked) > 1:
        raise ValueError(f"{path}: mark one full-text container with data-reading-body")
    tei = next((el for el in doc.elements if el.tag == "main" and el.attrs.get("id") == "publication-text"), None)
    root = next(iter(marked), None) or tei
    for tag in ("article", "main", "body"):
        if root is None:
            root = next((el for el in doc.elements if el.tag == tag), None)
    html = next((el for el in doc.elements if el.tag == "html"), None)
    if root is None:
        # Browsers also accept HTML fragments and documents with an implicit body.
        root = html or Element("body", {}, 0, 0, len(doc.source), len(doc.source))
    fields = root.attrs.copy()
    classes = fields.get("class", "").split()
    fields["class"] = " ".join(["wlq-reading", *(c for c in classes if c not in ("shell", "wlq-reading"))])
    fields["lang"] = fields.get("lang") or (html and html.attrs.get("lang")) or language
    fields.pop("role", None)
    ids = {el.attrs["id"] for el in doc.elements if root.start <= el.start < root.end and el.attrs.get("id")}

    # Omit the standalone shell and its title. Authored readers can put all of
    # their site-specific furniture outside the explicit data-reading-body.
    parts = ["<article" + attributes(fields) + ">"]
    cursor = root.inner
    for el in doc.elements:
        if not cursor <= el.start < root.end:
            continue
        if tei is root and el.tag == "header" and "title" in el.attrs.get("class", "").split():
            parts.append(doc.source[cursor:el.start])
            cursor = el.after
        elif tei is root and el.tag == "footer" and "colophon" in el.attrs.get("class", "").split():
            parts += [doc.source[cursor:el.start], '<div class="reader-credit">', doc.content(el), "</div>"]
            cursor = el.after
        elif tei is None and not marked and el.tag in {"h1", "head", "title", "meta", "link", "style", "script", "nav"}:
            parts.append(doc.source[cursor:el.start])
            cursor = el.after
        elif "/" in source and any(el.attrs.get(k) for k in ("href", "src", "poster", "cite")):
            parts += [doc.source[cursor:el.start], relative_markup(doc, el, source)]
            cursor = el.inner
    parts += [doc.source[cursor:root.end], "</article>"]

    styles = []
    scripts = []
    for el in doc.elements:
        if "data-reading-style" in el.attrs:
            if el.tag == "style":
                styles.append(doc.raw(el))
            elif el.tag == "link" and "stylesheet" in el.attrs.get("rel", "").split():
                styles.append(relative_markup(doc, el, source))
        elif tei is root and "critical-edition" in classes:
            if el.tag == "style" and doc.content(el).lstrip().startswith(".critical-edition"):
                styles.append(doc.raw(el))
            elif el.tag == "script":
                scripts.append(doc.raw(el))
    return Reading("".join(parts), "".join(styles), "".join(scripts), frozenset(ids))
