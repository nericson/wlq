# Publishing a journal issue

The journal uses an issue record to populate the home page, volume archive, table of contents, and individual article pages. Volume and number identify the issue. Each article keeps a stable URL based on its slug. Selecting a title opens its full reading text whenever the issue supplies TEI or local HTML. Its original print pagination, citation, and downloads remain available on that same page.

## Start an issue

Work in a local clone. Create a branch for the issue and run the publication CLI from the repository root. Replace the example volume, year, and season with the issue's actual imprint.

```sh
git switch -c issue/125-2
python publish.py init --volume 125 --number 2 --year 2028 --season Spring
```

Open the newly created `issues/125-2/issue.json`. Keep the generated directory name and the manifest's `slug` in agreement. The initial `publish` flag is `false`. Take the season, year, volume, number, and department labels from the printed issue. Enter contributions in the order they appear. Credit a reviewer as reviewer of the book, independently of its author. Use the article title and author spelling that appear in the contribution, checking the table of contents for inconsistencies.

These two fictional contributions illustrate a group of articles followed by a departmental item.

```json
"articles": [
  {
    "slug": "evidence-at-the-margin",
    "title": "Evidence at the Margin",
    "author": "Mara Hale",
    "department": "Articles",
    "page_start": 5,
    "page_end": 18
  },
  {
    "slug": "a-parish-register",
    "title": "A Parish Register",
    "author": "Jon Bell",
    "department": "News and Comments",
    "page_start": 19,
    "page_end": 22
  }
]
```

## Choose the materials to release

| Material available | How to record it |
| --- | --- |
| Bibliographic record | Supply the article metadata. Use `record_url` for a catalogue entry and `access_url` for a subscription or library service. An issue-level `sources` list accepts objects with `title` and `url`. |
| Full text on another site | Supply the article's `external_url`. Use a direct stable link to the identified contribution and distinguish an index record or subscription service from a freely readable text. |
| Approved full-issue PDF | Put the file beside the issue manifest and set its `pdf` field to the filename. Articles with printed page numbers can open the correct location in the issue. |
| Approved article PDF or standalone HTML | Put the file in `issues/<issue-slug>/<article-slug>/`. Set that article's `pdf` or `html` to a path relative to that directory. Keep published PDF or HTML filenames stable when correcting the issue. |
| Additional reading formats | The article's `downloads` object pairs the reader-facing label with the local file or the publisher's URL, for example `{"Author’s PDF": "https://journal.example/articles/register.pdf"}`. |
| TEI source | Place `source.xml` and `edition.toml` together in the article directory. Set the article's `tei` to `"source.xml"` and the TOML manifest's `theme` to `"wlq-folio"`. The original design specimen in `style/` supplies a complete example. |

Use printed page numbers in `page_start` and `page_end`. PDF viewers count the front cover and other unnumbered sheets. If printed page 5 occupies the seventh PDF page, the issue-level `pdf_page_offset` is `2`. An article's `pdf_page` sets its precise physical start in the PDF when pagination varies within the issue. Open at least two articles in a PDF viewer to check alignment.

A release built solely from records, links, and existing files needs Python 3.12 on Linux or macOS. For TEI, check out the Editions revision in `editions-revision.txt`, install its `requirements.txt`, and pass its directory to the build. For example, with that checkout beside the journal repository, run `python publish.py build --include-drafts --engine ../editions`. The `EDITIONS_ENGINE` environment variable also accepts this path. Add `--with-style` to include the journal's original style specimen, as the Pages deployment does.

When releasing a TEI article, set `publish = true` in its `edition.toml` as well as clearing the issue record. The TEI build supplies HTML, Word, PDF, Markdown, EPUB, and source XML on the article page. If the article record already specifies a print PDF, readers can also download the new typeset PDF. For standalone HTML that needs images or styles, list the relative paths of those files in the article's `assets` array. Unlisted working files stay out of the build.

For a contribution with multiple authors, supply an `authors` array in byline order. Each author appears separately in the page's citation metadata. Historical records can set `journal_title` to the title under which the issue appeared. Leave unavailable article page numbers blank.

## Publish a full HTML article

For a TEI article, the publisher places the generated transcription, notes, and facsimile controls directly on its article page. For an article already transcribed in HTML, set its `html` field to `reading.html` and place that file in the article directory. The static site includes its paragraphs in the page source, so readers can search, select, copy, and navigate the text with JavaScript disabled.

In a standalone HTML file, mark the contribution as shown below. Place the standalone title and byline before the marked article. The journal supplies them from the issue record when it builds the canonical page.

```html
<article data-reading-body lang="en">
  <p>The main reading begins here.<sup><a id="ref-1" href="#note-1">1</a></sup></p>
  <h2>Notes</h2>
  <ol><li id="note-1">A source citation. <a href="#ref-1">Return to text</a></li></ol>
</article>
```

Keep the article’s subheadings, quotations, original languages, tables, figures, and note links inside the marked element. Use the actual article language in `lang` and mark Hebrew passages with appropriate `lang` and `dir` attributes. Existing standalone files with an `article` or `main` element can use that container automatically. Use a marked container when the standalone page has separate site navigation or publisher furniture.

The journal styles body text, tables and notes. If a layout needs custom rules, add `data-reading-style` to a stylesheet link or style element and scope its rules to the reading text. Declare any local stylesheets and illustrations in the article’s `assets` list. Editors can link externally hosted text with `external_url` and identify subscription or catalogue access using the separate access fields.

## Preview and release

```sh
python publish.py check
python publish.py build --include-drafts
python publish.py serve
```

Open the printed local address. Follow the home page, issue, and article links. Inspect a multi-page article, the first item in each department, a book review credit, and the first and last printed page references. For articles converted from TEI, inspect the Hebrew or Greek text, note calls, and bibliography in the generated renditions.

A draft preview is local. Files pushed to a public GitHub repository are publicly retrievable even when the journal build excludes them. Keep production proofs, subscription-only files, and embargoed copy outside the public checkout until their intended release. Public records can link to the publisher or subscription service.

Set the issue's `publish` to `true` when the issue is ready. Rebuild without the draft option, which removes draft-only pages from the output. Run the publication checks, commit the approved source and release files, and open a pull request.

```sh
python publish.py check
python publish.py build
python -m unittest discover -s tests -v
git status --short
```

After the reviewed change is merged into `main`, GitHub Actions builds and deploys the site. Open the archive and the issue through the live address. Follow an article citation and download or open its published text. Generated files under `_site/` can also be served by a conventional static host.

## Corrections

Keep the original issue and article slugs when correcting metadata or replacing files. Verify printed and PDF page references after a file replacement. A later correction follows the same branch, review, and deployment process. If a change made the wrong material visible, revert the source change and rebuild. A public repository's history and previous downloads may still contain files published earlier.
