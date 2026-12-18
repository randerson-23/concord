"""RoE pages and RoE files in the library (item 34, D42)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_roe import _header_trailer_pdf
from test_tables import _two_message_pdf

from concord.cli import main
from concord.library import LibraryEntry, render_library, write_library
from concord.pdf import read_pdf
from concord.roe import build_roe, write_roe_orchestra
from concord.roe_diff import roe_from_pages
from concord.roe_site import element_counts, is_user_defined, render_roe_site
from concord.verify import fold

ID = "doc"
FIXTURE = Path(__file__).parent / "fixtures" / "fixatdl" / "example_broker.xml"


@pytest.fixture
def spec(tmp_path: Path):
    return roe_from_pages(read_pdf(_two_message_pdf(tmp_path)), ID)


def test_index_messages_fields_and_code_sets(spec) -> None:
    files = render_roe_site(spec)
    wanted = {"index.html", "style.css", "fields.html", "codesets.html"}
    wanted |= {"messages/newordersingle.html", "messages/ordercancelrequest.html"}
    assert set(files) >= wanted
    index = files["index.html"]
    assert "2 messages" in index and f"{len(spec.fields)} fields" in index
    assert 'href="messages/newordersingle.html"' in index and "<code>D</code>" in index
    page = files["messages/newordersingle.html"]
    for tag in (11, 38, 109, 7001, 54):
        assert f'href="../fields.html#t{tag}"' in page
    assert "required" in page and "conditional" in page
    fields = files["fields.html"]
    assert 'id="t7001"' in fields and "user-defined" in fields
    assert not is_user_defined(11) and is_user_defined(7001) and is_user_defined(20059)


def test_every_quote_appears_on_its_page(tmp_path: Path) -> None:
    import html

    pages = read_pdf(_two_message_pdf(tmp_path))
    spec = roe_from_pages(pages, ID)
    text = {p.number: fold(p.text) for p in pages}
    shown = 0
    for name, page in render_roe_site(spec).items():
        for number, quote in re.findall(r"p\.(\d+)</span> <q>(.*?)</q>", page, re.S):
            assert fold(html.unescape(quote)) in text[int(number)], (name, quote)
            shown += 1
    assert shown >= len(spec.fields)  # at least one quote for every field


def test_header_trailer_codes_and_links(tmp_path: Path) -> None:
    spec = roe_from_pages(read_pdf(_header_trailer_pdf(tmp_path)), ID)
    files = render_roe_site(spec)
    assert "components.html" in files
    assert 'id="header"' in files["components.html"] and 'id="trailer"' in files["components.html"]
    message = files["messages/newordersingle.html"]
    assert 'href="../components.html#header"' in message and "#trailer" in message
    codes = files["codesets.html"]
    assert 'id="t40"' in codes and "Market" in codes and "Limit" in codes


def test_a_quote_with_script_is_escaped(spec) -> None:
    spec.fields[38].citation = spec.fields[38].citation.model_copy(
        update={"quote": '<script>alert("x")</script> & more'}
    )
    page = "".join(render_roe_site(spec).values())
    assert "<script>" not in page
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; more" in page


def test_output_is_byte_identical(spec, tmp_path: Path) -> None:
    again = roe_from_pages(read_pdf(_two_message_pdf(tmp_path / "..")), ID)
    assert render_roe_site(spec) == render_roe_site(again)


def test_library_lists_algo_specs_and_roe_files_in_two_sections(spec, tmp_path: Path) -> None:
    from concord.cli import _load

    entry = LibraryEntry(_load(str(FIXTURE)))
    files = render_library([entry], [spec])
    index = files["index.html"]
    assert "<h2>Providers</h2>" in index and "<h2>Rules of engagement</h2>" in index
    cited, total = element_counts(spec)
    assert cited == total > 0
    assert f"<td>{cited} / {total} cited</td>" in index
    assert 'href="roe-doc/index.html"' in index
    assert "roe-doc/messages/newordersingle.html" in files
    assert render_library([entry], [spec]) == files  # deterministic
    only_roe = render_library([], [spec])["index.html"]
    assert "Rules of engagement" in only_roe
    write_library([entry], tmp_path / "lib", [spec])
    assert (tmp_path / "lib" / "roe-doc" / "fields.html").is_file()


def test_cli_site_library_and_tables_site(tmp_path: Path, capsys) -> None:
    pdf = _two_message_pdf(tmp_path)
    roe = tmp_path / "roe.xml"
    pages = tmp_path / "pages"
    args = ["tables", str(pdf), "--source-id", ID, "--dict-dir", str(tmp_path / "none")]
    args += ["--to", "orchestra", "--roe-out", str(roe), "--site", str(pages)]
    assert main(args) == 0
    assert (pages / "index.html").is_file() and (pages / "messages").is_dir()
    capsys.readouterr()
    out = tmp_path / "site"
    assert main(["site", str(roe), str(out)]) == 0
    assert (out / "fields.html").read_bytes() == (pages / "fields.html").read_bytes()
    assert main(["site", str(roe), str(out), "--diff", str(roe)]) == 1
    assert "--diff is not available" in capsys.readouterr().err
    lib = tmp_path / "lib"
    assert main(["library", str(lib), str(FIXTURE), str(roe)]) == 0
    index = (lib / "index.html").read_text(encoding="utf-8")
    assert "Rules of engagement" in index and "Providers" in index
    assert write_roe_orchestra(build_roe([], ID)).startswith(b"<?xml")  # an empty RoE still writes
