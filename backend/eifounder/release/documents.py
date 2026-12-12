"""Render persisted Markdown into selectable PDF and editable DOCX without resource loading."""

import re
from dataclasses import dataclass, field
from html import escape
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import reportlab
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from markdown_it import MarkdownIt
from markdown_it.token import Token
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, TableStyle

XML_CONTROL = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\uFFFE\uFFFF]")
PARSER = MarkdownIt("commonmark", {"html": False, "maxNesting": 12}).enable("table")
GREEN = "#244638"
MARGIN = 49
FONTS = Path(reportlab.__file__).parent / "fonts"
for face, suffix in (
    ("Editorial", ""),
    ("EditorialBold", "Bd"),
    ("EditorialItalic", "It"),
    ("EditorialBoldItalic", "BI"),
):
    pdfmetrics.registerFont(TTFont(face, str(FONTS / f"Vera{suffix}.ttf")))
pdfmetrics.registerFontFamily(
    "Editorial",
    normal="Editorial",
    bold="EditorialBold",
    italic="EditorialItalic",
    boldItalic="EditorialBoldItalic",
)


@dataclass
class Span:
    text: str
    bold: bool = False
    italic: bool = False
    link: str | None = None

    def __post_init__(self):
        self.text = XML_CONTROL.sub("", self.text)


@dataclass
class Block:
    kind: str
    spans: list[Span] = field(default_factory=list)
    rows: list[list[list[Span]]] = field(default_factory=list)


def safe_link(value: str) -> str | None:
    if len(value) > 1200 or any(c.isspace() or ord(c) < 32 for c in value):
        return None
    try:
        target = urlsplit(value)
        if target.scheme in {"http", "https"} and target.hostname and not target.username:
            if target.username is None and target.password is None:
                return value
    except ValueError:
        pass
    return None


def inline(token: Token) -> list[Span]:
    parts = []
    bold = italic = 0
    link = None
    for item in token.children or []:
        match item.type:
            case "strong_open":
                bold += 1
            case "strong_close":
                bold -= 1
            case "em_open":
                italic += 1
            case "em_close":
                italic -= 1
            case "link_open":
                link = safe_link(item.attrGet("href") or "")
            case "link_close":
                link = None
            case "softbreak" | "hardbreak":
                parts.append(Span("\n"))
            case "text" | "code_inline" | "image":
                parts.append(Span(item.content, bool(bold), bool(italic), link))
    return parts


def blocks(source: str) -> list[Block]:
    result: list[Block] = []
    lists: list[int | None] = []
    pending_prefix = ""
    heading = ""
    table = None
    for token in PARSER.parse(source):
        match token.type:
            case "heading_open":
                heading = token.tag
            case "heading_close":
                heading = ""
            case "bullet_list_open":
                lists.append(None)
            case "ordered_list_open":
                lists.append(int(token.attrGet("start") or 1))
            case "list_item_open":
                number = lists[-1]
                pending_prefix = "  " * (len(lists) - 1) + (
                    "• " if number is None else f"{number}. "
                )
                if number is not None:
                    lists[-1] = number + 1
            case "list_item_close":
                pending_prefix = ""
            case "bullet_list_close" | "ordered_list_close":
                lists.pop()
            case "table_open":
                table = Block("table")
            case "tr_open":
                table.rows.append([])
            case "table_close":
                result.append(table)
                table = None
            case "inline":
                spans = inline(token)
                if table is not None:
                    table.rows[-1].append(spans)
                else:
                    kind = "list" if pending_prefix else heading or "body"
                    prefix = [Span(pending_prefix)] if pending_prefix else []
                    result.append(Block(kind, prefix + spans))
                    pending_prefix = ""
            case "fence" | "code_block":
                result.append(Block("code", [Span(token.content.rstrip())]))
    return result


def pdf_inline(spans: list[Span]) -> str:
    text = []
    for part in spans:
        value = escape(part.text).replace("\n", "<br/>")
        if part.bold:
            value = f"<b>{value}</b>"
        if part.italic:
            value = f"<i>{value}</i>"
        if part.link:
            value = f'<link href="{escape(part.link, quote=True)}" color="{GREEN}">{value}</link>'
        text.append(value)
    return "".join(text)


