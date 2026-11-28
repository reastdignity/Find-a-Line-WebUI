"""
The docs' lists of the data sources and their credits, generated from the catalogue (sources/catalogue/).

Rewrites the "Data sources" table of docs/data.md (between `<!-- sources-table:start -->` and
`<!-- sources-table:end -->`, from each source's `listing`), the credits table of its "Credits and licences" section
(between `<!-- credits-table:start -->` and `<!-- credits-table:end -->`: every credit of the
sources and their layers word for word once, and the water body mask's) and the ids in the
`--source` row of the options table of docs/command-line.md (between `<!-- source-ids:start -->`
and `<!-- source-ids:end -->`, inside the cell: markers on lines of their own would break the table).
tests/test_catalogue.py::test_docs_list_every_source fails while a file is out of date.

    uv run tools/source_docs.py           # rewrite the two files
    uv run tools/source_docs.py --check   # exit 1 if one is out of date
"""

import argparse
import dataclasses
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import sources as src  # noqa: E402

TABLE = ("<!-- sources-table:start -->", "<!-- sources-table:end -->")
CREDITS = ("<!-- credits-table:start -->", "<!-- credits-table:end -->")
IDS = ("<!-- source-ids:start -->", "<!-- source-ids:end -->")


def _gaps(source) -> str:
    """The sources that fill gaps on land: the neighbours at the border, then the fallbacks."""
    steps = [f"{', '.join(f'`{n}`' for n in source.neighbours)} at the border"] if source.neighbours else []
    return ", then ".join(steps + [f"`{f}`" for f in source.fallbacks]) or "–"


