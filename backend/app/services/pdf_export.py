"""One-page ReportLab compliance dossier generator for audited FinAudit cases (Phase 6).

Run from `backend/` as:
`python -m app.services.pdf_export <case_id_or_request_id> --out path/to/case.pdf`
Generates a single-page PDF containing verdict, risk score, rule IDs, evidence,
explanation, reviewer decision, and the current `audit_log` chain head hash.
"""

import argparse
import json
import sys
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLogEntry, Transfer
from app.db.session import session_scope
from app.services.audit_log import verify_chain
from app.services.review import find_case


def _safe_text(raw: object, limit: int = 260) -> str:
    text = str(raw or "").replace("\u20b9", "INR ").strip()
    if len(text) > limit:
        text = text[: limit - 3] + "..."
    return escape(text)


def generate_case_pdf(
    session: Session,
    case_ref: int | str,
    *,
    output_path: Path | None = None,
) -> bytes:
    """Render a one-page PDF case file for `case_ref` and optionally save to `output_path`."""
    case_row = find_case(session, case_ref)
    tx_row = session.scalar(select(Transfer).where(Transfer.request_id == case_row.request_id))
    chain = verify_chain(session)
    latest_case_log = session.scalar(
        select(AuditLogEntry)
        .where(AuditLogEntry.case_id == case_row.id)
        .order_by(AuditLogEntry.id.desc())
        .limit(1)
    )

    rule_ids: list[str] = json.loads(case_row.rule_ids_json)
    explanation: dict = json.loads(case_row.explanation_json)
    req_data: dict = json.loads(case_row.request_json)

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=0.5 * inch,
        rightMargin=0.5 * inch,
        topMargin=0.45 * inch,
        bottomMargin=0.4 * inch,
        title=f"FinAudit Case {case_row.request_id}",
    )

    base = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "CaseTitle", parent=base["Heading1"], fontSize=14, leading=17, spaceAfter=4
    )
    h2 = ParagraphStyle(
        "SectionH2",
        parent=base["Heading2"],
        fontSize=9.5,
        leading=12,
        textColor=colors.HexColor("#1e3a5f"),
        spaceBefore=6,
        spaceAfter=2,
    )
    body = ParagraphStyle("BodyCompact", parent=base["BodyText"], fontSize=8.3, leading=10.5)
    mono = ParagraphStyle("MonoCompact", parent=base["Code"], fontSize=7.5, leading=9.5)

    amt_str = (
        f"INR {tx_row.amount_inr} (USD {tx_row.amount_usd})"
        if tx_row is not None
        else f"{req_data.get('amount', '')} {req_data.get('currency', '')}"
    )
    ben = req_data.get("beneficiary", {})
    ben_str = f"{ben.get('name', 'N/A')} ({ben.get('country', 'XX')})"

    elements: list[object] = [
        Paragraph(
            f"FinAudit Compliance Case Dossier: {_safe_text(case_row.request_id)}", title_style
        ),
        Paragraph(
            f"<b>Case ID:</b> {case_row.id} &nbsp;|&nbsp; "
            f"<b>Customer:</b> {_safe_text(case_row.customer_id)} &nbsp;|&nbsp; "
            f"<b>Config:</b> {_safe_text(case_row.config_version)} &nbsp;|&nbsp; "
            f"<b>Status:</b> {_safe_text(case_row.status)}",
            body,
        ),
        Spacer(1, 6),
    ]

    summary_rows = [
        ["Verdict", _safe_text(case_row.verdict), "Risk Score", f"{case_row.risk_score} / 100"],
        [
            "Triage Tier",
            _safe_text(case_row.tier),
            "Explanation Source",
            _safe_text(case_row.explanation_source),
        ],
        ["Amount", _safe_text(amt_str, 80), "Beneficiary", _safe_text(ben_str, 80)],
        [
            "Rule IDs",
            _safe_text(", ".join(rule_ids) or "None", 110),
            "Purpose",
            _safe_text(req_data.get("purpose_code", "")),
        ],
    ]
    tbl = Table(summary_rows, colWidths=[1.05 * inch, 2.55 * inch, 1.2 * inch, 2.7 * inch])
    tbl.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef3f8")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#eef3f8")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c7d2df")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elements.append(tbl)

    elements.append(Paragraph("Explanation & Rule Evidence", h2))
    summary_txt = _safe_text(explanation.get("summary", ""), 360)
    elements.append(Paragraph(f"<b>Summary:</b> {summary_txt}", body))
    reasons = explanation.get("reasons") or []
    for item in reasons[:5]:
        rid = _safe_text(item.get("rule_id", ""), 20)
        txt = _safe_text(item.get("text", ""), 210)
        elements.append(Paragraph(f"- <b>[{rid}]</b> {txt}", body))
    next_steps = explanation.get("next_steps") or []
    if next_steps:
        joined = "; ".join(str(s) for s in next_steps[:3])
        elements.append(Paragraph(f"<b>Next Steps:</b> {_safe_text(joined, 260)}", body))

    elements.append(Paragraph("Human Reviewer Decision", h2))
    if case_row.final_decision:
        rev_ts = case_row.reviewed_at.isoformat() if case_row.reviewed_at else ""
        elements.append(
            Paragraph(
                f"<b>Decision:</b> {_safe_text(case_row.final_decision)} &nbsp;|&nbsp; "
                f"<b>Reviewer:</b> {_safe_text(case_row.reviewer)} &nbsp;|&nbsp; "
                f"<b>Reviewed At:</b> {_safe_text(rev_ts)}<br/>"
                f"<b>Reason:</b> {_safe_text(case_row.review_reason, 280)}",
                body,
            )
        )
    else:
        elements.append(
            Paragraph("Pending human review (no reviewer decision recorded yet).", body)
        )

    elements.append(Paragraph("Cryptographic Audit Log Chain Proof", h2))
    case_entry_hash = latest_case_log.entry_hash if latest_case_log is not None else "N/A"
    elements.append(
        Paragraph(
            f"<b>Chain Status:</b> {'VALID' if chain.valid else 'BROKEN'} "
            f"({chain.checked_entries} entries verified)<br/>"
            f"<b>Chain Head Hash:</b> {_safe_text(chain.head_hash, 80)}<br/>"
            f"<b>Case Latest Entry Hash:</b> {_safe_text(case_entry_hash, 80)}",
            mono,
        )
    )

    doc.build(elements)
    pdf_bytes = buffer.getvalue()
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(pdf_bytes)
    return pdf_bytes


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for exporting a single-page compliance case PDF."""
    parser = argparse.ArgumentParser(description="Export one-page FinAudit PDF case dossier.")
    parser.add_argument("case_ref", help="Case integer ID or request_id (e.g. SYN-BATCH-009).")
    parser.add_argument("--out", type=Path, default=None, help="Output PDF path.")
    args = parser.parse_args(argv)
    out_path = args.out or Path(f"case_{args.case_ref}.pdf")
    with session_scope() as session:
        pdf_bytes = generate_case_pdf(session, args.case_ref, output_path=out_path)
    print(f"Wrote {len(pdf_bytes)} bytes to {out_path.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
