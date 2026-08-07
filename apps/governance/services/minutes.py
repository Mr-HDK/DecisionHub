from collections import OrderedDict
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils import timezone
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image, KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph,
    SimpleDocTemplate, Spacer, Table, TableStyle,
)

BRAND_BLUE = "2F75B5"
BRAND_RED = "C00000"
LIGHT_GREY = "D9D9D9"
INK = "1F1F1F"


def _participant_name(participant):
    if participant.user_id:
        return participant.user.get_full_name() or participant.user.username
    return participant.external_name


def minutes_data(meeting):
    participants = OrderedDict()
    for participant in meeting.participants.select_related("user").order_by("meeting_role", "external_name"):
        role = participant.meeting_role or "Participants"
        participants.setdefault(role, []).append({
            "name": _participant_name(participant),
            "function": participant.function,
            "present": participant.is_present,
        })
    decisions = list(meeting.decisions.select_related("project", "follow_up_owner").prefetch_related("actions__assignee"))
    actions = [action for decision in decisions for action in decision.actions.all()]
    objectives = []
    for line in meeting.agenda.splitlines():
        cleaned = line.strip().lstrip("-•0123456789. ").strip()
        if cleaned:
            objectives.append(cleaned)
    return {
        "meeting": meeting,
        "participants": participants,
        "decisions": decisions,
        "actions": actions,
        "projects": [relation.project for relation in meeting.meeting_projects.select_related("project")],
        "objectives": objectives,
    }


def _set_cell_fill(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), fill)


def _set_cell_border(cell, color=BRAND_BLUE, size="6"):
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "bottom", "right"):
        tag = f"w:{edge}"
        element = borders.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), size)
        element.set(qn("w:color"), color)


def _format_run(run, *, size=11, bold=False, color=INK, italic=False):
    run.font.name = "Century Gothic"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Century Gothic")
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = RGBColor.from_string(color)


def _section_band(document, title):
    table = document.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = table.cell(0, 0)
    _set_cell_fill(cell, LIGHT_GREY)
    _set_cell_border(cell)
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run(title)
    _format_run(run, size=14, bold=True, color=BRAND_BLUE)
    document.add_paragraph().paragraph_format.space_after = Pt(0)


def _add_page_field(paragraph):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instruction, end])


