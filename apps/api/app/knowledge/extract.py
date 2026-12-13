"""Turn uploaded files into plain text."""

import base64
import csv
import io
import re
from html.parser import HTMLParser

import httpx

from app.config import get_settings

MAX_TEXT_CHARS = 2_000_000


class ExtractionError(Exception):
    pass


class _TextOnly(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        if tag in ("p", "br", "div", "li", "h1", "h2", "h3", "h4", "tr", "section", "article"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextOnly()
    parser.feed(html)
    text = "".join(parser.parts)
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}


async def _ocr(data: bytes, mime: str) -> str:
    """Read text from an image with Claude's vision. Needs an Anthropic key."""
    settings = get_settings()
    if not settings.anthropic_api_key:
        raise ExtractionError("Reading text from images needs ANTHROPIC_API_KEY to be configured.")
    from anthropic import AsyncAnthropic

    client = AsyncAnthropic(api_key=settings.anthropic_api_key)
    message = await client.messages.create(
        model="claude-sonnet-5-5",
        max_tokens=8000,
        messages=[
            {  # type: ignore[misc,list-item]
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": mime,
                            "data": base64.b64encode(data).decode(),
                        },
                    },
                    {
                        "type": "text",
                        "text": "Transcribe all text in this image exactly. Describe charts or diagrams briefly in "
                        "brackets. Output only the transcription.",
                    },
                ],
            }
        ],
    )
    if message.stop_reason == "refusal":
        raise ExtractionError("The image could not be processed.")
    return "".join(b.text for b in message.content if b.type == "text").strip()


async def extract_text(name: str, mime: str, data: bytes) -> str:
    lower = name.lower()
    try:
        if mime == "application/pdf" or lower.endswith(".pdf"):
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
            if not text.strip():
                raise ExtractionError("This PDF has no extractable text (it may be a scan).")
        elif lower.endswith(".docx"):
            import docx

            doc = docx.Document(io.BytesIO(data))
            parts = [p.text for p in doc.paragraphs]
            for table in doc.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
            text = "\n".join(parts)
        elif lower.endswith((".xlsx", ".xlsm")):
            from openpyxl import load_workbook

            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            parts = []
            for ws in wb.worksheets:
                parts.append(f"## Sheet: {ws.title}")
                for row in ws.iter_rows(values_only=True):
                    if any(v is not None for v in row):
                        parts.append(", ".join("" if v is None else str(v) for v in row))
            text = "\n".join(parts)
        elif lower.endswith(".csv") or mime == "text/csv":
            rows = csv.reader(io.StringIO(data.decode("utf-8", errors="replace")))
            text = "\n".join(", ".join(r) for r in rows)
        elif lower.endswith((".html", ".htm")) or mime == "text/html":
            text = html_to_text(data.decode("utf-8", errors="replace"))
        elif mime in IMAGE_TYPES or lower.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
            text = await _ocr(data, mime if mime in IMAGE_TYPES else "image/png")
        elif mime.startswith("text/") or lower.endswith(
            (".txt", ".md", ".json", ".log", ".xml", ".yaml", ".yml")
        ):
            text = data.decode("utf-8", errors="replace")
        else:
            raise ExtractionError(f"Unsupported file type: {name}")
    except ExtractionError:
        raise
    except Exception as exc:  # parser errors from third-party libraries
        raise ExtractionError(f"Could not read {name}: {exc.__class__.__name__}") from exc
    return text[:MAX_TEXT_CHARS]


async def fetch_url(url: str) -> tuple[str, str]:
    """Fetch a public web page. Returns (title, text)."""
    from app.tools.builtin import _public_host

    _public_host(url)
    async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
        resp = await client.get(url, headers={"User-Agent": "TITAN-AI/1.0"})
    if resp.status_code >= 400:
        raise ExtractionError(f"{url} returned HTTP {resp.status_code}")
    ctype = resp.headers.get("content-type", "")
    body = resp.text
    title_match = re.search(r"<title[^>]*>(.*?)</title>", body, re.IGNORECASE | re.DOTALL)
    title = html_to_text(title_match.group(1)) if title_match else url
    text = html_to_text(body) if "html" in ctype else body
    return title[:200], text[:MAX_TEXT_CHARS]


def chunk(text: str, size: int = 1200, overlap: int = 200) -> list[str]:
    """Split on paragraph boundaries into chunks of about `size` characters."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for p in paragraphs:
        while len(p) > size:
            head, p = p[:size], p[size - overlap :]
            if current:
                chunks.append(current)
                current = ""
            chunks.append(head)
        if len(current) + len(p) + 2 > size and current:
            chunks.append(current)
            current = current[-overlap:] + "\n\n" + p if overlap else p
        else:
            current = f"{current}\n\n{p}" if current else p
    if current:
        chunks.append(current)
    return chunks