def pdf(title: str, items: list[Block], page_label: str) -> bytes:
    stream = BytesIO()
    layout = SimpleDocTemplate(
        stream,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
        title=title,
        author="EiFounder",
    )
    base = ParagraphStyle(
        "Editorial body",
        fontName="Editorial",
        fontSize=10,
        textColor=colors.HexColor("#182820"),
        leading=15,
        spaceAfter=7,
        alignment=TA_LEFT,
        splitLongWords=True,
    )
    styles = {
        "title": ParagraphStyle(
            "Title",
            parent=base,
            fontName="EditorialBold",
            fontSize=22,
            leading=27,
            spaceAfter=14,
            keepWithNext=True,
        ),
        "heading": ParagraphStyle(
            "Heading",
            parent=base,
            fontName="EditorialBold",
            fontSize=13,
            leading=18,
            spaceBefore=9,
            keepWithNext=True,
        ),
        "list": ParagraphStyle("List", parent=base, leftIndent=12, firstLineIndent=-9),
        "table": ParagraphStyle("Cell", parent=base, fontSize=8, leading=11, spaceAfter=0),
    }
    story = [Paragraph(escape(title), styles["title"])]
    for item in items:
        if item.kind == "table":
            cells = [
                [Paragraph(pdf_inline(cell), styles["table"]) for cell in row] for row in item.rows
            ]
            columns = max(map(len, cells))
            if columns > 10:
                for row in item.rows:
                    story.append(
                        Paragraph(
                            pdf_inline([part for cell in row for part in [*cell, Span(" | ")]]),
                            base,
                        )
                    )
                continue
            table = LongTable(
                cells,
                colWidths=[(layout.width - 12) / columns] * columns,
                repeatRows=1,
                splitInRow=1,
                hAlign="LEFT",
            )
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8efe9")),
                        ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor(GREEN)),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )
            story.append(table)
        else:
            style = styles["heading"] if item.kind.startswith("h") else styles.get(item.kind, base)
            story.append(Paragraph(pdf_inline(item.spans) or " ", style))

    def footer(canvas, document):
        canvas.setFont("Editorial", 8)
        canvas.setFillColor(colors.HexColor(GREEN))
        canvas.drawString(MARGIN, 28, "EiFounder")
        canvas.drawRightString(A4[0] - MARGIN, 28, f"{page_label} {document.page}")

    layout.build(story, onFirstPage=footer, onLaterPages=footer)
    return stream.getvalue()


def docx_spans(paragraph, spans):
    for part in spans:
        run = paragraph.add_run(part.text)
        run.bold, run.italic = part.bold, part.italic
        if part.link:
            hyperlink = OxmlElement("w:hyperlink")
            relation = paragraph.part.relate_to(
                part.link, RELATIONSHIP_TYPE.HYPERLINK, is_external=True
            )
            hyperlink.set(qn("r:id"), relation)
            run.font.color.rgb = RGBColor.from_string("244638")
            run.underline = True
            hyperlink.append(run._r)
            paragraph._p.append(hyperlink)


def docx(title: str, items: list[Block], locale: str) -> bytes:
    document = Document()
    document.core_properties.title = title
    document.core_properties.author = "EiFounder"
    document.core_properties.language = locale
    section = document.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Mm(19)
    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    normal.paragraph_format.space_after = Pt(7)
    document.add_heading(title, 0)
    for item in items:
        if item.kind == "table":
            table = document.add_table(rows=0, cols=max(map(len, item.rows)))
            table.style = "Light Shading Accent 3"
            for index, row in enumerate(item.rows):
                target = table.add_row()
                if index == 0:
                    target._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
                for cell, spans in zip(target.cells, row, strict=True):
                    docx_spans(cell.paragraphs[0], spans)
        else:
            heading = item.kind.startswith("h")
            paragraph = (
                document.add_heading(level=min(int(item.kind[1:]) + 1, 6))
                if heading
                else document.add_paragraph()
            )
            spans = item.spans
            if item.kind == "list":
                if spans[0].text.strip() == "•":
                    paragraph.style = document.styles["List Bullet"]
                    spans = spans[1:]
                else:
                    paragraph.paragraph_format.left_indent = Mm(5)
            docx_spans(paragraph, spans)
    output = BytesIO()
    document.save(output)
    return output.getvalue()
