"""Algorithm Handbook (docs/specs/handbook.md): a PDF and a DOCX built by code.

The handbook is assembled once as a content model (``fairfare.handbook.content``)
and rendered twice: to PDF with reportlab (vector charts) and to DOCX with
python-docx (Pillow charts). These tests check, in three stages,

* content: every rule, the results numbers against ``methods.csv``, the
  worked-example choices against ``build_learn()``, the computed examples;
* PDF: a valid file of more than 15 pages with a bookmark per rule;
* DOCX: a Word file whose text and tables carry the same content;

and that building twice gives the same text.
"""
from __future__ import annotations

import csv
import json
import re
import zipfile
from pathlib import Path

import pytest

from fairfare import paths
from fairfare.algorithms import registry as R
from fairfare.algorithms.learn import build_learn

CITIES = ["nyc", "chicago", "bengaluru"]
RESULT_KEYS = ["rate_ratio", "rate_between", "total_value", "service_rate"]
SECTIONS = ["How to use this handbook", "Contents", "The problem", "Building blocks",
            "The ten rules", "Results across the three cities",
            "Limitations and threats to validity", "Question drill", "Glossary"]


# --------------------------------------------------------------------------
# helpers (independent of the handbook code)
# --------------------------------------------------------------------------
def _pdf_pages(data: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?![A-Za-z])", data))


def _pdf_string(raw: bytes) -> str:
    """Decode the body of a PDF literal string (escapes, UTF-16 with BOM)."""
    out = bytearray()
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch == 0x5C and i + 1 < len(raw):            # backslash
            nxt = raw[i + 1]
            if 0x30 <= nxt <= 0x37:                     # octal escape
                j = i + 1
                while j < len(raw) and j < i + 4 and 0x30 <= raw[j] <= 0x37:
                    j += 1
                out.append(int(raw[i + 1:j], 8) & 0xFF)
                i = j
                continue
            out.append({ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8,
                        ord("f"): 12}.get(nxt, nxt))
            i += 2
            continue
        out.append(ch)
        i += 1
    b = bytes(out)
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be")
    return b.decode("latin-1")


def _pdf_titles(data: bytes) -> list[str]:
    """Bookmark (outline) titles of a reportlab PDF."""
    return [_pdf_string(m.group(1))
            for m in re.finditer(rb"/Title \(((?:\\.|[^\\)])*)\)", data, re.S)]


def _docx_text(path: Path) -> str:
    from docx import Document

    d = Document(str(path))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.extend(c.text for c in row.cells)
    return "\n".join(parts)


def _docx_rows(path: Path) -> list[list[str]]:
    from docx import Document

    d = Document(str(path))
    return [[c.text.strip() for c in row.cells] for t in d.tables for row in t.rows]


def _csv_rows(city: str) -> dict[str, dict]:
    with open(paths.results_dir(city) / "methods.csv", newline="") as fh:
        return {r["algorithm"]: r for r in csv.DictReader(fh)}


def _meta(city: str) -> dict:
    return json.loads((paths.bundle_dir(city) / "meta.json").read_text())


def _expected_results():
    """{city: {algo: [four formatted numbers]}} straight from methods.csv."""
    from fairfare.handbook.content import fmt_metric

    out = {}
    for city in CITIES:
        cur = _meta(city)["currency"]
        out[city] = {algo: [fmt_metric(k, float(r[k]), cur) for k in RESULT_KEYS]
                     for algo, r in _csv_rows(city).items()}
    return out


def _no_placeholders(text: str) -> None:
    assert not re.search(r"\{[A-Za-z_][A-Za-z_0-9.\[\]'\"]*(:[^}]*)?\}", text)
    assert not re.search(r"\b(nan|NaN|None|inf|TODO|XXX)\b", text)


# --------------------------------------------------------------------------
# fixtures
# --------------------------------------------------------------------------
@pytest.fixture(scope="module")
def learn() -> dict:
    return build_learn()


@pytest.fixture(scope="module")
def doc():
    from fairfare.handbook import content

    return content.build_content()


@pytest.fixture(scope="module")
def pdf_build(tmp_path_factory):
    from fairfare.handbook import make

    return make.build(out_dir=tmp_path_factory.mktemp("hb_pdf"), formats=("pdf",))


@pytest.fixture(scope="module")
def docx_build(tmp_path_factory):
    from fairfare.handbook import make

    return make.build(out_dir=tmp_path_factory.mktemp("hb_docx"), formats=("docx",))


