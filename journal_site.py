"""Render the Wisconsin Lutheran Quarterly's public catalogue as a static site."""
from __future__ import annotations

from collections import defaultdict
from html import escape
from pathlib import Path
import os
import re
from shutil import copytree
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

from article_reading import load_reading

JOURNAL = "Wisconsin Lutheran Quarterly"
ISSN = "0362-5648"
WLS = "https://www.wls.edu/resources/publications/"
SUBSCRIPTIONS = "https://online.nph.net/subscriptions/periodicals/wisconsin-lutheran-quarterly"
SUBMISSIONS = "https://www.wisluthsem.org/rmdevser_wls/wp-content/uploads/2022/08/WLQ-Submission-Guidelines-2022-23.pdf"
ATLA = "https://www.atla.com/research-tool/atlas-plus/"
ASSETS = Path(__file__).resolve().parent / "assets"
SEASONS = {"spring": 1, "summer": 2, "autumn": 3, "fall": 3, "winter": 0}


def e(value) -> str:
    return escape(str(value), quote=True)


def slug(item):
    value = str(item["slug"])
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", value):
        raise ValueError(f"Invalid directory slug {value!r}")
    return value


def href(value) -> str:
    """Retain relative asset and HTTP(S) links, rejecting executable URL schemes."""
    value = str(value or "").strip()
    if not value:
        return ""
    parsed = urlsplit(value)
    if ("\\" in value or any(ord(c) < 32 for c in value) or value.startswith("//")
            or parsed.scheme and (parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc)):
        raise ValueError(f"Invalid publication link {value!r}")
    return value


def navigation_url(value):
    """Make local directory links work both on a server and in a downloaded site."""
    url = href(value)
    if not urlsplit(url).scheme and url.endswith("/"):
        return url + "index.html"
    return url


def link(url, label, css=None):
    style = f' class="{css}"' if css else ""
    return f'<a{style} href="{e(navigation_url(url))}">{e(label)}</a>'


def issue_title(issue):
    return str(issue.get("title") or " ".join(str(issue.get(k) or "") for k in ("season", "year")).strip())


def imprint(issue):
    return f'Volume {issue["volume"]} / Number {issue["number"]}'


def authors(item):
    people = item.get("authors") or item.get("author") or []
    return [str(p) for p in (people if isinstance(people, list) else [people])]


def pages(item):
    if item.get("pages"):
        return str(item["pages"])
    start, end = item.get("page_start"), item.get("page_end")
    if start is None:
        return ""
    return str(start) if end is None or str(start) == str(end) else f"{start}–{end}"


def pages_label(item):
    span = pages(item)
    return (("pp. " if re.search(r"[-–—,]", span) else "p. ") + span) if span else ""


def issue_pdf_for_article(issue, item):
    location = href(issue.get("pdf"))
    if not location:
        return ""
    source = location if urlsplit(location).scheme or location.startswith("/") else "../" + location
    physical = item.get("pdf_page")
    if physical is None:
        first = re.match(r"\d+", str(item.get("page_start") or pages(item)))
        if first:
            physical = int(first[0]) + int(issue.get("pdf_page_offset", 0))
    if physical is not None and int(physical) > 0:
        return source.partition("#")[0] + f"#page={int(physical)}"
    return source


def source_links(item):
    resources = []
    if item.get("record_url"):
        resources.append(("Catalogue record", item["record_url"]))
    for record in item.get("sources", []):
        if isinstance(record, str):
            resources.append(("Source record", record))
        elif isinstance(record, dict):
            resources.append((record.get("label") or record.get("title") or "Source record", record["url"]))
        else:
            label, url = record
            resources.append((label, url))
    return resources


def resource_list(resources):
    seen, items = set(), []
    for label, url in resources:
        if not url or href(url) in seen:
            continue
        seen.add(href(url))
        items.append(f"<li>{link(url, label)}</li>")
    return '<ul class="resource-list">' + "".join(items) + "</ul>" if items else ""


def logo(root):
    return (f'<a class="wordmark" href="{root}index.html" aria-label="{JOURNAL}, home">'
            '<span class="folio-mark" aria-hidden="true"><i></i><i></i><i></i></span>'
            '<span class="wordmark-type"><span>Wisconsin Lutheran</span> <strong>Quarterly</strong></span></a>')


