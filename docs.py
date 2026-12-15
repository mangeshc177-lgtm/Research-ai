"""File upload (read text from PDF, Word, Excel, CSV, TXT) and PDF download (Markdown report -> PDF)."""
import io
import os
import re
from datetime import datetime

MAX_CHARS = 60000
_HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(_HERE, "fonts") if os.path.isdir(os.path.join(_HERE, "fonts")) else _HERE


# ------------------------------------------------------------------ upload: read any document
def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        parts = []
        for i, page in enumerate(reader.pages):
            t = page.extract_text() or ""
            if t.strip():
                parts.append(f"[Page {i + 1}]\n{t}")
        text = "\n\n".join(parts)
        if not text.strip():
            return "(This PDF has no text layer - it is a scanned image. Please upload a text PDF or Word file.)"
        return text[:MAX_CHARS]
    if name.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs if p.text.strip()]
        for t in d.tables:
            for r in t.rows:
                parts.append(" | ".join(c.text.strip() for c in r.cells))
        return "\n".join(parts)[:MAX_CHARS]
    if name.endswith((".xlsx", ".xls", ".csv")):
        import pandas as pd
        if name.endswith(".csv"):
            sheets = {"CSV": pd.read_csv(io.BytesIO(data))}
        else:
            sheets = pd.read_excel(io.BytesIO(data), sheet_name=None)
        parts = []
        for sh, df in sheets.items():
            parts.append(f"[Sheet {sh}] {len(df)} rows x {len(df.columns)} columns")
            parts.append(df.head(300).to_csv(index=False))
        return "\n".join(parts)[:MAX_CHARS]
    if name.endswith((".txt", ".md", ".json")):
        return data.decode("utf-8", errors="ignore")[:MAX_CHARS]
    raise ValueError("Unsupported file. Upload PDF, Word (.docx), Excel (.xlsx), CSV or TXT.")


def symbols_from_table(filename: str, data: bytes) -> list:
    """Pick NSE symbols from a 'Symbol' column of a CSV/Excel file (for custom scan lists)."""
    import pandas as pd
    name = filename.lower()
    df = pd.read_csv(io.BytesIO(data)) if name.endswith(".csv") else pd.read_excel(io.BytesIO(data))
    col = next((c for c in df.columns if str(c).strip().lower() in ("symbol", "nse symbol", "ticker", "stock", "nse code")), df.columns[0])
    return [str(x) for x in df[col].dropna().tolist()]


# ------------------------------------------------------------------ download: Markdown -> PDF
def _clean(s: str) -> str:
    s = s.replace("\u2192", "->").replace("\u2190", "<-").replace("\u2011", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", s)
    return re.sub(r"[\U00010000-\U0010ffff]", "", s)


def markdown_to_pdf(title: str, markdown: str) -> bytes:
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    class PDF(FPDF):
        def header(self):
            self.set_font("DejaVu", "B", 9)
            self.set_text_color(90, 90, 90)
            self.cell(0, 6, "Diamond Academy, Wai  |  Diamond AI Agents", align="L")
            self.cell(0, 6, datetime.now().strftime("%d %b %Y"), align="R", new_x="LMARGIN", new_y="NEXT")
            self.set_draw_color(0, 102, 204)
            self.line(10, 17, 200, 17)
            self.ln(4)
            self.set_text_color(0, 0, 0)

        def footer(self):
            self.set_y(-14)
            self.set_font("DejaVu", "", 7.5)
            self.set_text_color(110, 110, 110)
            self.multi_cell(0, 4, "(c) 2026 Mangesh Chorge, Diamond Academy, Wai. Research and education only, not "
                                  f"investment advice.   Page {self.page_no()}", align="C")

    pdf = PDF(format="A4")
    pdf.add_font("DejaVu", "", os.path.join(FONT_DIR, "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf"))
    pdf.add_font("DejaVu", "I", os.path.join(FONT_DIR, "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "BI", os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf"))
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_page()
    pdf.set_font("DejaVu", "B", 16)
    pdf.set_text_color(0, 70, 150)
    pdf.multi_cell(0, 8, _clean(title))
    pdf.set_text_color(0, 0, 0)
    pdf.ln(2)

    lines = _clean(markdown).splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if line.strip().startswith("|"):
            block = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip().replace("**", "") for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    block.append(cells)
                i += 1
            if block:
                ncol = max(len(r) for r in block)
                block = [r + [""] * (ncol - len(r)) for r in block]
                pdf.set_font("DejaVu", "", 8 if ncol > 4 else 9)
                lens = [min(max(len(r[c]) for r in block), 60) for c in range(ncol)]
                lens = [max(L, 6) for L in lens]
                widths = tuple(L / sum(lens) * 190 for L in lens)
                with pdf.table(col_widths=widths, width=190, headings_style=FontFace(emphasis="BOLD", fill_color=(225, 236, 250)),
                               line_height=5, text_align="LEFT") as t:
                    for r in block:
                        row = t.row()
                        for c in r:
                            row.cell(c)
                pdf.ln(3)
            continue
        pdf.set_x(pdf.l_margin)
        s = line.strip()
        if not s:
            pdf.ln(2)
        elif s.startswith("#"):
            level = len(s) - len(s.lstrip("#"))
            pdf.ln(2)
            pdf.set_font("DejaVu", "B", {1: 15, 2: 13, 3: 11.5}.get(level, 11))
            pdf.set_text_color(0, 70, 150)
            pdf.multi_cell(0, 7, s.lstrip("#").strip().replace("**", ""))
            pdf.set_text_color(0, 0, 0)
        elif re.match(r"^([-*+]|\d+[.)])\s+", s):
            indent = min((len(line) - len(line.lstrip())) // 2, 3) * 5
            bullet = re.match(r"^([-*+]|\d+[.)])\s+", s).group(1)
            text = re.sub(r"^([-*+]|\d+[.)])\s+", "", s)
            pdf.set_font("DejaVu", "", 10)
            pdf.set_x(pdf.l_margin + indent)
            pdf.multi_cell(0, 5.5, ("• " if bullet in "-*+" else bullet + " ") + text, markdown=True)
        elif re.fullmatch(r"-{3,}|\*{3,}|_{3,}", s):
            y = pdf.get_y() + 1
            pdf.set_draw_color(200, 200, 200)
            pdf.line(10, y, 200, y)
            pdf.ln(3)
        elif s.startswith(">"):
            pdf.set_font("DejaVu", "", 9.5)
            pdf.set_text_color(70, 70, 70)
            pdf.multi_cell(0, 5.5, s.lstrip("> ").strip(), markdown=True)
            pdf.set_text_color(0, 0, 0)
        else:
            pdf.set_font("DejaVu", "", 10)
            s = re.sub(r"(?<!\*)\*(?!\*)([^*]+)\*(?!\*)", r"__\1__", s)   # *italic* -> fpdf italic
            s = re.sub(r"(?<![_\w])_([^_]+)_(?![_\w])", r"__\1__", s)
            pdf.multi_cell(0, 5.5, s, markdown=True)
        i += 1
    return bytes(pdf.output())