@pytest.fixture(scope="module")
def docx_text(docx_build) -> str:
    return _docx_text(Path(docx_build["docx"]))


@pytest.fixture(scope="module")
def docx_rows(docx_build) -> list[list[str]]:
    return _docx_rows(Path(docx_build["docx"]))


# --------------------------------------------------------------------------
# stage 1: content
# --------------------------------------------------------------------------
def test_content_sections_follow_the_spec(doc):
    titles = doc.section_titles()
    for w in SECTIONS:
        assert any(w in t for t in titles), (w, titles)
    pos = [next(i for i, t in enumerate(titles) if w in t) for w in SECTIONS]
    assert pos == sorted(pos)


def test_content_contains_every_rule_name(doc):
    names = [a["name"] for a in R.list_algorithms()]
    assert len(names) == 10
    text = doc.text()
    for nm in names:
        assert nm in text, nm


def test_content_explains_gap_3_with_the_results_numbers(doc):
    from fairfare.handbook.content import fmt_metric

    text = doc.text()
    assert "Gap 3, riders count too." in text and "three gaps" in text
    for city in CITIES:
        r = _csv_rows(city)
        cur = _meta(city)["currency"]
        for algo in ("ours", "ours_riders"):
            assert fmt_metric("service_rate", float(r[algo]["service_rate"]), cur) in text
    qs = [q for q, _ in doc.meta["questions"]]
    assert "What is Gap 3?" in qs


def test_content_never_mentions_the_dropped_rules(doc):
    text = doc.text()
    for word in ("Batch optimal matching", "Max-min", "max-min", "maxmin", "twelve",
                 "Max-min value per hour"):
        assert word not in text, word
    assert "`hungarian`" not in text and "(hungarian)" not in text


def test_content_has_a_section_per_rule(doc):
    rules = doc.meta["rules"]
    assert [r["id"] for r in rules] == [a["id"] for a in R.list_algorithms()]
    for r in rules:
        assert r["pseudo_code"] and all(isinstance(x, str) for x in r["pseudo_code"])
        assert r["steps"] >= 1


def test_content_results_numbers_equal_methods_csv(doc):
    want = _expected_results()
    tables = doc.meta["results"]
    rows = doc.table_rows()
    names = {a["id"]: a["name"] for a in R.list_algorithms()}
    for city in CITIES:
        cname = _meta(city)["name"]
        assert set(want[city]) == set(names)
        for algo, nums in want[city].items():
            assert [tables[city][algo][k] for k in RESULT_KEYS] == nums, (city, algo)
            assert any(r[:5] == [names[algo]] + nums for r in rows), (city, algo)
            assert any(r[:5] == [cname] + nums for r in rows), (city, algo)


def test_content_formatting_is_the_documented_one():
    from fairfare.handbook.content import fmt_metric

    assert fmt_metric("rate_ratio", 0.9737555, "$") == "0.97"
    assert fmt_metric("service_rate", 0.6252310, "$") == "62.5%"
    assert fmt_metric("total_value", 39393.675, "$") == "$39,394"
    assert fmt_metric("total_value", 255905.44, "₹") == "₹255,905"
    assert fmt_metric("rate_between", 0.009162090, "$") == "0.00916"
    assert fmt_metric("rate_between", 9.421814, "$") == "9.42"
    assert fmt_metric("rate_between", 62.195304, "$") == "62.2"
    assert fmt_metric("rate_between", 640.094868, "₹") == "640"


def test_content_choices_equal_build_learn(doc, learn):
    from fairfare.handbook.content import choice_sentence

    text = doc.text()
    assert len(learn["algorithms"]) == 10
    for a in learn["algorithms"]:
        assert doc.meta["choices"][a["id"]] == a["choice_name"], a["id"]
        assert choice_sentence(a["name"], a["choice_name"]) in text, a["id"]


def test_content_worked_example_text_comes_from_build_learn(doc, learn):
    text = doc.text()
    assert learn["situation"]["text"] in text
    for a in learn["algorithms"]:
        assert a["verdict"] in text, a["id"]
        for step in a["steps"]:
            assert step["text"] in text, (a["id"], step["title"])
    for c in learn["concepts"]:
        if c["id"] in ("utility", "variance", "matching", "omega"):
            assert c["text"] in text, c["id"]


