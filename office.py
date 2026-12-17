"""PowerPoint (.pptx) and Power BI-ready Excel (.xlsx) from any report, for Diamond AI Agent.

(c) 2026 Mangesh Chorge, Diamond Academy, Wai. All rights reserved.

- PowerPoint: title slide, one slide per section (bullets), every Markdown table as a real
  PowerPoint table, closing slide. Fully editable in PowerPoint / Google Slides.
- Power BI: every Markdown table becomes a formatted Excel Table (numbers stored as numbers),
  plus a "Report" sheet and a "Power BI steps" sheet. Open it in Power BI Desktop with
  Get Data > Excel workbook.
"""
import io
import re

NAVY, GOLD, BLUE, GREY = "12203A", "F5B400", "004696", "505050"
FOOTER = "(c) 2026 Mangesh Chorge, Diamond Academy, Wai | Diamond AI Agent"


# ------------------------------------------------------------------ Markdown parsing
def _clean(s: str) -> str:
    s = re.sub(r"\*\*|__|`", "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    return s.strip()


def _cells(line: str) -> list:
    return [_clean(c) for c in line.strip().strip("|").split("|")]


def parse(markdown: str) -> list:
    """List of sections: {"title", "bullets": [...], "tables": [[header], [row], ...]}."""
    sections, cur = [], {"title": "", "bullets": [], "tables": []}
    lines = markdown.splitlines()
    i = 0
    while i < len(lines):
        t = lines[i].strip()
        if re.match(r"^#{1,4}\s", t):
            if cur["bullets"] or cur["tables"] or cur["title"]:
                sections.append(cur)
            cur = {"title": _clean(t.lstrip("#")), "bullets": [], "tables": []}
        elif t.startswith("|") and i + 1 < len(lines) and re.match(r"^\|?\s*:?-{2,}", lines[i + 1].strip()):
            table = [_cells(t)]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                table.append(_cells(lines[i]))
                i += 1
            cur["tables"].append(table)
            continue
        elif t and not re.match(r"^(-{3,}|\*{3,})$", t):
            text = _clean(re.sub(r"^([-*+]|\d+[.)])\s+", "", t))
            if re.match(r"^([-*+]|\d+[.)])\s", t):
                cur["bullets"].append(text)
            else:  # paragraph: split into sentences
                cur["bullets"] += [x for x in re.split(r"(?<=[.!?])\s+", text) if x]
        i += 1
    if cur["bullets"] or cur["tables"] or cur["title"]:
        sections.append(cur)
    return sections


def _number(v: str):
    s = v.replace(",", "").replace("₹", "").replace("$", "").replace("Rs.", "").replace("Rs", "").strip()
    pct = s.endswith("%")
    s = s.rstrip("%").strip()
    try:
        n = float(s)
        if pct:
            return n / 100
        return int(n) if n.is_integer() and "." not in s else n
    except ValueError:
        return v


# ------------------------------------------------------------------ PowerPoint
def make_pptx(title: str, markdown: str) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    rgb = RGBColor.from_string
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    W = prs.slide_width

    def box(slide, x, y, w, h, color):
        s = slide.shapes.add_shape(1, x, y, w, h)
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(color)
        s.line.fill.background()
        return s

    def text(slide, x, y, w, h, value, size, color, bold=False):
        tb = slide.shapes.add_textbox(x, y, w, h)
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = value
        p.font.size, p.font.bold, p.font.color.rgb = Pt(size), bold, rgb(color)
        return tf

    def frame(slide, heading, n):
        box(slide, 0, 0, W, Inches(0.7), NAVY)
        text(slide, Inches(0.4), Inches(0.15), Inches(6), Inches(0.4), "Diamond Academy, Wai", 16, GOLD, True)
        text(slide, W - Inches(1.4), Inches(0.17), Inches(1), Inches(0.4), str(n), 14, "FFFFFF")
        text(slide, Inches(0.6), Inches(0.95), W - Inches(1.2), Inches(0.9), heading[:80], 32, BLUE, True)
        box(slide, Inches(0.6), Inches(1.8), Inches(1.6), Inches(0.07), GOLD)
        box(slide, 0, prs.slide_height - Inches(0.45), W, Inches(0.45), "EBF1FA")
        text(slide, Inches(0.4), prs.slide_height - Inches(0.4), Inches(9), Inches(0.35), FOOTER, 11, GREY)

    # title slide
    s = prs.slides.add_slide(blank)
    box(s, 0, 0, W, prs.slide_height, NAVY)
    text(s, Inches(0.8), Inches(2.3), W - Inches(1.6), Inches(1.6), title[:120], 40, "FFFFFF", True)
    box(s, Inches(0.8), Inches(4.0), Inches(2.2), Inches(0.08), GOLD)
    text(s, Inches(0.8), Inches(4.3), Inches(10), Inches(0.6), "Diamond AI Agent | Diamond Academy, Wai", 20, GOLD)
    text(s, Inches(0.8), prs.slide_height - Inches(0.8), Inches(10), Inches(0.4), FOOTER, 12, "C8D2E6")

    n = 1
    for sec in parse(markdown)[:25]:
        heading = sec["title"] or title
        bullets = sec["bullets"]
        for k in range(0, max(len(bullets), 1 if not sec["tables"] else 0), 6):  # 6 bullets per slide
            n += 1
            s = prs.slides.add_slide(blank)
            frame(s, heading if k == 0 else heading + " (contd.)", n)
            tf = s.shapes.add_textbox(Inches(0.8), Inches(2.1), W - Inches(1.6), Inches(4.6)).text_frame
            tf.word_wrap = True
            for j, b in enumerate(bullets[k:k + 6]):
                p = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
                p.text = "\u2022  " + b[:220]
                p.font.size, p.font.color.rgb = Pt(20 if len(b) < 120 else 17), rgb("1E1E1E")
                p.space_after = Pt(10)
        for table in sec["tables"]:
            rows, cols = min(len(table), 13), min(max(len(r) for r in table), 8)
            n += 1
            s = prs.slides.add_slide(blank)
            frame(s, heading, n)
            shape = s.shapes.add_table(rows, cols, Inches(0.6), Inches(2.1), W - Inches(1.2),
                                       Inches(0.4) * rows)
            for r in range(rows):
                for c in range(cols):
                    cell = shape.table.cell(r, c)
                    cell.text = table[r][c] if c < len(table[r]) else ""
                    p = cell.text_frame.paragraphs[0]
                    p.font.size = Pt(14 if rows < 9 else 11)
                    p.font.bold = r == 0
                    p.font.color.rgb = rgb("FFFFFF" if r == 0 else "1E1E1E")
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = rgb(BLUE if r == 0 else ("F2F6FC" if r % 2 else "FFFFFF"))

    # closing slide
    s = prs.slides.add_slide(blank)
    box(s, 0, 0, W, prs.slide_height, NAVY)
    text(s, Inches(0.8), Inches(2.8), W - Inches(1.6), Inches(1), "Thank you", 44, "FFFFFF", True)
    text(s, Inches(0.8), Inches(3.9), Inches(11), Inches(0.6), "Diamond Academy, Wai | WhatsApp 98921 43986", 20, GOLD)
    text(s, Inches(0.8), prs.slide_height - Inches(0.8), Inches(10), Inches(0.4), FOOTER, 12, "C8D2E6")

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------ Power BI-ready Excel
def make_powerbi_xlsx(title: str, markdown: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo

    sections = parse(markdown)
    wb = Workbook()
    navy = PatternFill("solid", fgColor=NAVY)

    # Report sheet: one row per point, so it can be filtered or used as a text table in Power BI
    ws = wb.active
    ws.title = "Report"
    ws.append(["Section", "Point"])
    for sec in sections:
        for b in sec["bullets"]:
            ws.append([sec["title"] or title, b])
    if ws.max_row == 1:
        ws.append([title, "No text points in this report."])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 34, 110
    t = Table(displayName="ReportPoints", ref=f"A1:B{ws.max_row}")
    t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(t)

    # Every Markdown table becomes its own sheet and Excel Table (Power BI lists each one)
    count, used = 0, set()
    for sec in sections:
        for table in sec["tables"]:
            count += 1
            header = [h or f"Column{j + 1}" for j, h in enumerate(table[0])]
            seen = {}
            for j, h in enumerate(header):  # unique column names
                seen[h] = seen.get(h, 0) + 1
                if seen[h] > 1:
                    header[j] = f"{h}_{seen[h]}"
            base = re.sub(r"[^A-Za-z0-9 ]", "", sec["title"] or "Table")[:24].strip() or "Table"
            name = f"{count} {base}"[:31]
            while name in used:
                name = name[:28] + str(count)
            used.add(name)
            sh = wb.create_sheet(name)
            sh.append(header)
            for row in table[1:]:
                row = (row + [""] * len(header))[:len(header)]
                sh.append([_number(v) for v in row])
                for c, v in enumerate(row, 1):
                    if isinstance(_number(v), float) and v.strip().endswith("%"):
                        sh.cell(sh.max_row, c).number_format = "0.00%"
            for c in range(1, len(header) + 1):
                sh.column_dimensions[get_column_letter(c)].width = max(12, min(40, len(str(header[c - 1])) + 6))
            ref = f"A1:{get_column_letter(len(header))}{max(sh.max_row, 2)}"
            tb = Table(displayName=f"Table{count}", ref=ref)
            tb.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            sh.add_table(tb)

    # How-to sheet
    h = wb.create_sheet("Power BI steps")
    steps = [
        title,
        "Made by Diamond AI Agent | (c) 2026 Mangesh Chorge, Diamond Academy, Wai",
        "",
        "How to open this in Power BI Desktop:",
        "1. Home > Get Data > Excel workbook, then choose this file.",
        "2. In the Navigator, tick the tables (ReportPoints, Table1, Table2 ...) and click Load.",
        "3. Use Transform Data if a column type needs fixing (numbers are already stored as numbers).",
        "4. Build visuals: bar or column chart for comparisons, table visual for details, cards for totals.",
        "5. Save as .pbix, then Publish to share it in the Power BI Service.",
        "",
        f"Tables found in this report: {count}" if count else
        "This report had no tables, so only the ReportPoints table is included. Ask the agent for a report with tables to get chart-ready data.",
    ]
    for s in steps:
        h.append([s])
    h["A1"].font = Font(size=16, bold=True, color="FFFFFF")
    h["A1"].fill = navy
    h["A4"].font = Font(bold=True)
    h.column_dimensions["A"].width = 120
    for r in h.iter_rows():
        r[0].alignment = Alignment(wrap_text=True)
    ws["A1"].font = ws["B1"].font = Font(bold=True)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
