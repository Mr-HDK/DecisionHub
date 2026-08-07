from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


HEADERS = ["Comité", "Action", "Décision", "Projet", "Responsable", "Échéance", "Priorité", "Statut", "Avancement"]


def action_rows(actions):
    rows = []
    for action in actions:
        rows.append([
            action.decision.committee.code.upper(),
            action.title,
            action.decision.title,
            action.decision.project.title if action.decision.project else "",
            action.assignee.get_full_name() or action.assignee.username,
            action.due_date,
            action.priority,
            action.get_status_display(),
            action.progress / 100,
        ])
    return rows


def generate_actions_xlsx(actions):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Actions"
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "A5"

    sheet.merge_cells("A1:I1")
    sheet["A1"] = "GOVERNANCE - Suivi des décisions et actions"
    sheet["A1"].font = Font(name="Aptos Display", size=18, bold=True, color="FFFFFF")
    sheet["A1"].fill = PatternFill("solid", fgColor="123B55")
    sheet["A1"].alignment = Alignment(vertical="center")
    sheet.row_dimensions[1].height = 34
    sheet.merge_cells("A2:I2")
    sheet["A2"] = f"Export produit le {timezone.localtime():%d/%m/%Y à %H:%M}"
    sheet["A2"].font = Font(name="Aptos", size=10, italic=True, color="65727A")

    for column, header in enumerate(HEADERS, start=1):
        cell = sheet.cell(row=4, column=column, value=header)
        cell.font = Font(name="Aptos", bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="237B75")
        cell.alignment = Alignment(vertical="center")
    sheet.row_dimensions[4].height = 25

    light_side = Side(style="thin", color="D9D8D1")
    for row_index, row in enumerate(action_rows(actions), start=5):
        for column, value in enumerate(row, start=1):
            cell = sheet.cell(row=row_index, column=column, value=value)
            cell.font = Font(name="Aptos", size=10, color="122934")
            cell.alignment = Alignment(vertical="top", wrap_text=column in {2, 3, 4})
            cell.border = Border(bottom=light_side)
        sheet.cell(row=row_index, column=6).number_format = "yyyy-mm-dd"
        sheet.cell(row=row_index, column=9).number_format = "0%"
        if row_index % 2 == 0:
            for column in range(1, 10):
                sheet.cell(row=row_index, column=column).fill = PatternFill("solid", fgColor="F5F2E9")

    last_row = max(sheet.max_row, 5)
    sheet.auto_filter.ref = f"A4:I{last_row}"
    widths = [12, 34, 32, 26, 24, 14, 10, 16, 14]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def generate_actions_pdf(actions):
    output = BytesIO()
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("ReportTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=18, textColor=colors.HexColor("#123B55"), alignment=0)
    body_style = ParagraphStyle("ReportCell", parent=styles["BodyText"], fontName="Helvetica", fontSize=7.5, leading=9.5)
    header_style = ParagraphStyle("ReportHeader", parent=body_style, fontName="Helvetica-Bold", textColor=colors.white)

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#65727A"))
        canvas.drawString(14 * mm, 9 * mm, "Organisation exemple")
        canvas.drawRightString(283 * mm, 9 * mm, f"Page {document.page}")
        canvas.restoreState()

    document = SimpleDocTemplate(output, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=16 * mm, title="GOVERNANCE - Actions")
    story = [Paragraph("GOVERNANCE - Suivi des décisions et actions", title_style), Paragraph(f"Export produit le {timezone.localtime():%d/%m/%Y à %H:%M}", body_style), Spacer(1, 5 * mm)]
    rows = [[Paragraph(escape(header), header_style) for header in HEADERS]]
    for row in action_rows(actions):
        values = [
            row[0], row[1], row[2], row[3], row[4],
            row[5].strftime("%d/%m/%Y") if row[5] else "-", str(row[6]), row[7], f"{int(row[8] * 100)} %",
        ]
        rows.append([Paragraph(escape(str(value)), body_style) for value in values])
    if len(rows) == 1:
        rows.append([Paragraph("Aucune action pour les filtres sélectionnés.", body_style)] + [""] * 8)
    table = Table(rows, colWidths=[15*mm, 42*mm, 40*mm, 34*mm, 31*mm, 21*mm, 15*mm, 24*mm, 20*mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#237B75")),
        ("GRID", (0, 0), (-1, -1), .35, colors.HexColor("#D9D8D1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F2E9")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
