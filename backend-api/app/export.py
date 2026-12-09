"""Ekspor notulen dari satu job yang statusnya 'done' ke Markdown atau DOCX."""
import io
from datetime import datetime, timezone

from docx import Document


def _items(job: dict) -> list[dict]:
    """Normalisasi action item: terima string atau objek {task, owner, due}."""
    out = []
    for it in job.get("action_items") or []:
        if isinstance(it, str):
            it = {"task": it}
        out.append({"task": it.get("task", ""), "owner": it.get("owner") or "-", "due": it.get("due") or "-"})
    return out


def _title(job: dict) -> str:
    return f"Notulen: {job.get('filename', job['id'])}"


def _created(job: dict) -> str:
    try:
        ts = float(job.get("created_at", 0))
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return "-"


def to_markdown(job: dict) -> str:
    lines = [f"# {_title(job)}", "", f"_Diproses: {_created(job)}_", "", "## Ringkasan", "",
             job.get("summary", "").strip() or "(kosong)", "", "## Keputusan", ""]
    lines += [f"- {d}" for d in job.get("decisions") or []] or ["(tidak ada)"]
    lines += ["", "## Action items", ""]
    items = _items(job)
    if items:
        lines += ["| Tugas | PIC | Tenggat |", "|---|---|---|"]
        lines += [f"| {i['task']} | {i['owner']} | {i['due']} |" for i in items]
    else:
        lines.append("(tidak ada)")
    lines += ["", "## Transkrip", "", job.get("transcript", "").strip(), ""]
    return "\n".join(lines)


def to_docx(job: dict) -> bytes:
    doc = Document()
    doc.add_heading(_title(job), level=1)
    doc.add_paragraph(f"Diproses: {_created(job)}")
    doc.add_heading("Ringkasan", level=2)
    doc.add_paragraph(job.get("summary", "").strip() or "(kosong)")
    doc.add_heading("Keputusan", level=2)
    decisions = job.get("decisions") or []
    for d in decisions:
        doc.add_paragraph(d, style="List Bullet")
    if not decisions:
        doc.add_paragraph("(tidak ada)")
    doc.add_heading("Action items", level=2)
    items = _items(job)
    if items:
        table = doc.add_table(rows=1, cols=3)
        table.style = "Table Grid"
        for cell, text in zip(table.rows[0].cells, ("Tugas", "PIC", "Tenggat")):
            cell.text = text
        for i in items:
            row = table.add_row().cells
            row[0].text, row[1].text, row[2].text = i["task"], i["owner"], i["due"]
    else:
        doc.add_paragraph("(tidak ada)")
    doc.add_heading("Transkrip", level=2)
    doc.add_paragraph(job.get("transcript", "").strip())
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