def generate_minutes_docx(meeting):
    data = minutes_data(meeting)
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin, section.bottom_margin = Cm(1.2), Cm(1.5)
    section.left_margin, section.right_margin = Cm(1.8), Cm(1.6)
    section.header_distance, section.footer_distance = Cm(.5), Cm(.6)

    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Century Gothic", Pt(10.5)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Century Gothic")
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.08

    logo_path = Path(settings.BASE_DIR) / "static" / "img" / "oss-logo.png"
    if logo_path.exists():
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(4)
        paragraph.add_run().add_picture(str(logo_path), width=Inches(3.35))

    title = document.add_paragraph()
    title.paragraph_format.space_after = Pt(2)
    _format_run(title.add_run(f"RÉUNION DU COMITÉ DU {meeting.committee.code.upper()}"), size=18, bold=True, color=BRAND_RED)
    subtitle = document.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(4)
    _format_run(subtitle.add_run(meeting.location or "Lieu à confirmer"), size=12, color="7F7F7F")

    metadata = document.add_table(rows=1, cols=2)
    metadata.alignment = WD_TABLE_ALIGNMENT.CENTER
    values = [
        f"Date : {timezone.localtime(meeting.starts_at):%d/%m/%Y}",
        f"Heure : {timezone.localtime(meeting.starts_at):%H:%M} – {timezone.localtime(meeting.ends_at):%H:%M}",
    ]
    for cell, value in zip(metadata.rows[0].cells, values):
        _set_cell_border(cell)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        _format_run(cell.paragraphs[0].add_run(value), size=11, bold=True)

    _section_band(document, "Objectifs de la réunion")
    if data["objectives"]:
        for objective in data["objectives"]:
            paragraph = document.add_paragraph(style="List Bullet")
            paragraph.paragraph_format.left_indent = Cm(.8)
            _format_run(paragraph.add_run(objective), size=10.5)
    else:
        _format_run(document.add_paragraph().add_run("Objectifs à compléter."), italic=True, color="7F7F7F")

    _section_band(document, "Participants")
    if data["participants"]:
        for role, people in data["participants"].items():
            paragraph = document.add_paragraph()
            _format_run(paragraph.add_run(role), bold=True)
            for person in people:
                suffix = f" — {person['function']}" if person["function"] else ""
                presence = "" if person["present"] else " (absent)"
                _format_run(document.add_paragraph(f"{person['name']}{suffix}{presence}").runs[0])
    else:
        _format_run(document.add_paragraph().add_run("Aucun participant enregistré."), italic=True, color="7F7F7F")

    _section_band(document, "Activités")
    if meeting.summary:
        paragraph = document.add_paragraph(meeting.summary)
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    for project in data["projects"]:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(8)
        _format_run(paragraph.add_run(project.title), size=13, bold=True, color=BRAND_BLUE)
        if project.description:
            document.add_paragraph(project.description)
        if project.next_action:
            lead = document.add_paragraph()
            _format_run(lead.add_run("Prochaine action : "), bold=True)
            _format_run(lead.add_run(project.next_action))
    for decision in data["decisions"]:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(8)
        _format_run(paragraph.add_run(decision.title), size=12, bold=True, color=BRAND_BLUE)
        document.add_paragraph(decision.description)
        if decision.expected_result:
            result = document.add_paragraph()
            _format_run(result.add_run("Résultat attendu : "), bold=True)
            _format_run(result.add_run(decision.expected_result))

    _section_band(document, "Décisions et actions")
    actions = data["actions"]
    if actions:
        table = document.add_table(rows=1, cols=3)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.style = "Table Grid"
        headers = ["Action", "Responsable", "Échéance"]
        for cell, header in zip(table.rows[0].cells, headers):
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            _format_run(cell.paragraphs[0].add_run(header), bold=True, color=BRAND_BLUE)
            cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        for action in actions:
            cells = table.add_row().cells
            values = [
                action.title,
                action.assignee.get_full_name() or action.assignee.username,
                action.due_date.strftime("%d/%m/%Y") if action.due_date else "À définir",
            ]
            for cell, value in zip(cells, values):
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                _format_run(cell.paragraphs[0].add_run(value), size=9.5)
        widths = [Cm(10.2), Cm(5.3), Cm(2.7)]
        for row in table.rows:
            for cell, width in zip(row.cells, widths):
                cell.width = width
    else:
        _format_run(document.add_paragraph().add_run("Aucune action enregistrée."), italic=True, color="7F7F7F")

    if meeting.minutes_conclusion:
        _section_band(document, "Conclusion")
        conclusion = document.add_paragraph(meeting.minutes_conclusion)
        conclusion.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _format_run(footer.add_run("P. "), size=9)
    _add_page_field(footer)
    _format_run(footer.add_run("   MINUTES"), size=9, bold=True)

    output = BytesIO()
    document.save(output)
    return output.getvalue()