def table() -> str:
    """The "Data sources" table: a row per source in the order --source auto tries them, and one
    for --elevation-file."""
    rows = ["| `--source` | Where | `auto` | Terrain (DTM) | Surface (DSM, trees/buildings) | Orthophoto (cached) "
            "| Resolution | Gaps from |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for sid, source in src.SOURCES.items():
        where, terrain, surface, ortho = source.listing
        auto = ", ".join(code.upper() for code in source.countries) or "–"
        rows.append(f"| `{sid}` | {where} | {auto} | {terrain} | {surface} | {ortho} "
                    f"| {source.default_resolution:g} m | {_gaps(source)} |")
    # choose_source makes a Source of --elevation-file with the default fallback
    fallback = next(f.default for f in dataclasses.fields(src.Source) if f.name == "fallback")
    rows.append(f"| `files` | your files | – | `--elevation-file` | `--surface-file` (optional) | – "
                f"| the file's | `{fallback}` |")
    return "\n".join(rows)


def ids() -> str:
    """The values of --source."""
    return ", ".join(f"`{sid}`" for sid in ["auto", *src.SOURCES, "files"])


def cell(text: str) -> str:
    """Plain text as one Markdown table cell that shows it as it is: `|` and Markdown's marks escaped, an
    underscore only at a word's edge (inside a word or a URL it marks nothing, and a backslash would break
    the URL's link), an entity-like `&` written as `&amp;`, line breaks as <br>."""
    def marks(part: str) -> str:
        part = re.sub(r"([\\`*\[\]<>|])", r"\\\1", part)
        part = re.sub(r"(?<!\w)_|_(?!\w)", r"\\_", part)
        return re.sub(r"&(?=#?\w+;)", "&amp;", part)

    # An address is written as an autolink, <https://...>: a bare one is linked up to the next space, so through a
    # full-width bracket and the words after it (the Japanese credits: "（https://...）、CC BY 4.0"). Punctuation
    # after it stays outside; an address holding a character an autolink or a cell cannot hold stays plain text
    parts, at = [], 0
    for found in re.finditer(r"https?://[!-~]+", text):
        url = found.group().rstrip(".,;:!?'\"")
        while url.endswith((")", "]", "}")) and url.count(url[-1]) > url.count({")": "(", "]": "[", "}": "{"}[url[-1]]):
            url = url[:-1].rstrip(".,;:!?'\"")
        if re.search(r"[\\`<>|]", url):
            continue
        parts += [marks(text[at:found.start()]), f"<{url}>"]
        at = found.start() + len(url)
    parts.append(marks(text[at:]))
    return re.sub(r"\r\n|\r|\n", "<br>", "".join(parts))


def credits():
    """Every credit of the catalogue, word for word once, in the catalogue's order, with the ids of the sources
    that carry it: each source's credits and its layers' own, then the water body mask's, which the water
    filling records and no source carries (none of them). The about page of web.py reads the same credits (inline
    there; importing web would bring the web app) but lists one per dataset name (Credit.data), this table one per
    whole credit: the same list while no two credits share a name, which the test holds."""
    users = {}
    for sid, source in src.SOURCES.items():
        layers = tuple(layer.credit for layer in (source.nmt, source.nmpt)
                       if layer is not None and layer.credit is not None)
        for credit in source.credits + layers:
            users.setdefault(credit, [])
            if sid not in users[credit]:
                users[credit].append(sid)
    users.setdefault(src.WATER_MASK_CREDIT, [])
    return list(users.items())


def credits_table() -> str:
    """The credits table: a row per credit of credits(), with the notice its licence asks to be shown and what
    more it asks (Credit.notice) after a line break, the year of a run (sources.YEAR) as sources.YEAR_TEXT, as
    the about page shows it where no run exists."""
    rows = ["| `--source` | Where | Dataset | Notice | Licence |", "| --- | --- | --- | --- | --- |"]
    for credit, sids in credits():
        wheres = []
        for sid in sids:
            source = src.SOURCES[sid]
            where = source.listing.where if source.listing else ", ".join(c.upper() for c in source.countries)
            if where and where not in wheres:
                wheres.append(where)
        notice = "\n".join(src.dated(text, src.YEAR_TEXT) for text in (credit.attribution, credit.notice) if text)
        licence = f"[{cell(credit.licence)}]({credit.url})" if credit.url.startswith("https://") \
            else cell(credit.licence)
        rows.append(f"| {', '.join(f'`{sid}`' for sid in sids) or '–'} "
                    f"| {'; '.join(wheres) or 'anywhere (the water filling)'} | {cell(credit.data)} | {cell(notice)} "
                    f"| {licence} |")
    return "\n".join(rows)


# The generated parts: the file (from the repository's root), its markers, the content, a block of lines or not
PARTS = (("docs/data.md", TABLE, table, True),
         ("docs/data.md", CREDITS, credits_table, True),
         ("docs/command-line.md", IDS, ids, False))
FILES = tuple(dict.fromkeys(name for name, *_ in PARTS))


def _between(name: str, text: str, markers, content: str, block: bool) -> str:
    start, end = markers
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    # each marker once: a start marker pasted twice would have everything from the first one replaced
    if text.count(start) != 1 or text.count(end) != 1 or len(pattern.findall(text)) != 1:
        raise SystemExit(f"{name} must hold {start} ... {end} once")
    inner = f"\n{content}\n" if block else content
    return pattern.sub(lambda _: start + inner + end, text)


def render(name: str, text: str) -> str:
    """The text of the file `name` (one of FILES) with its generated parts rewritten."""
    for part, markers, content, block in PARTS:
        if part == name:
            text = _between(name, text, markers, content(), block)
    return text


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="only check; exit 1 if a file is out of date")
    args = parser.parse_args(argv)
    stale = 0
    for name in FILES:
        path = os.path.join(HERE, *name.split("/"))
        # the file's own line endings are kept (CRLF in a Windows checkout, LF in the repository): read and
        # written as they are, never by the system's default
        with open(path, encoding="utf-8", newline="") as f:
            raw = f.read()
        eol = "\r\n" if "\r\n" in raw else "\n"
        text = raw.replace("\r\n", "\n")
        new = render(name, text)
        if new == text:
            continue
        if args.check:
            print(f"{name} is out of date: run `uv run tools/source_docs.py`")
            stale = 1
        else:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(new.replace("\n", eol))
            print(f"{name} rewritten")
    return stale


if __name__ == "__main__":
    from progress import utf8_output
    utf8_output()  # redirected output in UTF-8, not the Windows code page (no "²" there)
    sys.exit(main())
