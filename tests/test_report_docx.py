"""Tests for the converter from a Markdown report to a Word file."""
import io
import time

from docx import Document

from report_docx import INLINE, markdown_to_docx

REPORT = """\
# ACME Investment Report

## Summary

ACME has **strong** cash flow and *low* debt. See `10-K` for detail.

- First point
- Second point with **bold**

1. Step one
2. Step two

| Metric | Value |
|---|---|
| OCF / assets | 0.25 |
| Market cap / OCF | 12.5 |

---

### Risks

Line one of a paragraph
line two of the same paragraph.

```
raw_code = 1
```
"""


def load(text, **kwargs):
    """Convert a Markdown text and open the Word file."""
    return Document(io.BytesIO(markdown_to_docx(text, **kwargs)))


def test_result_is_a_docx_file():
    data = markdown_to_docx(REPORT)
    assert data[:2] == b"PK"
    assert load(REPORT).paragraphs


def test_headings_keep_their_level_and_lose_the_marks():
    headings = [(p.style.name, p.text) for p in load(REPORT).paragraphs if p.style.name.startswith("Heading")]
    assert headings == [
        ("Heading 1", "ACME Investment Report"),
        ("Heading 2", "Summary"),
        ("Heading 3", "Risks"),
    ]


def test_bullets_become_list_paragraphs_and_numbers_keep_their_own_number_text():
    doc = load(REPORT)
    bullets = [p.text for p in doc.paragraphs if p.style.name == "List Bullet"]
    numbers = [p.text for p in doc.paragraphs if p.text.startswith(("1.", "2."))]
    assert bullets == ["First point", "Second point with bold"]
    assert numbers == ["1. Step one", "2. Step two"]
    assert not any(p.style.name == "List Number" for p in doc.paragraphs)


def test_second_numbered_list_starts_at_its_own_first_number():
    doc = load("1. a\n2. b\n\nText.\n\n1. c\n2) **d**\n")
    assert [p.text for p in doc.paragraphs] == ["1. a", "2. b", "Text.", "1. c", "2) d"]


def test_bold_italic_and_code_become_runs_without_marks():
    doc = load(REPORT)
    paragraph = next(p for p in doc.paragraphs if p.text.startswith("ACME has"))
    assert paragraph.text == "ACME has strong cash flow and low debt. See 10-K for detail."
    assert [r.text for r in paragraph.runs if r.bold] == ["strong"]
    assert [r.text for r in paragraph.runs if r.italic] == ["low"]
    assert [r.text for r in paragraph.runs if r.font.name == "Courier New"] == ["10-K"]


def test_pipe_table_becomes_a_word_table():
    table = load(REPORT).tables[0]
    cells = [[cell.text for cell in row.cells] for row in table.rows]
    assert cells == [["Metric", "Value"], ["OCF / assets", "0.25"], ["Market cap / OCF", "12.5"]]


def test_lines_of_one_paragraph_are_joined():
    texts = [p.text for p in load(REPORT).paragraphs]
    assert "Line one of a paragraph line two of the same paragraph." in texts


def test_code_block_keeps_its_text_and_rule_line_makes_no_text():
    texts = [p.text for p in load(REPORT).paragraphs]
    assert "raw_code = 1" in texts
    assert not any("---" in t or "```" in t for t in texts)


def test_title_is_added_when_the_report_has_no_heading():
    doc = load("Plain text only.\n", title="ACME")
    assert (doc.paragraphs[0].style.name, doc.paragraphs[0].text) == ("Title", "ACME")
    assert load(REPORT, title="ACME").paragraphs[0].text == "ACME Investment Report"


def test_empty_report_still_gives_a_file():
    assert markdown_to_docx("")[:2] == b"PK"


def test_stray_marks_do_not_lose_text():
    doc = load("Price is 5 * 3 and a lone ** mark.\n")
    assert doc.paragraphs[0].text == "Price is 5 * 3 and a lone ** mark."


