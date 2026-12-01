"""PDF documents: report card, homework sheet, handed-in work, fee statement and receipt.
Built with ReportLab (pure Python, no browser needed), in the PledgePoint Edu brand."""
import io
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)
from xml.sax.saxutils import escape

FONT_DIR = Path(settings.BASE_DIR) / "static" / "fonts"
LOGO = Path(settings.BASE_DIR) / "static" / "img" / "pledgepoint-edu-logo.png"
RED, INK, STONE, RULE, PAPER = (colors.HexColor(c) for c in ("#CC2230", "#141722", "#6F6A65", "#CFDCEE", "#FAF8F5"))

_fonts_ready = False


def _fonts():
    global _fonts_ready
    if _fonts_ready:
        return
    for name, file in (("Lexend", "Lexend-Regular.ttf"), ("Lexend-Light", "Lexend-Light.ttf"),
                       ("Lexend-Medium", "Lexend-Medium.ttf"), ("Lexend-SemiBold", "Lexend-SemiBold.ttf")):
        pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / file)))
    pdfmetrics.registerFontFamily("Lexend", normal="Lexend", bold="Lexend-Medium", italic="Lexend-Light",
                                  boldItalic="Lexend-SemiBold")
    _fonts_ready = True


def styles():
    _fonts()
    return {
        "h1": ParagraphStyle("h1", fontName="Lexend-Medium", fontSize=18, leading=22, textColor=INK, spaceAfter=2),
        "h2": ParagraphStyle("h2", fontName="Lexend-Medium", fontSize=12.5, leading=16, textColor=INK,
                             spaceBefore=12, spaceAfter=5),
        "body": ParagraphStyle("body", fontName="Lexend", fontSize=9.5, leading=13.5, textColor=INK),
        "muted": ParagraphStyle("muted", fontName="Lexend", fontSize=8.5, leading=12, textColor=STONE),
        "cell": ParagraphStyle("cell", fontName="Lexend", fontSize=8.8, leading=11.5, textColor=INK),
        "cellr": ParagraphStyle("cellr", fontName="Lexend", fontSize=8.8, leading=11.5, textColor=INK, alignment=TA_RIGHT),
        "head": ParagraphStyle("head", fontName="Lexend-Medium", fontSize=8, leading=10, textColor=STONE),
        "comment": ParagraphStyle("comment", fontName="Lexend", fontSize=9, leading=13, textColor=INK, leftIndent=8,
                                  borderPadding=(2, 0, 2, 6), borderColor=RED, borderWidth=0),
    }


def P(text, style):
    return Paragraph(escape("" if text is None else str(text)).replace("\n", "<br/>"), style)


def num(v):
    """3.0 -> '3', 4.5 -> '4.5'."""
    v = Decimal(v)
    return f"{v:.0f}" if v == v.to_integral_value() else f"{v.normalize():f}"


def _frame(school, title):
    def draw(canvas, doc):
        canvas.saveState()
        w, h = A4
        if LOGO.exists():
            canvas.drawImage(ImageReader(str(LOGO)), 18 * mm, h - 20 * mm, width=42 * mm, height=7.6 * mm,
                             mask="auto", preserveAspectRatio=True)
        canvas.setFont("Lexend-Medium", 9)
        canvas.setFillColor(INK)
        canvas.drawRightString(w - 18 * mm, h - 15 * mm, str(school))
        canvas.setFont("Lexend", 8)
        canvas.setFillColor(STONE)
        canvas.drawRightString(w - 18 * mm, h - 19.5 * mm, title)
        canvas.setStrokeColor(RED)
        canvas.setLineWidth(1)
        canvas.line(18 * mm, h - 24 * mm, w - 18 * mm, h - 24 * mm)
        canvas.setFont("Lexend", 7.5)
        canvas.drawString(18 * mm, 11 * mm, f"Produced {timezone.localtime():%d %B %Y, %H:%M} by PledgePoint Edu")
        canvas.drawRightString(w - 18 * mm, 11 * mm, f"Page {doc.page}")
        canvas.restoreState()
    return draw


