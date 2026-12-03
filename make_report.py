"""Build the submission Word file from the evidence screenshots and convert it to PDF.

Usage (after `python shoot_all.py <sid>` has passed all 20 items):
    python make_report.py S1234567
    python make_report.py S1234567 --title "演習3-4  s1234567  氏名"   # optional first line
    python make_report.py 9999 --allow-fail                                    # draft with FAIL items
    python make_report.py S1234567 --ex 3-2                                   # out/ex_3-2_<sid>.pdf, 7 items
    python make_report.py S1234567 --ex 4-1                                   # out/ex_4-1_<sid>.pdf, 23 items

Reads out/evidence_<sid>/manifest.json. One item per page: the numbered caption (①..⑳) and the
screenshot right under it (assignment: caption and image on the same page, Ctrl+Enter between
items). Writes out/ex_3-4_<sid>.docx and, through Microsoft Word itself, out/ex_3-4_<sid>.pdf.
Checks afterwards: every image file exists, the PDF has one page per item.
"""
import json
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

from screen import OUT, evidence_dir

ITEM_COUNT = {"3-4": 20, "3-2": 7, "4-1": 23, "2-1": 4, "2-3": 7, "3-1": 3, "3-3": 9, "5-1": 16, "5-2": 10}
# Grading points posted 2026-11-17 (assignments/saiten_kijun.txt): the assignment title on the
# first line of page 1, a frame around every screenshot, page numbers. Titles are used when
# --title is not given; the frame and the page numbers are always added.
TITLES = {"5-1": "【演習課題5-1】RIPの導入②", "5-2": "【演習課題5-2】モジュールの追加"}
# The captions of these carry their own circled number (one number covers several shots).
MARK_IN_TITLE = set()
# 6-1 on: one table per exercise (exercises.py) gives the title, the count and the marks
from exercises import EX as _EX, make_plan as _make_plan  # noqa: E402

for _k, _e in _EX.items():
    ITEM_COUNT[_k] = len(_make_plan(_e["groups"], "S"))
    TITLES[_k] = _e["title"]
    MARK_IN_TITLE.add(_k)
PAGE_W, PAGE_H, MARGIN = 210, 297, 18  # A4, mm
CAPTION_MM = 22  # room left for the caption (and the optional title) above the image


def arg(flag, default=None):
    if flag in sys.argv:
        i = sys.argv.index(flag)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def circled(n):
    if 1 <= n <= 20:
        return chr(0x2460 + n - 1)
    if 21 <= n <= 35:  # U+3251..325F (the assignment of ex_4-1 uses up to 23)
        return chr(0x3251 + n - 21)
    return f"({n})"


def image_size(path):
    """(width, height) in pixels, read from the PNG header (no Pillow needed)."""
    with open(path, "rb") as f:
        head = f.read(24)
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def set_font(doc, name="游ゴシック", size=11):
    style = doc.styles["Normal"]
    style.font.name = name
    style.font.size = Pt(size)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), name)  # Japanese text uses this one


def add_frame(inline_shape):
    """A thin black line around a picture (grading point: screenshots have a frame)."""
    from docx.oxml import parse_xml

    sp_pr = inline_shape._inline.graphic.graphicData.pic.spPr
    sp_pr.append(parse_xml(
        '<a:ln xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" w="9525">'
        '<a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:ln>'))


def add_page_number(section):
    """Centered PAGE field in the footer."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement

    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
        run._r.append(el)


MM_PER_PX = 0.15   # packed layout: 1072 px (a device window) = 161 mm, text readable unzoomed
LINE_MM = 7.5      # one caption / title line (游ゴシック 11 pt in Word), estimated high on purpose


def build_docx_packed(items, docx_path, title=None, own_marks=False):
    """Several items on a page while they fit, as in the teacher's example for ex_5-1
    (grading: no needless pages; caption and its image stay on one page). A caption may have
    line breaks (the assignment's own). Returns the number of pages this layout expects."""
    doc = Document()
    set_font(doc)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(PAGE_W), Mm(PAGE_H)
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Mm(MARGIN))
    add_page_number(sec)
    max_w, usable = PAGE_W - 2 * MARGIN, PAGE_H - 2 * MARGIN - 12  # 12 mm kept for the footer
    pages, used = 1, 0.0
    if title:
        p = doc.add_paragraph(title)
        p.paragraph_format.space_after = Pt(0)
        used += LINE_MM
    for e in items:
        cap_lines = e["title"].split("\n")
        w_px, h_px = image_size(e["file"])
        w_mm = min(max_w, w_px * MM_PER_PX)
        h_mm = w_mm * h_px / w_px
        limit = usable - LINE_MM * (len(cap_lines) + 1) - 8
        if h_mm > limit:
            w_mm, h_mm = w_mm * limit / h_mm, limit
        need = LINE_MM * len(cap_lines) + h_mm + 8
        cap = doc.add_paragraph()
        cap.paragraph_format.keep_with_next = True
        cap.paragraph_format.space_after = Pt(0)
        if used and used + need > usable:
            cap.paragraph_format.page_break_before = True
            pages, used = pages + 1, 0.0
        elif used > LINE_MM:  # not right under the title
            cap.paragraph_format.space_before = Pt(10)
            used += 4
        run = cap.add_run(("" if own_marks else circled(e["no"])) + cap_lines[0])
        for line in cap_lines[1:]:
            run.add_break()
            run.add_text(line)
        pic = doc.add_paragraph()
        pic.paragraph_format.space_after = Pt(0)
        add_frame(pic.add_run().add_picture(e["file"], width=Mm(w_mm)))
        used += need
    doc.save(docx_path)
    return pages