def _pdf_styles():
    styles = getSampleStyleSheet()
    return {
        "body": ParagraphStyle("PVBody", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13, textColor=colors.HexColor(f"#{INK}"), spaceAfter=5),
        "title": ParagraphStyle("PVTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=18, leading=21, textColor=colors.HexColor(f"#{BRAND_RED}"), alignment=TA_LEFT, spaceAfter=3),
        "subtitle": ParagraphStyle("PVSubtitle", parent=styles["BodyText"], fontName="Helvetica", fontSize=11, textColor=colors.HexColor("#7F7F7F"), spaceAfter=5),
        "heading": ParagraphStyle("PVHeading", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=colors.HexColor(f"#{BRAND_BLUE}"), spaceBefore=7, spaceAfter=5),
        "small": ParagraphStyle("PVSmall", parent=styles["BodyText"], fontName="Helvetica", fontSize=8.5, leading=11),
    }


def _pdf_band(title, styles):
    table = Table([[Paragraph(escape(title), styles["heading"])]], colWidths=[181 * mm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(f"#{LIGHT_GREY}")),
        ("BOX", (0, 0), (-1, -1), .6, colors.HexColor(f"#{BRAND_BLUE}")),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return table


def generate_minutes_pdf(meeting):
    data = minutes_data(meeting)
    output = BytesIO()
    styles = _pdf_styles()

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8.5)
        canvas.drawRightString(195 * mm, 9 * mm, f"P. {doc.page}    MINUTES")
        canvas.setStrokeColor(colors.HexColor("#B7B7B7"))
        canvas.line(15 * mm, 13 * mm, 195 * mm, 13 * mm)
        canvas.restoreState()

    doc = SimpleDocTemplate(output, pagesize=A4, rightMargin=15 * mm, leftMargin=15 * mm, topMargin=12 * mm, bottomMargin=18 * mm, title=f"PV {meeting.committee.code.upper()} — {meeting.title}")
    story = []
    logo_path = Path(settings.BASE_DIR) / "static" / "img" / "oss-logo.png"
    if logo_path.exists():
        story.extend([Image(str(logo_path), width=84 * mm, height=25.4 * mm), Spacer(1, 2 * mm)])
    story.append(Paragraph(escape(f"RÉUNION DU COMITÉ DU {meeting.committee.code.upper()}"), styles["title"]))
    story.append(Paragraph(escape(meeting.location or "Lieu à confirmer"), styles["subtitle"]))
    metadata = Table([[
        Paragraph(f"<b>Date :</b> {timezone.localtime(meeting.starts_at):%d/%m/%Y}", styles["body"]),
        Paragraph(f"<b>Heure :</b> {timezone.localtime(meeting.starts_at):%H:%M} – {timezone.localtime(meeting.ends_at):%H:%M}", styles["body"]),
    ]], colWidths=[90.5 * mm, 90.5 * mm])
    metadata.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .6, colors.HexColor(f"#{BRAND_BLUE}")), ("INNERGRID", (0, 0), (-1, -1), .6, colors.HexColor(f"#{BRAND_BLUE}")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.extend([metadata, _pdf_band("Objectifs de la réunion", styles)])
    if data["objectives"]:
        story.append(ListFlowable([ListItem(Paragraph(escape(item), styles["body"])) for item in data["objectives"]], bulletType="bullet", leftIndent=16, bulletColor=colors.HexColor(f"#{BRAND_BLUE}")))
    else:
        story.append(Paragraph("<i>Objectifs à compléter.</i>", styles["body"]))
    story.append(_pdf_band("Participants", styles))
    if data["participants"]:
        for role, people in data["participants"].items():
            story.append(Paragraph(f"<b>{escape(role)}</b>", styles["body"]))
            for person in people:
                suffix = f" — {person['function']}" if person["function"] else ""
                presence = "" if person["present"] else " (absent)"
                story.append(Paragraph(escape(f"{person['name']}{suffix}{presence}"), styles["body"]))
    else:
        story.append(Paragraph("<i>Aucun participant enregistré.</i>", styles["body"]))
    story.append(_pdf_band("Activités", styles))
    if meeting.summary:
        story.append(Paragraph(escape(meeting.summary), styles["body"]))
    for project in data["projects"]:
        block = [Paragraph(escape(project.title), styles["heading"])]
        if project.description:
            block.append(Paragraph(escape(project.description), styles["body"]))
        if project.next_action:
            block.append(Paragraph(f"<b>Prochaine action :</b> {escape(project.next_action)}", styles["body"]))
        story.append(KeepTogether(block))
    for decision in data["decisions"]:
        block = [Paragraph(escape(decision.title), styles["heading"]), Paragraph(escape(decision.description), styles["body"])]
        if decision.expected_result:
            block.append(Paragraph(f"<b>Résultat attendu :</b> {escape(decision.expected_result)}", styles["body"]))
        story.append(KeepTogether(block))
    story.append(_pdf_band("Décisions et actions", styles))
    if data["actions"]:
        rows = [[Paragraph("<b>Action</b>", styles["small"]), Paragraph("<b>Responsable</b>", styles["small"]), Paragraph("<b>Échéance</b>", styles["small"])]]
        for action in data["actions"]:
            rows.append([
                Paragraph(escape(action.title), styles["small"]),
                Paragraph(escape(action.assignee.get_full_name() or action.assignee.username), styles["small"]),
                Paragraph(action.due_date.strftime("%d/%m/%Y") if action.due_date else "À définir", styles["small"]),
            ])
        table = Table(rows, colWidths=[100 * mm, 55 * mm, 26 * mm], repeatRows=1)
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), .5, colors.HexColor("#333333")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor(f"#{BRAND_BLUE}")),
            ("ALIGN", (0, 0), (-1, 0), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(table)
    else:
        story.append(Paragraph("<i>Aucune action enregistrée.</i>", styles["body"]))
    if meeting.minutes_conclusion:
        story.extend([
            _pdf_band("Conclusion", styles),
            Paragraph(escape(meeting.minutes_conclusion), styles["body"]),
        ])
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
