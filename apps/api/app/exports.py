"""Render agent-written Markdown or CSV into downloadable office formats."""

import csv
import io
import re

from markdown_it import MarkdownIt

MIME = {
    "markdown": "text/markdown",
    "text": "text/plain",
    "csv": "text/csv",
    "json": "application/json",
    "html": "text/html",
    "code": "text/plain",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "png": "image/png",
}

EXTENSION = {"markdown": "md", "text": "txt", "code": "txt"}


def ensure_extension(filename: str, fmt: str) -> str:
    ext = EXTENSION.get(fmt, fmt)
    if fmt == "code" and "." in filename:
        return filename
    return filename if filename.lower().endswith("." + ext) else f"{filename}.{ext}"


def render(fmt: str, content: str) -> bytes:
    if fmt == "docx":
        return markdown_to_docx(content)
    if fmt == "pdf":
        return markdown_to_pdf(content)
    if fmt == "xlsx":
        return csv_to_xlsx(content)
    if fmt == "pptx":
        return markdown_to_pptx(content)
    if fmt == "html":
        return (
            markdown_to_html(content).encode() if not content.lstrip().startswith("<") else content.encode()
        )
    return content.encode()


def markdown_to_html(md: str) -> str:
    body = MarkdownIt("commonmark").enable("table").render(md)
    return (
        "<!doctype html><html><head><meta charset='utf-8'><style>body{font-family:system-ui,sans-serif;"
        "max-width:820px;margin:40px auto;line-height:1.6;color:#1a1f2b}table{border-collapse:collapse}"
        "td,th{border:1px solid #ccd;padding:4px 8px}</style></head><body>" + body + "</body></html>"
    )


def _inline(text: str) -> str:
    return re.sub(
        r"\*\*(.+?)\*\*|\*(.+?)\*|`(.+?)`|\[(.+?)\]\((.+?)\)",
        lambda m: m.group(1) or m.group(2) or m.group(3) or f"{m.group(4)} ({m.group(5)})",
        text,
    )


def markdown_to_docx(md: str) -> bytes:
    from docx import Document

    doc = Document()
    table_rows: list[list[str]] = []

    def flush_table() -> None:
        if not table_rows:
            return
        rows = [r for r in table_rows if not all(set(c) <= set("-: ") for c in r)]
        table = doc.add_table(rows=len(rows), cols=max(len(r) for r in rows))
        table.style = "Table Grid"
        for i, row in enumerate(rows):
            for j, cell in enumerate(row):
                table.cell(i, j).text = _inline(cell)
        table_rows.clear()

    for line in md.splitlines():
        stripped = line.strip()
        if stripped.startswith("|"):
            table_rows.append([c.strip() for c in stripped.strip("|").split("|")])
            continue
        flush_table()
        if not stripped or stripped.startswith("```"):
            continue
        heading = re.match(r"^(#{1,4})\s+(.*)", stripped)
        if heading:
            doc.add_heading(_inline(heading.group(2)), level=min(len(heading.group(1)), 4))
        elif re.match(r"^[-*]\s+", stripped):
            doc.add_paragraph(_inline(stripped[2:]), style="List Bullet")
        elif re.match(r"^\d+\.\s+", stripped):
            doc.add_paragraph(_inline(re.sub(r"^\d+\.\s+", "", stripped)), style="List Number")
        elif stripped.startswith(">"):
            doc.add_paragraph(_inline(stripped.lstrip("> ")), style="Intense Quote")
        else:
            doc.add_paragraph(_inline(stripped))
    flush_table()
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _latin1(text: str) -> str:
    replacements = {
        "—": "-",
        "–": "-",
        "‘": "'",
        "’": "'",
        "“": '"',
        "”": '"',
        "•": "-",
        "…": "...",
        " ": " ",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    return text.encode("latin-1", "replace").decode("latin-1")


def markdown_to_pdf(md: str) -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    html = MarkdownIt("commonmark").enable("table").render(_latin1(md))
    pdf.write_html(html)
    return bytes(pdf.output())


def csv_to_xlsx(text: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    rows = list(csv.reader(io.StringIO(text.strip())))
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    for r, row in enumerate(rows, start=1):
        for c, value in enumerate(row, start=1):
            cell_value: object = value
            try:
                cell_value = float(value) if "." in value else int(value)
            except ValueError:
                pass
            ws.cell(row=r, column=c, value=cell_value)  # type: ignore[arg-type]
            if r == 1:
                ws.cell(row=r, column=c).font = Font(bold=True)
    for column in ws.columns:
        width = max((len(str(cell.value or "")) for cell in column), default=10)
        ws.column_dimensions[column[0].column_letter].width = min(max(width + 2, 10), 60)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def markdown_to_pptx(md: str) -> bytes:
    """Each '#'/'##' heading starts a slide; bullet lines become its points."""
    from pptx import Presentation

    prs = Presentation()
    slides: list[tuple[str, list[str]]] = []
    for line in md.splitlines():
        s = line.strip()
        heading = re.match(r"^#{1,2}\s+(.*)", s)
        if heading:
            slides.append((_inline(heading.group(1)), []))
        elif s and slides:
            slides[-1][1].append(_inline(re.sub(r"^([-*]|\d+\.)\s+", "", s)))
    if not slides:
        slides = [("Summary", [_inline(s) for s in md.splitlines() if s.strip()][:8])]
    for i, (title, points) in enumerate(slides):
        layout = prs.slide_layouts[0 if i == 0 and not points else 1]
        slide = prs.slides.add_slide(layout)
        slide.shapes.title.text = title  # type: ignore[union-attr]
        if points and len(slide.placeholders) > 1:
            body = slide.placeholders[1].text_frame  # type: ignore[attr-defined]
            body.text = points[0]
            for p in points[1:12]:
                body.add_paragraph().text = p
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