def build(story, school, title, filename):
    _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=30 * mm,
                            bottomMargin=18 * mm, title=title, author=str(school), creator="PledgePoint Edu")
    frame = _frame(school, title)
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    resp = HttpResponse(buf.getvalue(), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


def table(rows, widths, money_cols=()):
    s = styles()
    data = []
    for i, r in enumerate(rows):
        if i == 0:
            data.append([P(c, s["head"]) for c in r])
        else:
            data.append([c if hasattr(c, "wrap") else P(c, s["cellr"] if j in money_cols else s["cell"])
                         for j, c in enumerate(r)])
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def money(v):
    return f"{Decimal(v):,.2f}"


# ---------------------------------------------------------------- report card
def report_card(student, school, term=None):
    """Released results only (what the family has already been shown), with teachers' areas of improvement,
    attendance, and sport, clubs, leadership roles and awards."""
    from assessments.analytics import class_average, class_position
    from assessments.models import Exam, ExamResult
    from attendance.services import period_for, summary
    from core.access import student_classes
    from records.models import StudentActivity

    s = styles()
    start, end, term = period_for(school, term)
    title = f"Report: {term.name}" if term else "Progress report"
    story = [P(student, s["h1"]),
             P(", ".join(c.name for c in student_classes(student, school)) or "No current classes", s["muted"]),
             Spacer(1, 6)]
    results = ExamResult.objects.filter(student=student, exam__school_class__school=school,
                                        exam__results_released=True).exclude(exam__kind=Exam.Kind.PRACTICE) \
        .select_related("exam__school_class", "exam__term").order_by("exam__school_class__subject", "exam__released_at")
    if term:
        results = results.filter(exam__term=term)
    rows = [["Subject", "Paper", "Mark", "%", "Grade", "Class average", "Position"]]
    comments = []
    for r in results:
        pos, of = class_position(r) if school.show_class_position else (None, 0)
        avg = class_average(r.exam) if school.show_class_average else None
        pct = None if r.absent else r.percent
        rows.append([r.exam.school_class.subject, r.exam.title,
                     "Absent" if r.absent else (f"{num(r.mark)} / {r.out_of}" if r.mark is not None else "–"),
                     f"{pct}%" if pct is not None else "–", school.grade_for(pct) if pct is not None else "",
                     f"{avg}%" if avg is not None else "", f"{pos} of {of}" if pos else ""])
        topics = ", ".join(t.name for t in r.improvement_topics.all())
        if r.improvement_comment or topics:
            comments.append((f"{r.exam.school_class.subject}: {r.exam.title}", topics, r.improvement_comment,
                             r.updated_by))
    story.append(P("Results", s["h2"]))
    if len(rows) > 1:
        story.append(table(rows, [32 * mm, 34 * mm, 22 * mm, 13 * mm, 14 * mm, 24 * mm, 20 * mm]))
    else:
        story.append(P("No released results for this period yet.", s["muted"]))
    if comments:
        story.append(P("Areas of improvement", s["h2"]))
        for head, topics, text, by in comments:
            block = [P(head, ParagraphStyle("ch", parent=s["body"], fontName="Lexend-Medium"))]
            if topics:
                block.append(P(f"Topics: {topics}", s["muted"]))
            if text:
                block.append(P(text, s["body"]))
            if by:
                block.append(P(str(by), s["muted"]))
            block.append(Spacer(1, 5))
            story.append(KeepTogether(block))
    att = summary(student, school, start, end)
    story.append(P("Attendance", s["h2"]))
    if att["total"]:
        story.append(table([["Present", "Late", "Absent", "Absent with permission", "Attendance"],
                            [att["present"], att["late"], att["absent"], att["excused"], f"{att['percent']}%"]],
                           [30 * mm] * 4 + [30 * mm]))
        story.append(P(f"From {start:%d %b %Y} to {end:%d %b %Y}, across all class registers.", s["muted"]))
    else:
        story.append(P("No registers recorded for this period.", s["muted"]))
    acts = StudentActivity.objects.filter(school=school, student=student).select_related("term")
    if term:
        acts = acts.filter(year__in={term.starts_on.year, term.ends_on.year})
    if acts:
        story.append(P("Sport, clubs, leadership and awards", s["h2"]))
        story.append(table([["Type", "Name", "Detail", "When"]] +
                           [[a.get_kind_display(), a.title, a.detail, a.term.name if a.term else str(a.year)]
                            for a in acts], [32 * mm, 50 * mm, 58 * mm, 30 * mm]))
    name = f"report-{student.first_name}-{student.last_name}-{(term.name if term else 'progress')}".lower().replace(" ", "-")
    return build(story, school, title, f"{name}.pdf")


# ---------------------------------------------------------------- homework
def homework_sheet(hw):
    s = styles()
    story = [P(hw.title, s["h1"]),
             P(f"{hw.school_class.name}. Due {timezone.localtime(hw.due_at):%A %d %B %Y, %H:%M}"
               f"{f'. Out of {hw.max_mark}' if hw.max_mark else ''}", s["muted"]), Spacer(1, 10)]
    if hw.topics.exists():
        story.append(P("Topics: " + ", ".join(t.name for t in hw.topics.all()), s["muted"]))
    story += [P("Instructions", s["h2"]), P(hw.instructions or "See your teacher's instructions in class.", s["body"])]
    att = list(hw.attachments.all())
    if att:
        story.append(P("Attachments (open them in the app)", s["h2"]))
        for a in att:
            story.append(P(f"• {a.original_name}", s["body"]))
    story += [Spacer(1, 14), P("Hand in on PledgePoint Edu: type your answer or photograph your exercise book.", s["muted"])]
    return build(story, hw.school_class.school, "Homework", f"homework-{hw.pk}.pdf")


def submission_pdf(sub):
    s = styles()
    hw = sub.homework
    story = [P(f"{sub.student}: {hw.title}", s["h1"]),
             P(f"{hw.school_class.name}. Handed in {timezone.localtime(sub.submitted_at):%d %B %Y, %H:%M}"
               f"{' (after the due time)' if sub.is_late else ''}", s["muted"])]
    if sub.state == sub.State.RETURNED:
        mark = f"{num(sub.mark)} / {hw.max_mark}" if sub.mark is not None and hw.max_mark else "Marked"
        story += [P("Teacher's mark and comment", s["h2"]), P(mark, s["body"])]
        if sub.teacher_comment:
            story.append(P(sub.teacher_comment, s["body"]))
        if sub.marked_by:
            story.append(P(f"{sub.marked_by}, {timezone.localtime(sub.marked_at):%d %B %Y}", s["muted"]))
    if sub.text:
        story += [P("Answer", s["h2"]), P(sub.text, s["body"])]
    for f in sub.files.all():
        if f.is_image:
            try:
                with f.file.open("rb") as fh:
                    data = io.BytesIO(fh.read())
                img = ImageReader(data)
                iw, ih = img.getSize()
                maxw, maxh = 174 * mm, 220 * mm
                scale = min(maxw / iw, maxh / ih)
                story += [PageBreak(), P(f.original_name or "Page", s["muted"]), Spacer(1, 4),
                          Image(data, width=iw * scale, height=ih * scale)]
            except Exception:
                story.append(P(f"{f.original_name}: this photo couldn't be added. Open it in the app.", s["muted"]))
        else:
            story.append(P(f"Attached file: {f.original_name} (open it in the app)", s["muted"]))
    return build(story, hw.school_class.school, "Handed-in work", f"work-{sub.student.first_name}-{hw.pk}.pdf".lower())


# ---------------------------------------------------------------- fees
def fee_statement(student, school):
    from fees.models import Charge, Payment
    from fees.services import balances

    s = styles()
    story = [P(f"Fees statement: {student}", s["h1"]), P(f"As at {timezone.localdate():%d %B %Y}", s["muted"])]
    for b in balances(student, school):
        cur = b["currency"]
        story.append(P(f"{cur}", s["h2"]))
        rows = [["Date", "Item", "Charged", "Paid", "Balance"]]
        events = [(c.due_date, 0, c.title + (f" ({c.get_category_display()})" if c.category != "tuition" else ""), c.amount, None)
                  for c in Charge.objects.filter(school=school, student=student, currency=cur, is_cancelled=False)]
        events += [(p.paid_on, 1, f"Payment, {p.get_method_display()}" + (f", receipt {p.receipt_label}" if p.receipt_no else ""),
                    None, p.amount)
                   for p in Payment.objects.filter(school=school, student=student, currency=cur,
                                                   status=Payment.Status.CONFIRMED)]
        running = Decimal("0")
        for when, _, label, charged, paid in sorted(events, key=lambda e: (e[0], e[1])):
            running += (charged or 0) - (paid or 0)
            rows.append([f"{when:%d %b %Y}", label, money(charged) if charged else "", money(paid) if paid else "",
                         money(running)])
        story.append(table(rows, [24 * mm, 76 * mm, 24 * mm, 24 * mm, 26 * mm], money_cols=(2, 3, 4)))
        line = f"Balance owed: {cur} {money(b['balance'])}" if b["balance"] > 0 else \
            (f"In credit: {cur} {money(-b['balance'])}" if b["balance"] < 0 else "Fully paid")
        story.append(Spacer(1, 4))
        story.append(P(line, ParagraphStyle("bal", parent=s["body"], fontName="Lexend-Medium")))
        if b["pending"]:
            story.append(P(f"Waiting for the school to confirm: {cur} {money(b['pending'])}", s["muted"]))
    if len(story) == 2:
        story.append(P("Nothing billed yet.", s["muted"]))
    how = []
    if school.ecocash_details:
        how.append(f"EcoCash: {school.ecocash_details}")
    if school.bank_details:
        how.append(f"Bank transfer: {school.bank_details}")
    if school.cash_details:
        how.append(f"Cash: {school.cash_details}")
    if how:
        story += [P("How to pay", s["h2"])] + [P(h, s["body"]) for h in how]
    return build(story, school, "Fees statement", f"fees-{student.first_name}-{student.last_name}.pdf".lower())


def receipt(p):
    s = styles()
    story = [P(f"Receipt {p.receipt_label}", s["h1"]), Spacer(1, 6),
             table([["Receipt details", ""],
                    ["Received for", str(p.student)],
                    ["Amount", f"{p.currency} {money(p.amount)}"],
                    ["Paid by", p.get_method_display()],
                    ["Reference", p.reference or "–"],
                    ["Date paid", f"{p.paid_on:%d %B %Y}"],
                    ["For", p.for_charge.title if p.for_charge else "Fees account"],
                    ["Confirmed by", f"{p.confirmed_by or 'School'}, {timezone.localtime(p.confirmed_at):%d %B %Y}"]],
                   [40 * mm, 120 * mm]),
             Spacer(1, 10), P("Thank you. Keep this receipt for your records.", s["muted"])]
    return build(story, p.school, "Payment receipt", f"receipt-{p.receipt_label}.pdf")
