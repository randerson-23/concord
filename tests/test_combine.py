"""Combine one broker's one-strategy documents into one spec (item 51, D64)."""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest
from test_app_server import BOUNDARY, HOST, PORT, TOKEN, algo_pdf, get, post

from concord.app_server import handle
from concord.cli import main
from concord.combine import CombineError, combine_specs
from concord.ir import AlgoSpec
from concord.spec_folder import combine_documents, spec_from_document

HEAD = "<tr><th>Tag</th><th>Name</th><th>Type</th><th>Req</th><th>Mut</th><th>Description</th></tr>"


def page(key: str, params: list[tuple[int, str, str]], tag: int = 76) -> str:
    rows = "".join(
        f"<tr><td>{t}</td><td>{n}</td><td>{ty}</td><td>N</td><td>Y</td><td>{n} setting</td></tr>"
        for t, n, ty in params
    )
    return f"""<html><head><title>{key} Algorithm</title></head><body>
<h1>{key} Algorithm</h1>
<h2>Standard order parameters</h2>
<table>{HEAD}
<tr><td>{tag}</td><td>BrokerID</td><td>String</td><td>Y</td><td>N</td>
<td>"{key}" (Deployment key of algo strategy)</td></tr>
<tr><td>38</td><td>OrderQty</td><td>Qty</td><td>Y</td><td>Y</td><td>Order quantity</td></tr>
</table>
<h2>Algorithm parameters</h2>
<table>{HEAD}{rows}</table></body></html>"""


BASE = [(6002, "StartTime", "UTCTimestamp"), (6003, "MaxPct", "Percentage")]


@pytest.fixture
def docs(tmp_path: Path) -> dict[str, Path]:
    src = {
        "a": page("VWAP", BASE),
        "b": page("TWAP", [(6010, "Slices", "Int")]),
        "c": page("VWAP", [(6002, "StartTime", "UTCTimestamp"), (6004, "MinPct", "Percentage")]),
        "empty": "<html><body><p>Simulator. No tables.</p></body></html>",
        "other": page("ICEBERG", [(6020, "Display", "Qty")], tag=847),
    }
    out = {}
    for k, v in src.items():
        out[k] = tmp_path / f"{k}.html"
        out[k].write_text(v, encoding="utf-8")
    return out


def spec_of(path: Path) -> AlgoSpec:
    return spec_from_document(path, f"deltix-{path.stem}").spec


def test_three_documents_give_two_strategies_and_one_conflict(docs: dict[str, Path]) -> None:
    specs = [spec_of(docs[k]) for k in "abc"]
    result = combine_specs(specs, name="Deltix")
    spec = result.spec
    assert [s.wire_value for s in spec.strategies] == ["TWAP", "VWAP"]
    assert spec.provider == "Deltix"
    assert spec.strategy_identifier_tag == 76
    assert [s.id for s in spec.sources] == ["deltix-a", "deltix-b", "deltix-c"]
    vwap = spec.strategy("VWAP")
    assert [p.name for p in vwap.parameters] == ["StartTime", "MaxPct"]  # the first source wins
    conflict = [r for r in result.review if r.reason == "conflict"]
    assert len(conflict) == 1
    detail = conflict[0].detail
    assert conflict[0].location == "Strategy[@name='VWAP']"
    assert "deltix-a" in detail and "deltix-c" in detail
    assert "MaxPct" in detail and "MinPct" in detail  # the differing parameters, by name


def test_the_bytes_do_not_depend_on_the_input_order(docs: dict[str, Path]) -> None:
    specs = {k: spec_of(docs[k]) for k in "abc"}
    outputs = set()
    for order in itertools.permutations("abc"):
        r = combine_specs([specs[k] for k in order], name="Deltix")
        reviews = json.dumps([x.to_dict() for x in r.review])
        outputs.add(r.spec.model_dump_json(exclude_none=True) + reviews)
    assert len(outputs) == 1


def test_identical_strategies_merge_and_keep_both_citations(docs: dict[str, Path]) -> None:
    same = docs["a"].parent / "a2.html"
    same.write_text(docs["a"].read_text(encoding="utf-8"), encoding="utf-8")
    result = combine_specs([spec_of(docs["a"]), spec_of(same)], name="X")
    assert result.review == []
    vwap = result.spec.strategy("VWAP")
    assert {c.source_id for c in vwap.citations} == {"deltix-a", "deltix-a2"}
    assert {c.source_id for c in vwap.parameter("MaxPct").citations} == {"deltix-a", "deltix-a2"}


