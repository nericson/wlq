# Wisconsin Lutheran Quarterly

[Read the journal](https://nericson.github.io/wlq/) · [Issue archive](https://nericson.github.io/wlq/archive/) · [WLQ typesetting specimen](https://nericson.github.io/wlq/style/)

This is a static issue and article publication site for *Wisconsin Lutheran Quarterly*. Each issue has a contents page, each contribution has a stable, citable address, and the publication record states the source and access arrangements. Selecting a locally transcribed article in the contents opens its complete HTML text, including notes and print-page references. The contents label any contribution for which only an external reading or catalogue record is available. Historical titles are preserved. The homepage features the most recent issue with a complete reading copy. Official subscriptions are available through Northwestern Publishing House.

## Publish an issue

1. Start an issue with `python publish.py init --volume 125 --number 2 --year 2028 --season Spring`. Edit the new issue record. Use `--issues-dir PATH` to prepare confidential work outside the public checkout.
2. Install the pinned engine below when building the archive, which includes TEI articles. Add approved issue or article PDFs, external records, or TEI source. Check the record with `python publish.py check` and preview with `python publish.py build --include-drafts`, then `python publish.py serve`. When working in a separate directory, give its path to both check and build.
3. When cleared for release, place the approved files in the public issue directory, set `publish` to `true`, and merge the reviewed changes to `main`. GitHub Actions tests and builds the journal, renders its specimen and TEI contributions, and deploys the result to GitHub Pages.

[Editor’s publishing guide](docs/publishing.md) · [WLQ Folio design specification](https://github.com/nericson/editions/blob/main/docs/wlq-folio.md)

## Reproduce the typesetting

Records, external links, and editorially prepared downloads can be built with Python 3.12 on macOS or Linux. The journal’s five-format typesetting uses a pinned revision of the [Editions TEI/OPM publisher](https://github.com/nericson/editions). To generate the public design specimen or article formats locally, run these commands from this checkout in a virtual environment.

```sh
git clone https://github.com/nericson/editions.git .editions-engine
git -C .editions-engine checkout "$(cat editions-revision.txt)"
python -m pip install -r .editions-engine/requirements.txt
python publish.py build --with-style --engine .editions-engine
python publish.py serve
```

For a TEI contribution, place `source.xml` and `edition.toml` together in its article directory, set the manifest theme to `wlq-folio`, and add `"tei": "source.xml"` to the article record. The Folio theme uses Spectral for reading text, Source Sans 3 for navigational type, and Midnight Blue with a Seminary Red accent. An existing manifest may select `wlq` to reproduce the earlier Schoolbook setting. The supplied print PDF can remain the edition of record alongside the retypeset PDF. See [the specimen source and manifest](style/) for a complete example.
