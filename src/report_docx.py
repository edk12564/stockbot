"""Convert one Markdown investment report to a Word file (.docx).
send_email.py uses it to attach the reports to the result email.
"""
import io
import re

from docx import Document

CODE_FONT = "Courier New"

MAX_TABLE_ROWS = 200

XML_INVALID = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
HEADING = re.compile(r"^(#{1,6})(?:\s+(.*))?$")
BULLET = re.compile(r"^\s*[-*+]\s+(.*)$")
NUMBER = re.compile(r"^\s*(\d+[.)])\s+(.*)$")
RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
DIVIDER_CELL = re.compile(r":?-{2,}:?")
SPAN = r"\S(?:.{0,300}?\S)?"
INLINE = re.compile(
    r"(`[^`]+`"
    rf"|\*\*{SPAN}\*\*|__{SPAN}__"
    rf"|\*{SPAN}\*|(?<!\w)_{SPAN}_(?!\w))"
)


def parse_heading(line):
    """Return (level, text) if the line is a heading, or None."""
    match = HEADING.match(line.strip())
    if not match:
        return None
    text = (match.group(2) or "").rstrip("#").rstrip()
    return len(match.group(1)), text


def add_inline(paragraph, text, bold=None):
    """Add text to the paragraph with bold, italic, and code format."""
    for piece in INLINE.split(text):
        if not piece:
            continue
        if INLINE.fullmatch(piece):
            if piece.startswith("`"):
                run = paragraph.add_run(piece[1:-1])
                run.font.name = CODE_FONT
            elif piece.startswith(("**", "__")):
                run = paragraph.add_run(piece[2:-2])
                run.bold = True
            else:
                run = paragraph.add_run(piece[1:-1])
                run.italic = True
        else:
            run = paragraph.add_run(piece)
        if bold:
            run.bold = True


def split_row(line):
    """Return the cells of one table row."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def is_divider(line):
    """Return True if the line is the divider row of a table."""
    return "|" in line and all(DIVIDER_CELL.fullmatch(cell) for cell in split_row(line))


def is_table_start(lines, i):
    """Return True if a table starts at this line."""
    return "|" in lines[i] and i + 1 < len(lines) and is_divider(lines[i + 1])


def add_table(doc, rows):
    """Add a table to the document. The first row is the header."""
    if len(rows) > MAX_TABLE_ROWS:
        cut = len(rows) - MAX_TABLE_ROWS
        rows = rows[:MAX_TABLE_ROWS] + [[f"The table was cut. {cut} more rows are not shown."]]
    width = max(len(row) for row in rows)
    table = doc.add_table(rows=len(rows), cols=width)
    table.style = "Table Grid"
    for r, (table_row, row) in enumerate(zip(table.rows, rows)):
        for cell, value in zip(table_row.cells, row):
            add_inline(cell.paragraphs[0], value, bold=(r == 0))


def is_block_start(lines, i):
    """Return True if this line starts a new block and ends a paragraph."""
    line = lines[i]
    return bool(
        not line.strip() or line.strip().startswith("```") or parse_heading(line) or RULE.match(line)
        or BULLET.match(line) or NUMBER.match(line) or is_table_start(lines, i)
    )


def markdown_to_docx(text, title=None):
    """Convert Markdown text to a Word file and return its bytes."""
    lines = XML_INVALID.sub("", text).replace("\r\n", "\n").split("\n")
    doc = Document()
    if title and not any(parse_heading(line) for line in lines):
        doc.add_paragraph(XML_INVALID.sub("", title), style="Title")

    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.strip().startswith("```"):
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                doc.add_paragraph().add_run(lines[i]).font.name = CODE_FONT
                i += 1
            i += 1
        elif parse_heading(line):
            level, heading = parse_heading(line)
            add_inline(doc.add_heading(level=level), heading)
            i += 1
        elif RULE.match(line):
            i += 1
        elif is_table_start(lines, i):
            rows = [split_row(line)]
            i += 2
            while i < len(lines) and lines[i].strip() and "|" in lines[i]:
                rows.append(split_row(lines[i]))
                i += 1
            add_table(doc, rows)
        elif BULLET.match(line):
            add_inline(doc.add_paragraph(style="List Bullet"), BULLET.match(line).group(1))
            i += 1
        elif NUMBER.match(line):
            add_inline(doc.add_paragraph(style="List Paragraph"), " ".join(NUMBER.match(line).groups()))
            i += 1
        else:
            parts = [line.strip()]
            i += 1
            while i < len(lines) and not is_block_start(lines, i):
                parts.append(lines[i].strip())
                i += 1
            add_inline(doc.add_paragraph(), " ".join(parts))

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