def test_mixed_identifier_tags_name_each_file_and_its_tag(docs: dict[str, Path]) -> None:
    specs = [spec_of(docs["a"]), spec_of(docs["other"])]
    with pytest.raises(CombineError) as err:
        combine_specs(specs, name="X", labels=["a.html", "other.html"])
    text = str(err.value)
    assert "a.html: tag 76" in text and "other.html: tag 847" in text


def test_an_empty_input_is_skipped_with_a_note(docs: dict[str, Path]) -> None:
    specs = [spec_of(docs["a"]), spec_of(docs["empty"])]
    assert specs[1].strategies == []
    result = combine_specs(specs, name="X", labels=["a", "empty"])
    assert len(result.spec.strategies) == 1
    assert result.notes == ["note: empty: no strategies, skipped"]


def test_every_citation_resolves_to_a_listed_source(docs: dict[str, Path]) -> None:
    result = combine_specs([spec_of(docs[k]) for k in "abc"], name="X")
    listed = {s.id for s in result.spec.sources}
    cited = {c.source_id for c in result.spec.iter_citations()}
    assert cited and cited <= listed


def test_the_cli_writes_the_same_folder_for_any_order(
    docs: dict[str, Path], tmp_path: Path
) -> None:
    names = [str(docs[k]) for k in "abc"]
    one, two = tmp_path / "one", tmp_path / "two"
    args = ["--source-id", "deltix", "--to", "spec", "--name", "Deltix"]
    assert main(["tables", *names, *args, "--out", str(one)]) == 2  # the conflict needs a person
    assert main(["tables", *reversed(names), *args, "--out", str(two)]) == 2
    for name in ("spec.json", "strategies.xml", "review.json", "combine.json"):
        assert (one / name).read_bytes() == (two / name).read_bytes()
    assert (one / "site" / "index.html").is_file()
    # `concord combine` on the two conversions writes a folder from specs already converted
    for k in "ab":
        assert main(["tables", str(docs[k]), "--source-id", f"deltix-{k}", "--to", "spec",
                     "--out", str(tmp_path / k)]) in (0, 2)  # fmt: skip
    out = tmp_path / "comb"
    assert main(["combine", str(tmp_path / "b"), str(tmp_path / "a" / "spec.json"),
                 "--name", "Deltix", "--out", str(out)]) in (0, 2)  # fmt: skip
    got = json.loads((out / "spec.json").read_text(encoding="utf-8"))
    assert [s["wire_value"] for s in got["strategies"]] == ["TWAP", "VWAP"]


def test_a_single_file_still_needs_to_spec(docs: dict[str, Path], tmp_path: Path) -> None:
    assert main(["tables", str(docs["a"]), str(docs["b"]), "--source-id", "d"]) == 1


def test_combine_documents_rejects_two_files_with_one_source_id(tmp_path: Path) -> None:
    (tmp_path / "x").mkdir()
    a, b = tmp_path / "A B.html", tmp_path / "x" / "a-b.html"
    for p in (a, b):
        p.write_text(page("VWAP", BASE), encoding="utf-8")
    with pytest.raises(ValueError, match="deltix-a-b"):
        combine_documents([a, b], "deltix", tmp_path / "o", name="D")


def upload(files: list[tuple[str, bytes]], kind: str | None = None) -> tuple[dict, bytes]:
    disp = "Content-Disposition: form-data"
    body = b""
    for name, data in files:
        head = f'--{BOUNDARY}\r\n{disp}; name="file"; filename="{name}"\r\n\r\n'
        body += head.encode() + data + b"\r\n"
    if kind:
        body += f'--{BOUNDARY}\r\n{disp}; name="kind"\r\n\r\n{kind}\r\n'.encode()
    body += f"--{BOUNDARY}--\r\n".encode()
    return {**HOST, "content-type": f"multipart/form-data; boundary={BOUNDARY}"}, body


def send(root: Path, files: list[tuple[str, bytes]], kind: str | None = None):
    headers, body = upload(files, kind)
    return handle("POST", f"/convert?t={TOKEN}", headers, body, root=root, token=TOKEN, port=PORT)