def test_characters_that_xml_refuses_are_removed():
    bad = "".join(chr(c) for c in [*range(0, 9), 11, 12, *range(14, 32), 0xFFFE, 0xFFFF])
    text = f"# He{bad}ad\n\nBo{bad}dy **bo{bad}ld**\n\n- it{bad}em\n\n|a{bad}|b|\n|---|---|\n\n```\nco{bad}de\n```\n"
    doc = load(text)
    assert [p.text for p in doc.paragraphs] == ["Head", "Body bold", "item", "code"]
    assert doc.tables[0].rows[0].cells[0].text == "a"
    assert load("plain\n", title="ti\x00tle").paragraphs[0].text == "title"


def seconds_to_convert(text):
    """Measure the time to convert a text."""
    start = time.perf_counter()
    markdown_to_docx(text)
    return time.perf_counter() - start


def test_many_unpaired_emphasis_marks_convert_in_linear_time():
    for unit in ["* ", "*a ", " _a"]:
        count = 200_000 // len(unit)
        assert seconds_to_convert("x " + unit * count + "\n") < 2, unit
        assert seconds_to_convert(unit * count + "\n") < 2, unit


def test_inline_pattern_is_linear_on_marks_that_pair_in_odd_ways():
    for unit in ["**a ", "__a ", "`a ", "*a", "_"]:
        start = time.perf_counter()
        INLINE.split(unit * (200_000 // len(unit)))
        assert time.perf_counter() - start < 2, unit


def test_paired_marks_still_work_after_the_span_limit():
    doc = load("x " + "5 * 3 " * 500 + "**bold** and *it* and _it2_ and `code`\n")
    runs = doc.paragraphs[0].runs
    assert [r.text for r in runs if r.bold] == ["bold"]
    assert [r.text for r in runs if r.font.name == "Courier New"] == ["code"]
    assert {"it", "it2"} <= {r.text for r in runs if r.italic}


def test_heading_with_a_long_run_of_spaces_converts_fast():
    text = "# a" + " " * 4000 + "b\n"
    start = time.perf_counter()
    doc = load(text)
    assert time.perf_counter() - start < 2
    assert doc.paragraphs[0].style.name == "Heading 1"
    assert doc.paragraphs[0].text.split() == ["a", "b"]
    assert seconds_to_convert(" " * 20000 + "-x\n" + "a |" + " " * 20000 + "\n--" + " " * 20000 + "x\n") < 2


def test_heading_forms():
    doc = load("## Closed ##\n\n#not a heading\n\n####### seven\n")
    assert [(p.style.name, p.text) for p in doc.paragraphs] == [
        ("Heading 2", "Closed"), ("Normal", "#not a heading"), ("Normal", "####### seven"),
    ]


def test_large_table_converts_fast_and_is_cut_at_200_rows():
    text = "|a|b|c|d|e|f|g|h|\n" + "|--" * 8 + "|\n" + "|1|2|3|4|5|6|7|8|\n" * 400
    start = time.perf_counter()
    doc = load(text)
    assert time.perf_counter() - start < 10
    rows = doc.tables[0].rows
    assert len(rows) == 201
    assert [c.text for c in rows[199].cells] == list("12345678")
    assert "201 more rows" in rows[200].cells[0].text


def test_table_with_200_rows_is_not_cut():
    doc = load("|a|b|\n|--|--|\n" + "|1|2|\n" * 199)
    assert len(doc.tables[0].rows) == 200
    assert [c.text for c in doc.tables[0].rows[199].cells] == ["1", "2"]


def test_short_row_gets_empty_cells():
    table = load("|a|b|c|\n|--|--|--|\n|1|\n").tables[0]
    assert [c.text for c in table.rows[1].cells] == ["1", "", ""]


def test_rule_line_after_a_line_with_a_pipe_makes_no_table():
    doc = load("Use a | b here\n---\nNext text.\n")
    assert doc.tables == []
    assert [p.text for p in doc.paragraphs] == ["Use a | b here", "Next text."]


def test_table_with_no_outer_pipes_is_still_a_table():
    table = load("a | b\n:--|--:\n1 | 2\n").tables[0]
    assert [[c.text for c in row.cells] for row in table.rows] == [["a", "b"], ["1", "2"]]
