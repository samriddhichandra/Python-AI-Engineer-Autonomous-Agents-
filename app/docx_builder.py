"""
Builds the final, polished Word document from the executed plan using
python-docx. Kept separate from the planner/executor so the "tool" used to
produce the artifact (docx generation) is swappable independently of the
agent's reasoning logic -- a small nod to tool orchestration / separation
of concerns.
"""
from __future__ import annotations

import datetime
import os
from typing import List, Tuple

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor, Inches

from app.config import settings
from app.schemas import DocumentPlan, SectionPlan

ACCENT_COLOR = RGBColor(0x1F, 0x4E, 0x79)


def _add_title_page(doc: Document, plan: DocumentPlan, request_text: str) -> None:
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run(plan.title)
    run.font.size = Pt(28)
    run.font.bold = True
    run.font.color.rgb = ACCENT_COLOR

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub_run = subtitle.add_run(plan.document_type)
    sub_run.font.size = Pt(14)
    sub_run.font.color.rgb = RGBColor(0x59, 0x59, 0x59)

    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    meta_run = meta.add_run(
        f"Prepared for: {plan.audience}  |  Date: {datetime.date.today().isoformat()}"
    )
    meta_run.font.size = Pt(10)
    meta_run.font.italic = True

    doc.add_paragraph()

    if plan.assumptions:
        box = doc.add_paragraph()
        box_run = box.add_run("Assumptions made by the agent:")
        box_run.bold = True
        for a in plan.assumptions:
            bullet = doc.add_paragraph(style="List Bullet")
            bullet.add_run(a)
        doc.add_paragraph()

    orig = doc.add_paragraph()
    orig_label = orig.add_run("Original request: ")
    orig_label.italic = True
    orig_label.bold = True
    orig_text = orig.add_run(f"\u201c{request_text.strip()}\u201d")
    orig_text.italic = True

    doc.add_page_break()


def _add_table(doc: Document, content: str) -> None:
    rows = [r.strip() for r in content.strip().splitlines() if r.strip()]
    parsed = [[c.strip() for c in row.split("|")] for row in rows]
    if not parsed:
        return
    n_cols = max(len(r) for r in parsed)
    for r in parsed:
        while len(r) < n_cols:
            r.append("")

    table = doc.add_table(rows=len(parsed), cols=n_cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Light Grid Accent 1"

    for i, row in enumerate(parsed):
        for j, cell_text in enumerate(row):
            cell = table.cell(i, j)
            cell.text = cell_text
            for p in cell.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(10)
                    if i == 0:
                        r.font.bold = True
    doc.add_paragraph()


def _add_section(doc: Document, section: SectionPlan, content: str) -> None:
    heading = doc.add_heading(section.heading, level=1)
    for run in heading.runs:
        run.font.color.rgb = ACCENT_COLOR

    if section.kind == "table":
        _add_table(doc, content)
    elif section.kind == "bullets":
        for line in content.splitlines():
            line = line.strip().lstrip("-").strip()
            if not line:
                continue
            p = doc.add_paragraph(style="List Bullet")
            p.add_run(line)
    else:
        for para in content.split("\n\n") if "\n\n" in content else [content]:
            para = para.strip()
            if para:
                p = doc.add_paragraph(para)
                p.paragraph_format.space_after = Pt(8)


def _add_footer(doc: Document) -> None:
    section = doc.sections[0]
    footer = section.footer
    p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("Generated autonomously by AI Document Agent")
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)


def build_docx(
    plan: DocumentPlan,
    sections_content: List[Tuple[SectionPlan, str]],
    request_text: str,
    file_name: str,
) -> str:
    doc = Document()

    # US Letter margins, sensible defaults
    section = doc.sections[0]
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)

    _add_title_page(doc, plan, request_text)

    for sec, content in sections_content:
        _add_section(doc, sec, content)

    _add_footer(doc)

    out_path = os.path.join(settings.OUTPUT_DIR, file_name)
    doc.save(out_path)
    return out_path