def test_a_three_file_upload_gives_one_combined_result_with_a_row_per_file(
    docs: dict[str, Path], tmp_path: Path
) -> None:
    root = tmp_path / "app"
    files = [(f"{k}.html", docs[k].read_bytes()) for k in ("a", "b", "empty")]
    status, hdrs, _ = send(root, files)
    assert status == 303 and hdrs["Location"] == f"/result/a-1?t={TOKEN}"
    folder = root / "a-1"
    assert (folder / "source-1.html").is_file() and (folder / "source-3.html").is_file()
    assert (folder / "strategies.xml").is_file()
    status, _, page_bytes = get(root, f"/result/a-1?t={TOKEN}")
    text = page_bytes.decode("utf-8")
    assert status == 200 and "2 strategies" in text.replace("Found ", "")
    for name in ("a.html", "b.html", "empty.html"):
        assert name in text
    assert "Nothing recognisable found" in text  # the file that gave 0 is visible
    assert "Convert again" not in text
    first = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    assert first["provider"] == "a"  # no name given: the first file's stem
    send(root, list(reversed(files)))  # the folder is named for its first file: empty-1
    second = json.loads((root / "empty-1" / "spec.json").read_text(encoding="utf-8"))
    names = [[st["name"] for st in x["strategies"]] for x in (first, second)]
    assert names[0] == names[1] == ["TWAP", "VWAP"]


def test_multi_upload_refusals(docs: dict[str, Path], tmp_path: Path) -> None:
    html = docs["a"].read_bytes()
    root = tmp_path / "app"
    assert send(root, [("a.html", html), ("b.txt", b"hello")])[0] == 400
    assert send(root, [("a.html", html), ("b.html", html)], kind="roe")[0] == 400
    assert send(root, [("a.html", html), ("../b.html", html)])[0] == 400
    assert not root.exists()


def test_a_single_file_upload_behaves_as_before(tmp_path: Path) -> None:
    status, hdrs, _ = post(tmp_path / "app", "Acme Spec.pdf", algo_pdf())
    assert status == 303 and "/result/acme-spec-1" in hdrs["Location"]
    assert not (tmp_path / "app" / "acme-spec-1" / "combine.json").exists()


def test_a_single_html_page_converts_like_the_command_line(
    docs: dict[str, Path], tmp_path: Path
) -> None:
    root = tmp_path / "app"
    html = docs["a"].read_bytes()
    status, hdrs, _ = send(root, [("Acme VWAP.html", b"\xef\xbb\xbf  \n" + html)])
    assert status == 303 and hdrs["Location"] == f"/result/acme-vwap-1?t={TOKEN}"
    cli = tmp_path / "cli"
    src = tmp_path / "x.html"
    src.write_bytes(b"\xef\xbb\xbf  \n" + html)
    assert main(
        ["tables", str(src), "--source-id", "acme-vwap", "--to", "spec", "--out", str(cli)]
    ) in (0, 2)
    for name in ("spec.json", "strategies.xml", "review.json"):
        assert (root / "acme-vwap-1" / name).read_bytes() == (cli / name).read_bytes()
    assert (root / "acme-vwap-1" / "source.html").is_file()
    assert get(root, f"/result/acme-vwap-1?t={TOKEN}")[0] == 200
    doctype = send(root, [("p.htm", b"<!DOCTYPE HTML><html><body></body></html>")])
    assert doctype[0] == 303


def test_other_single_uploads_are_refused_naming_both_types(
    docs: dict[str, Path], tmp_path: Path
) -> None:
    root = tmp_path / "app"
    status, _, text = send(root, [("notes.txt", b"hello")])
    assert status == 400 and b"PDF" in text and b"HTML" in text
    # a name does not make it HTML, and RoE mode stays PDF only
    assert send(root, [("fake.html", b"hello")])[0] == 400
    assert send(root, [("a.html", docs["a"].read_bytes())], kind="roe")[0] == 400
    assert not root.exists()


def test_the_broker_name_names_the_spec_and_the_folder(
    docs: dict[str, Path], tmp_path: Path
) -> None:
    root = tmp_path / "app"
    headers, body = upload([(f"{k}.html", docs[k].read_bytes()) for k in "abc"])
    extra = f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="name"\r\n\r\nAcme Algos\r\n'
    body = extra.encode() + body
    status, hdrs, _ = handle(
        "POST", f"/convert?t={TOKEN}", headers, body, root=root, token=TOKEN, port=PORT
    )
    assert status == 303 and hdrs["Location"] == f"/result/acme-algos-1?t={TOKEN}"
    spec = json.loads((root / "acme-algos-1" / "spec.json").read_text(encoding="utf-8"))
    assert spec["provider"] == "Acme Algos"
    assert {s["id"] for s in spec["sources"]} == {f"acme-algos-source-{i}" for i in (1, 2, 3)}