def build_docx(items, docx_path, title=None):
    doc = Document()
    set_font(doc)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(PAGE_W), Mm(PAGE_H)
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Mm(MARGIN))
    add_page_number(sec)
    max_w = PAGE_W - 2 * MARGIN
    max_h = PAGE_H - 2 * MARGIN - CAPTION_MM

    for i, e in enumerate(items):
        if i == 0 and title:
            doc.add_paragraph(title)
        doc.add_paragraph(f"{circled(e['no'])} {e['title']}")
        w_px, h_px = image_size(e["file"])
        w_mm = min(max_w, max_h * w_px / h_px)  # fit inside the page, keep the aspect ratio
        pic = doc.add_paragraph()
        add_frame(pic.add_run().add_picture(e["file"], width=Mm(w_mm)))
        if i < len(items) - 1:
            pic.add_run().add_break(WD_BREAK.PAGE)  # same as Ctrl+Enter
    doc.save(docx_path)


def to_pdf(docx_path, pdf_path):
    """Convert with Word (COM). Returns the page count Word reports."""
    import win32com.client

    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        doc = word.Documents.Open(str(docx_path), ReadOnly=True)
        pages = doc.ComputeStatistics(2)  # wdStatisticPages
        doc.SaveAs2(str(pdf_path), FileFormat=17)  # wdFormatPDF
        doc.Close(False)
    finally:
        word.Quit()
    return pages


def main():
    if len(sys.argv) < 2 or sys.argv[1].startswith("--"):
        print(__doc__)
        return 1
    sid = sys.argv[1]
    ex = arg("--ex", "3-4")
    manifest = evidence_dir(sid, ex) / "manifest.json"
    if not manifest.exists():
        print("no manifest:", manifest, "- run shoot_all.py first")
        return 2
    items = sorted(json.loads(manifest.read_text(encoding="utf-8")), key=lambda e: e["no"])

    problems = [f"{e['no']:02d}: {'FAIL' if not e['ok'] else 'missing image'} ({e['note']})"
                for e in items if not e["ok"] or not e["file"] or not Path(e["file"]).exists()]
    numbers = [e["no"] for e in items]
    if numbers != list(range(1, ITEM_COUNT[ex] + 1)):
        problems.append(f"items are {numbers}, expected 1..{ITEM_COUNT[ex]}")
    if problems:
        print("not complete:\n  " + "\n  ".join(problems))
        if "--allow-fail" not in sys.argv:
            print(f"retake with `python shoot_all.py {sid} --only ...`, or pass --allow-fail for a draft")
            return 2
        items = [e for e in items if e["file"] and Path(e["file"]).exists()]

    # the assignment names the file ex_X-Y_kXXXcXXXX.pdf (lower case); device names keep S1234567
    docx_path = OUT / f"ex_{ex}_{sid.lower()}.docx"
    pdf_path = OUT / f"ex_{ex}_{sid.lower()}.pdf"
    expected = len(items)
    if ex in TITLES:  # the layout of the teacher's example
        expected = build_docx_packed(items, docx_path, arg("--title") or TITLES[ex], ex in MARK_IN_TITLE)
    else:
        build_docx(items, docx_path, arg("--title"))
    print("docx:", docx_path)
    pages = to_pdf(docx_path, pdf_path)
    ok = pdf_path.exists() and pages == expected
    print(f"pdf: {pdf_path} ({pdf_path.stat().st_size if pdf_path.exists() else 0} bytes, "
          f"{pages} pages, {expected} expected, {len(items)} items) -> {'OK' if ok else 'CHECK'}")
    return 0 if ok and not problems else 2


if __name__ == "__main__":
    sys.exit(main())
