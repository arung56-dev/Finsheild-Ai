import io
from datetime import datetime, timezone
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_investigation_pdf(inv_data: dict[str, Any]) -> bytes:
    """Render a structured, audit-ready FinShield AI investigation PDF report."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"FinShield AI Investigation Report - {inv_data['id']}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "FinTitle",
        parent=styles["Heading1"],
        fontSize=16,
        leading=20,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "FinSub",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    h2_style = ParagraphStyle(
        "FinH2",
        parent=styles["Heading2"],
        fontSize=11.5,
        leading=15,
        textColor=colors.HexColor("#0369A1"),
        spaceBefore=10,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "FinBody",
        parent=styles["Normal"],
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=3,
    )

    elements: list[Any] = []
    elements.append(Paragraph("FinShield AI — Investigation Dossier", title_style))
    elements.append(
        Paragraph(
            f"Incident ID: <b>{inv_data['id']}</b> | Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} | Environment: Simulated Demonstration Telemetry",
            subtitle_style,
        )
    )

    # 1. Incident Summary & Risk Assessment
    elements.append(Paragraph("1. Incident Summary & Risk Assessment", h2_style))
    summary_rows = [
        ["Incident Title", inv_data.get("incident_title", "")],
        ["Primary Account", inv_data.get("primary_account_id", "")],
        ["Related Accounts", ", ".join(inv_data.get("related_account_ids", []))],
        [
            "Modules Involved",
            ", ".join(m.replace("_", " ").title() for m in inv_data.get("modules_involved", [])),
        ],
        [
            "Overall Risk Score",
            f"{inv_data.get('overall_risk_score', 0):.1f} / 100 ({inv_data.get('risk_level', 'Low')})",
        ],
        [
            "Correlation / Confidence",
            f"Correlation: {inv_data.get('correlation_score', 0):.0f}/100 | Confidence: {inv_data.get('confidence', 0):.0%}",
        ],
        ["Investigation Status", inv_data.get("status", "New")],
        ["Decision Summary", inv_data.get("decision_summary") or "Pending investigator disposition"],
    ]
    summary_table = Table(summary_rows, colWidths=[45 * mm, 130 * mm])
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#0F172A")),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(summary_table)
    elements.append(Spacer(1, 6))
    elements.append(Paragraph(inv_data.get("summary_text", ""), body_style))

    # 2. Accounts Involved
    accounts = inv_data.get("accounts", [])
    if accounts:
        elements.append(Paragraph("2. Accounts Involved", h2_style))
        acc_rows = [["Account ID", "Holder", "Type", "Location", "Status", "Risk"]]
        for a in accounts[:15]:
            acc_rows.append(
                [
                    a["id"],
                    a["holder_name"],
                    a["account_type"],
                    a["home_location"],
                    a["status"],
                    f"{a['risk_score']:.0f} ({a['risk_level']})",
                ]
            )
        t_acc = Table(acc_rows, colWidths=[24 * mm, 40 * mm, 20 * mm, 36 * mm, 24 * mm, 31 * mm])
        t_acc.setStyle(_grid_table_style())
        elements.append(t_acc)

    # 3. Suspicious Transactions
    txs = inv_data.get("transactions", [])
    if txs:
        elements.append(Paragraph("3. Suspicious & Related Transactions", h2_style))
        tx_rows = [["Tx ID", "From -> To", "Amount (INR)", "Timestamp", "Risk"]]
        for tx in txs[:15]:
            tx_rows.append(
                [
                    tx["id"],
                    f"{tx['sender_account_id']} -> {tx['receiver_account_id']}",
                    f"{tx['amount']:,.2f}",
                    str(tx["timestamp"])[:19].replace("T", " "),
                    f"{tx['risk_score']:.0f} ({tx['risk_level']})",
                ]
            )
        t_tx = Table(tx_rows, colWidths=[30 * mm, 46 * mm, 28 * mm, 40 * mm, 31 * mm])
        t_tx.setStyle(_grid_table_style())
        elements.append(t_tx)

    # 4. Login Anomalies
    logins = inv_data.get("login_events", [])
    if logins:
        elements.append(Paragraph("4. Login & Device Anomalies", h2_style))
        log_rows = [["Login ID", "Account", "Device", "Approx. Location", "Status", "Risk"]]
        for l in logins[:10]:
            log_rows.append(
                [
                    l["id"],
                    l["account_id"],
                    l["device_name"][:22],
                    l["approx_location"][:22],
                    l["login_status"],
                    f"{l['risk_score']:.0f} ({l['risk_level']})",
                ]
            )
        t_log = Table(log_rows, colWidths=[26 * mm, 22 * mm, 38 * mm, 38 * mm, 21 * mm, 30 * mm])
        t_log.setStyle(_grid_table_style())
        elements.append(t_log)

    # 5. Network Relationships
    clusters = inv_data.get("clusters", [])
    if clusters:
        elements.append(Paragraph("5. Network Relationships & Clusters", h2_style))
        for c in clusters:
            elements.append(
                Paragraph(
                    f"<b>{c['id']} — {c['cluster_name']}</b> (Network Risk: {c['network_risk_score']:.1f}/100 {c['risk_level']})<br/>"
                    f"Accounts: {', '.join(c['account_ids'])}<br/>"
                    f"Patterns: {', '.join(c['patterns'])}",
                    body_style,
                )
            )

    # 6. Chronological Event Timeline
    timeline = inv_data.get("timeline", [])
    if timeline:
        elements.append(Paragraph("6. Chronological Event Timeline", h2_style))
        tl_rows = [["Timestamp", "Module", "Event", "Summary"]]
        for item in timeline[:20]:
            tl_rows.append(
                [
                    str(item["timestamp"])[:19].replace("T", " "),
                    item["module"],
                    item["event_type"],
                    item["summary"][:75],
                ]
            )
        t_tl = Table(tl_rows, colWidths=[36 * mm, 28 * mm, 32 * mm, 79 * mm])
        t_tl.setStyle(_grid_table_style())
        elements.append(t_tl)

    # 7. Detection Explanations & Evidence References
    exp = inv_data.get("explanation", {})
    elements.append(Paragraph("7. Detection Explanations & Evidence References", h2_style))
    for label, key in [
        ("Observed Facts", "observed_facts"),
        ("Algorithmically Detected Anomalies", "anomalies_detected"),
        ("Analytical Inferences", "inferences"),
    ]:
        items = exp.get(key, [])
        if items:
            elements.append(Paragraph(f"<b>{label}:</b>", body_style))
            for it in items:
                elements.append(Paragraph(f"• {it}", body_style))

    evidences = inv_data.get("evidences", [])
    if evidences:
        elements.append(Spacer(1, 4))
        ev_rows = [["Module", "Type", "Reference ID", "Description"]]
        for e in evidences[:18]:
            ev_rows.append([e["module"], e["evidence_type"], e["reference_id"], e["description"][:75]])
        t_ev = Table(ev_rows, colWidths=[26 * mm, 28 * mm, 30 * mm, 91 * mm])
        t_ev.setStyle(_grid_table_style())
        elements.append(t_ev)

    # 8. Investigator Notes
    notes = inv_data.get("notes", [])
    elements.append(Paragraph("8. Investigator Notes", h2_style))
    if notes:
        for n in notes:
            elements.append(
                Paragraph(
                    f"<b>{n['author_name']}</b> ({str(n['created_at'])[:19].replace('T', ' ')})"
                    + (f" [{n['decision_tag']}]" if n.get("decision_tag") else "")
                    + f": {n['note_text']}",
                    body_style,
                )
            )
    else:
        elements.append(Paragraph("No investigator notes recorded yet.", body_style))

    # 9. Recommended Next Steps
    steps = inv_data.get("recommended_steps", [])
    if steps:
        elements.append(Paragraph("9. Recommended Next Steps", h2_style))
        for idx, s in enumerate(steps, 1):
            elements.append(Paragraph(f"{idx}. {s}", body_style))

    elements.append(Spacer(1, 8))
    elements.append(
        Paragraph(
            "<i>Disclaimer: This report is generated by FinShield AI using simulated demonstration telemetry and algorithmic risk indicators. "
            "Findings represent investigative leads and do not constitute confirmed legal or criminal determination.</i>",
            subtitle_style,
        )
    )

    doc.build(elements)
    return buffer.getvalue()


def _grid_table_style() -> TableStyle:
    return TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]
    )