def page(output, route, title, description, main, current="", metadata="", base_url="",
         main_id="main", reader_styles="", reader_scripts=""):
    depth = len(Path(route).parts)
    root = "../" * depth or "./"
    nav = []
    for key, path, label in (("home", "", "Home"), ("archive", "archive/", "Issue archive"), ("about", "about/", "About the journal")):
        marker = ' aria-current="page"' if key == current else ""
        nav.append(f'<a href="{root}{path}index.html"{marker}>{e(label)}</a>')
    canonical = ""
    if base_url:
        location = urljoin(base_url.rstrip("/") + "/", route + "/" if route else "")
        canonical = f'<link rel="canonical" href="{e(location)}">'
    html = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}{"" if title == JOURNAL else " | " + JOURNAL}</title>
<meta name="description" content="{e(description)}">{canonical}{metadata}
<meta name="theme-color" content="#002140"><link rel="stylesheet" href="{root}assets/fonts/folio.css"><link rel="stylesheet" href="{root}assets/site.css">{reader_styles}</head><body>
<a class="skip" href="#{main_id}">Skip to content</a>
<header class="site-header">
<div class="colophon"><div class="header-inner"><a href="{WLS}">Wisconsin Lutheran Seminary <span class="angle-arrow" aria-hidden="true"></span></a><span>ISSN {ISSN}</span></div></div>
<div class="header-inner masthead">{logo(root)}
<nav class="main-nav" aria-label="Main">{"".join(nav)}</nav></div></header>
<main id="{main_id}" tabindex="-1" class="wrap">{main}</main>
<footer><div class="footer-inner"><div><a class="footer-name" href="{root}index.html">{JOURNAL}</a>
<p>Edited by the faculty of Wisconsin Lutheran Seminary · Mequon, Wisconsin</p></div>
<nav aria-label="Footer">{link(root+"archive/", "Issue archive")}{link(root+"about/", "About the journal")}{link(SUBSCRIPTIONS, "Print subscriptions")}</nav>
</div></footer>{reader_scripts}</body></html>'''
    target = output / route
    target.mkdir(parents=True, exist_ok=True)
    (target / "index.html").write_text(html, encoding="utf-8")


def departments(issue):
    grouped = defaultdict(list)
    for item in issue.get("articles", []):
        grouped[item.get("department") or item.get("section") or "Articles"].append(item)
    return grouped


def issue_actions(issue):
    return resource_list([
        ("Download issue PDF", issue.get("pdf")), ("Read the issue online", issue.get("external_url")),
        ("Issue access", issue.get("access_url")), *source_links(issue)
    ])


def issue_spread(output, issue):
    """Set the digital cover beside an original leaf when the issue contains facsimiles."""
    volume, number = issue["volume"], issue["number"]
    title = issue_title(issue)
    folder = output / "issues" / slug(issue)
    plates = sorted(p for p in folder.glob("*/facsimiles/*") if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})
    leaf = (f'<img class="source-leaf" src="{e(plates[0].relative_to(output).as_posix())}" alt="">'
            if plates else '<span class="endpaper"></span>')
    caption = "Digital cover with original facsimile" if plates else "Digital cover"
    return (f'<figure class="cover-study"><div class="cover-stage" aria-hidden="true">{leaf}'
            '<div class="digital-cover"><div class="cover-geometry"></div><div class="cover-type">'
            '<span>Wisconsin Lutheran</span><b>Quarterly</b></div>'
            f'<div class="cover-folio"><i>{e(title)}</i><span>Vol. {e(volume)} &nbsp; / &nbsp; No. {e(number)}</span></div>'
            f'</div></div><figcaption><span>{caption}</span><span>{e(title)}</span></figcaption></figure>')


def reading_list(issue):
    records = list(issue.get("articles", []))
    if not records:
        return ""
    featured = records[:3]
    if not issue.get("pdf") and not any(x.get("html") or x.get("external_url") or x.get("pdf") for x in featured):
        reading = next((x for x in records[3:] if x.get("html") or x.get("external_url") or x.get("pdf")), None)
        if reading:
            featured[-1] = reading
    rows = []
    for item in featured:
        url = f'issues/{slug(issue)}/{slug(item)}/'
        names = ", ".join(authors(item))
        folios = pages_label(item)
        meta = " · ".join(filter(None, [names, folios]))
        rows.append(f'<li><a href="{e(navigation_url(url))}"><span>{e(item["title"])}</span><i class="angle-arrow" aria-hidden="true"></i></a>'
                    + (f'<p>{e(meta)}</p>' if meta else '') + '</li>')
    return ('<section class="feature-aside"><h2>In this issue</h2><ul class="highlights">'
            + "".join(rows) + '</ul></section>')


def display_date(issue):
    """Emphasize the year when the cover title is the normal season-and-year date."""
    title = issue_title(issue)
    year = str(issue["year"])
    if title.endswith(" " + year):
        return f'{e(title[:-len(year)].strip())} <i>{e(year)}</i>'
    return e(title)


def homepage(output, issues, base_url):
    if not issues:
        page(output, "", JOURNAL, "Browse issues and articles of the Wisconsin Lutheran Quarterly.",
             '<section class="intro"><h1>Issue archive</h1><p>Issues will appear here as they are added.</p></section>', "home", base_url=base_url)
        return
    issue = next((i for i in issues if i.get("pdf") or i.get("external_url")), issues[0])
    issue_url = f"issues/{slug(issue)}/"
    historical = issue.get("journal_title")
    history = f'<p class="feature-historical"><i>{e(historical)}</i></p>' if historical and historical != JOURNAL else ""
    description = issue.get("description", "")
    summary = f'<p class="feature-copy">{e(description)}</p>' if description else ""
    date = display_date(issue)
    feature = (f'<section class="feature"><div class="feature-lead"><p class="eyebrow">Featured issue</p>'
               f'<h1>{date}</h1>{history}<p class="feature-imprint">{e(imprint(issue))}</p>{summary}'
               f'{link(issue_url, "View issue contents", "button")}</div>{issue_spread(output, issue)}</section>')
    other = next((i for i in issues if i is not issue), None)
    archive = (f'<p class="archive-date">{link("issues/"+slug(other)+"/", issue_title(other))}</p>'
               f'<p>{e(imprint(other))}</p>' if other else '')
    resources = ('<aside class="archive-callout"><h2>From the archive</h2>' + archive + link("archive/", "Browse all issues", "text-action"))
    if (output / "style" / "reading.html").is_file():
        resources += '<div class="specimen-link">' + link("style/", "WLQ style specimen", "text-action") + '</div>'
    resources += '</aside>'
    lower = '<div class="home-resources">' + reading_list(issue) + resources + '</div>'
    page(output, "", JOURNAL, "Browse issues and articles of the Wisconsin Lutheran Quarterly.", feature + lower, "home", base_url=base_url)


def archive_page(output, issues, base_url):
    by_volume = defaultdict(list)
    for issue in issues:
        by_volume[(str(issue["year"]), str(issue["volume"]))].append(issue)
    sections = []
    for (year, volume), group in by_volume.items():
        rows = []
        for issue in sorted(group, key=sort_key):
            historical = issue.get("journal_title")
            rows.append(f'<li><a href="../issues/{slug(issue)}/index.html"><span class="archive-num">No. {e(issue["number"])}</span>'
                        f'<span>{e(issue_title(issue))}</span><span class="angle-arrow" aria-hidden="true"></span></a>'
                        + (f'<p>{e(historical)}</p>' if historical and historical != JOURNAL else '') + '</li>')
        sections.append(f'<section class="archive-volume"><div><h2>{e(year)}</h2><p class="eyebrow">Volume {e(volume)}</p></div>'
                        f'<ul>{"".join(rows)}</ul></section>')
    intro = '<div class="intro"><h1>Issue archive</h1><p>Browse published records by year and volume.</p></div>'
    page(output, "archive", "Issue archive", "The issue catalogue of the Wisconsin Lutheran Quarterly.",
         intro + ("".join(sections) or "<p>No issues have been added yet.</p>"), "archive", base_url=base_url)


def about_page(output, base_url):
    specimen = ""
    if (output / "style" / "reading.html").is_file():
        specimen = ('<section><h2>Publication design</h2><div><p>See how the journal’s reading design carries across screen, print, and editable formats.</p>'
                    + resource_list([("View the WLQ style specimen","../style/")]) + '</div></section>')
    main = f'''<div class="intro"><h1>About the journal</h1><p><i>{JOURNAL}</i> is edited by the faculty of Wisconsin Lutheran Seminary and published four times a year by Northwestern Publishing House.</p></div>
    <div class="about-rows">
    <section><h2>For readers</h2><div><p>Use the issue archive to find articles, reviews, and their original print pages. Individual records link to available reading copies. AtlaSerials PLUS also provides full text through participating libraries.</p>
    {resource_list([("Browse the issue archive","../archive/"),("AtlaSerials PLUS",ATLA)])}</div></section>
    <section><h2>Print subscriptions</h2><div><p>Northwestern Publishing House handles subscriptions and single-copy orders.</p>
    {resource_list([("Subscriptions and single issues",SUBSCRIPTIONS)])}</div></section>
    <section><h2>For contributors</h2><div><p>Consult the journal’s submission guidelines before sending an article or review. The Seminary lists the editors and the address for editorial correspondence.</p>
    {resource_list([("Submission guidelines (PDF)",SUBMISSIONS),("Editorial contacts at the Seminary",WLS)])}</div></section>
    <section><h2>Journal titles</h2><div><p>The journal appeared as <i>Theologische Quartalschrift</i> from 1904 through 1946 and as <i>Quartalschrift</i> from 1947 through 1959. It has appeared under its current title since 1960.</p>
    {resource_list([("Publication history and indexes",WLS)])}</div></section>{specimen}</div>'''
    page(output, "about", "About the journal", "Editorial information, subscriptions, and resources for readers and contributors.", main, "about", base_url=base_url)


def style_page(output, base_url):
    directory = output / "style"
    if not (directory / "reading.html").is_file():
        return
    formats = [
        ("Read the specimen (HTML)", "reading.html"),
        ("Word document (.docx)", "edition.docx"),
        ("Print PDF", "edition.pdf"),
        ("Markdown text", "edition.md"),
        ("EPUB ebook", "edition.epub"),
        ("TEI source (XML)", "source.xml"),
    ]
    links = resource_list([(label, name) for label, name in formats if (directory / name).is_file()])
    source = directory / "source.xml"
    sample = ""
    if source.is_file():
        ns = {"t": "http://www.tei-c.org/ns/1.0"}
        tree = ElementTree.parse(source)
        title = tree.find(".//t:titleStmt/t:title", ns)
        paragraph = tree.find(".//t:body//t:p", ns)
        if title is not None and paragraph is not None:
            sample = ('<div class="specimen-excerpt"><p class="eyebrow">Reading specimen</p>'
                      f'<h2><i>{e("".join(title.itertext()))}</i></h2><p>{e(" ".join("".join(paragraph.itertext()).split()))}</p>'
                      + link("reading.html", "Continue reading", "text-action") + '</div>')
    main = (f'<div class="crumb">{link("../about/", "About the journal")}</div>'
            '<div class="intro"><h1>WLQ style specimen</h1><p>Read an original essay in the Quarterly’s Folio design or compare it across the five publication formats.</p></div>'
            f'<div class="specimen-layout">{sample}<section class="specimen-formats"><h2>Read or download</h2>{links}</section></div>')
    page(output, "style", "WLQ style specimen", "An original specimen of the WLQ publication design in five formats, with TEI source.", main, base_url=base_url)


def availability(issue, item):
    """Return a direct text link for an external reading, or a local availability label."""
    if item.get("html") and not urlsplit(item["html"]).scheme:
        return "HTML full text"
    external = item.get("html") or item.get("external_url")
    if external:
        return (f'<a href="{e(href(external))}" aria-label="{e(item["title"])} — full text on another site">'
                'Full text on another site</a>')
    if item.get("pdf") or issue.get("pdf"):
        return "Print PDF"
    return "Catalogue record"


def contents(issue):
    toc = []
    for index, (name, items) in enumerate(departments(issue).items(), 1):
        rows = []
        for item in items:
            byline = ", ".join(authors(item))
            label = pages_label(item)
            rows.append(f'<li><div>{link(slug(item)+"/", item["title"])}' + (f'<p>{e(byline)}</p>' if byline else '')
                        + '</div><div class="entry-access">' + (f'<span class="folio">{e(label)}</span>' if label else '')
                        + f'<span class="access-label">{availability(issue, item)}</span></div></li>')
        toc.append(f'<section id="section-{index}" class="contents-group"><h3>{e(name)}</h3><ol>{"".join(rows)}</ol></section>')
    return '<h2 class="contents-label" id="contents">Contents</h2>' + "".join(toc) if toc else ""


def issue_page(output, issue, base_url):
    title, history = issue_title(issue), issue.get("journal_title")
    upper = f'<div class="crumb">{link("../../archive/", "Issue archive")}</div>'
    intro = (f'<header class="issue-heading"><p class="eyebrow">{e(imprint(issue))}</p><h1>{display_date(issue)}</h1>'
             + (f'<p class="historical">{e(history)}</p>' if history and history != JOURNAL else '') + '</header>')
    description = issue.get("description", "")
    summary = f'<p class="summary">{e(description)}</p>' if description else ""
    rights = f'<p class="rights">{e(issue["rights"])}</p>' if issue.get("rights") else ""
    access = issue_actions(issue)
    sidebar = '<aside class="issue-aside"><h2>Issue information</h2>'
    sidebar += f'<dl><dt>Volume</dt><dd>{e(issue["volume"])}</dd><dt>Number</dt><dd>{e(issue["number"])}</dd><dt>Year</dt><dd>{e(issue["year"])}</dd></dl>{access}{rights}</aside>'
    extra = issue.get("contents_note") or issue.get("note")
    notes = f'<p class="issue-note">{e(extra)}</p>' if extra else ""
    toc = contents(issue) or '<h2 class="contents-label">Issue record</h2><p>Individual contributions have not yet been catalogued here.</p>'
    main = upper + intro + f'<div class="issue-layout"><div class="contents">{summary}{toc}{notes}</div>{sidebar}</div>'
    page(output, "issues/"+slug(issue), title, description or f"{JOURNAL}, {imprint(issue)}, {title}.", main, base_url=base_url)


def citation(issue, item):
    periodical = e(issue.get("journal_title") or JOURNAL)
    names = ", ".join(authors(item))
    attribution = e(names) + ("" if names.endswith(".") else ".") + " " if names else ""
    title = str(item["title"])
    title = title if title.endswith((".", "?", "!")) else title + "."
    pub_date = " ".join(str(issue[k]) for k in ("season", "year") if issue.get(k))
    folio = pages(item)
    return (f'{attribution}“{e(title)}” <i>{periodical}</i> {e(issue["volume"])}, '
            f'no. {e(issue["number"])} ({e(pub_date)})' + (f': {e(folio)}' if folio else '') + '.')


def article_meta(issue, item, article_base):
    fields = [("citation_title",item["title"]), ("citation_journal_title",issue.get("journal_title") or JOURNAL),
              ("citation_publication_date",issue["year"]), ("citation_volume",issue["volume"]), ("citation_issue",issue["number"])]
    fields.extend(("citation_author", person) for person in authors(item))
    issn = issue.get("issn") or (ISSN if issue.get("journal_title", JOURNAL) == JOURNAL else "")
    fields += [("citation_issn", issn), ("citation_firstpage",item.get("page_start")),
               ("citation_lastpage",item.get("page_end")), ("citation_doi",item.get("doi"))]
    if item.get("pdf"):
        address = urljoin(article_base, href(item["pdf"]))
        if urlsplit(address).netloc:
            fields.append(("citation_pdf_url",address))
    return "".join(f'<meta name="{key}" content="{e(val)}">' for key,val in fields if val not in (None, ""))


def article_page(output, issue, item, pos, base_url):
    title, issue_name = item["title"], issue_title(issue)
    group = item.get("department") or item.get("section") or "Articles"
    byline = ", ".join(authors(item))
    route = f'issues/{slug(issue)}/{slug(item)}'
    crumbs = f'<div class="crumb">{link("../../../archive/", "Issue archive")}<span aria-hidden="true">/</span>{link("../",issue_name)}</div>'
    head = (f'<header class="article-heading"><p class="eyebrow">{e(group)}</p><h1>{e(title)}</h1>'
            + (f'<p class="byline">{e(byline)}</p>' if byline else '') + f'<p class="article-imprint">{e(imprint(issue))} / {e(issue_name)}'
            + (f' <span>·</span> {e(pages_label(item))}' if pages(item) else '') + '</p></header>')
    reading = load_reading(output / route, item.get("html", ""), item.get("language") or issue.get("language") or "en")
    resources_id = reading.available_id("article-downloads")
    citation_id = reading.available_id("article-citation")
    if reading.body:
        head += (f'<nav class="article-shortcuts" aria-label="Article tools">{link("#"+resources_id, "Other formats")}'
                 f'{link("#"+citation_id, "Cite this article")}</nav>')
    html_label = "Standalone HTML" if reading.body else "Read article (HTML)"
    access = [(html_label, item.get("html")), ("Read article online",item.get("external_url")), ("Download article PDF",item.get("pdf"))]
    access.extend(item.get("downloads", {}).items())
    if issue.get("pdf"):
        access.append(("View in issue PDF", issue_pdf_for_article(issue, item)))
    doi = str(item.get("doi") or "")
    if doi:
        access.append(("DOI " + doi.removeprefix("https://doi.org/"), doi if doi.startswith("https://doi.org/") else "https://doi.org/"+doi))
    if item.get("access_url"):
        access.append(("Article access", item["access_url"]))
    access.extend(source_links(item))
    resources = resource_list(access)
    body = ""
    if item.get("abstract"):
        body += f'<section><h2>Abstract</h2><p>{e(item["abstract"])}</p></section>'
    if item.get("note"):
        body += f'<section><h2>Editorial note</h2><p>{e(item["note"])}</p></section>'
    if resources:
        label = "Other formats and sources" if reading.body else "Reading &amp; downloads"
        body += f'<section id="{resources_id}"><h2>{label}</h2>{resources}</section>'
    else:
        body += f'<section><h2>Access</h2><p>This catalogue entry identifies the article in print. {link("../", "See issue information")} for availability.</p></section>'
    body += f'<section id="{citation_id}"><h2>Cite this article</h2><p class="citation">{citation(issue,item)}</p></section>'
    nav = []
    for index,label in ((pos-1,"Previous"),(pos+1,"Next")):
        if 0 <= index < len(issue["articles"]):
            target = issue["articles"][index]
            nav.append(f'<a class="{label.lower()}" href="../{slug(target)}/index.html"><small>{label} article</small>{e(target["title"])}</a>')
    adjacent = '<nav class="adjacent" aria-label="Adjacent articles">'+"".join(nav)+'</nav>' if nav else ""
    article_base = urljoin(base_url.rstrip("/")+"/",route+"/") if base_url else ""
    meta = article_meta(issue,item,article_base)
    page(output,route,title,f"{title}. {issue_name}. {JOURNAL}.",crumbs+head+reading.body+'<div class="article-body">'+body+'</div>'+adjacent,
         metadata=meta, base_url=base_url, main_id=reading.available_id("main"),
         reader_styles=reading.styles, reader_scripts=reading.scripts)


def sort_key(issue):
    return (int(issue["year"]), int(issue["volume"]), int(issue["number"]), SEASONS.get(str(issue.get("season","")).lower(),-1))


def write_site(output: Path, issues: list[dict], base_url: str | None = None):
    """Write journal pages into the output tree, alongside any supplied issue assets."""
    output = Path(output)
    base_url = (base_url or os.environ.get("WLQ_BASE_URL") or "").strip()
    if base_url and (urlsplit(href(base_url)).scheme not in {"http","https"} or not urlsplit(base_url).netloc):
        raise ValueError("WLQ_BASE_URL must be an absolute HTTP(S) URL")
    ordered = sorted(issues, key=sort_key, reverse=True)
    copytree(ASSETS, output/"assets", dirs_exist_ok=True)
    homepage(output, ordered, base_url)
    archive_page(output, ordered, base_url)
    about_page(output, base_url)
    style_page(output, base_url)
    for issue in ordered:
        issue_page(output, issue, base_url)
        for position, article in enumerate(issue.get("articles", [])):
            article_page(output, issue, article, position, base_url)