def test_content_building_block_examples_are_computed(doc):
    ex = doc.meta["examples"]
    m = ex["matching"]                      # 3x3: greedy and the optimal matching differ
    assert m["optimal_total"] > m["greedy_total"]
    assert m["optimal_total"] == m["scipy_total"] == max(m["all_totals"])
    v = ex["variance"]                      # law of total variance
    assert abs(v["total"] - (v["within"] + v["between"])) < 1e-9
    d = ex["delta"]                         # closed-form marginal
    assert abs(d["closed_form"] - d["brute_force"]) < 1e-6
    o = ex["omega"]                         # omegas by hand = calibrate_omegas
    for k in ("omega_total", "omega_rate", "omega_util"):
        assert abs(o["by_hand"][k] - o["calibrated"][k]) <= 1e-9 * abs(o["calibrated"][k])


def test_content_question_drill_and_glossary_are_full(doc):
    assert len(doc.meta["questions"]) >= 28
    assert len(doc.meta["glossary"]) >= 30


def test_content_has_no_unfilled_placeholders(doc):
    _no_placeholders(doc.text())


def test_content_is_deterministic(doc):
    from fairfare.handbook import content

    assert content.build_content().text() == doc.text()


# --------------------------------------------------------------------------
# stage 2: PDF
# --------------------------------------------------------------------------
def test_pdf_is_valid_and_longer_than_15_pages(pdf_build):
    pdf = Path(pdf_build["pdf"])
    assert pdf.name == "FairFare_Algorithm_Handbook.pdf"
    data = pdf.read_bytes()
    assert data.startswith(b"%PDF-1.")
    assert data.rstrip().endswith(b"%%EOF")
    pages = _pdf_pages(data)
    assert pages > 15
    assert pages == pdf_build["pages"]


def test_pdf_has_a_bookmark_per_section_and_rule(pdf_build):
    titles = _pdf_titles(Path(pdf_build["pdf"]).read_bytes())
    for w in SECTIONS[2:]:
        assert any(w in t for t in titles), w
    for a in R.list_algorithms():
        assert any(a["name"] in t for t in titles), a["name"]


def test_pdf_renders_every_block(pdf_build):
    assert pdf_build["rendered_text"] == pdf_build["doc"].text()


def test_pdf_is_byte_identical_when_built_twice(pdf_build, tmp_path):
    from fairfare.handbook import make

    again = make.build(out_dir=tmp_path, formats=("pdf",))
    assert again["doc"].text() == pdf_build["doc"].text()
    assert Path(again["pdf"]).read_bytes() == Path(pdf_build["pdf"]).read_bytes()


# --------------------------------------------------------------------------
# stage 3: DOCX
# --------------------------------------------------------------------------
def test_docx_is_a_word_document_with_charts(docx_build):
    from docx import Document

    path = Path(docx_build["docx"])
    assert path.name == "FairFare_Algorithm_Handbook.docx"
    with zipfile.ZipFile(path) as z:
        assert {"[Content_Types].xml", "word/document.xml"} <= set(z.namelist())
    d = Document(str(path))
    assert len(d.tables) >= 20
    assert len(d.inline_shapes) >= 9            # 3 charts x 3 cities


def test_docx_contains_every_rule_and_choice(docx_text, learn):
    from fairfare.handbook.content import choice_sentence

    for a in R.list_algorithms():
        assert a["name"] in docx_text, a["name"]
    for a in learn["algorithms"]:
        assert choice_sentence(a["name"], a["choice_name"]) in docx_text, a["id"]


def test_docx_results_tables_equal_methods_csv(docx_rows):
    want = _expected_results()
    names = {a["id"]: a["name"] for a in R.list_algorithms()}
    for city in CITIES:
        cname = _meta(city)["name"]
        for algo, nums in want[city].items():
            assert any(r[:5] == [names[algo]] + nums for r in docx_rows), (city, algo)
            assert any(r[:5] == [cname] + nums for r in docx_rows), (city, algo)


def test_docx_has_no_unfilled_placeholders(docx_text):
    _no_placeholders(docx_text)


def test_docx_text_is_the_same_when_built_twice(docx_build, docx_text, tmp_path):
    from fairfare.handbook import make

    again = make.build(out_dir=tmp_path, formats=("docx",))
    assert _docx_text(Path(again["docx"])) == docx_text


def test_full_build_writes_both_files_into_one_folder(tmp_path):
    from fairfare.handbook import make

    out = make.build(out_dir=tmp_path)
    assert Path(out["pdf"]).parent == Path(out["docx"]).parent == tmp_path
    assert out["pages"] > 15
