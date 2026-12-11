"""One-page Mission Brief PDF (ReportLab). Lines are cut deterministically until the
document fits on one page; the footer says how to reach the full history."""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table

INK = colors.HexColor("#171D22")
PORCELAIN = colors.HexColor("#FAFCF7")
SIGNAL = colors.HexColor("#F6DB42")
SLATE = colors.HexColor("#303B42")
SECONDARY = colors.HexColor("#4B565C")
RULE = colors.HexColor("#A6B0AF")


def _styles(scale: float):
    def style(name, size, *, bold=False, color=INK, **options):
        return ParagraphStyle(
            name, fontName="Helvetica-Bold" if bold else "Helvetica",
            fontSize=size * scale, leading=size * scale * 1.23,
            textColor=color, **options,
        )

    return {
        "brand": style("brand", 9, bold=True),
        "title": style("title", 22, bold=True, color=PORCELAIN),
        "meta": style("meta", 9, color=PORCELAIN),
        "h": style("h", 10.5, bold=True, color=PORCELAIN, backColor=SLATE,
                   spaceBefore=9 * scale, spaceAfter=6 * scale,
                   borderPadding=(2, 7, 2, 7), leftIndent=7, rightIndent=7, keepWithNext=True),
        "line": style("line", 9.5, leftIndent=9, bulletIndent=0, spaceAfter=2.5 * scale),
        "small": style("small", 8.2, color=SECONDARY, spaceAfter=2 * scale),
    }


def _cite(sid, date, location=None):
    loc = f", {escape(location)}" if location else ""
    return f" <b>[{escape(sid)},&nbsp;{escape(date or '')}{loc}]</b>"


def _story(b: dict, st: dict, limits: tuple[int, int, int], photo_path, base_url: str, viewer: str):
    nl, nr, nm = limits
    loc = b["location"]
    kind = "Ship" if loc["kind"] == "ship" else "Cell site"
    code_label = "Vessel code" if loc["kind"] == "ship" else "Site ID"
    meta = (f"{kind} &middot; {code_label} {escape(loc['code'])} &middot; "
            f"Evidence through {escape(b['evidence_through'] or 'n/a')}<br/>"
            f"Generated {escape(b['generated_at'])} for {escape(viewer)}")
    masthead = Table([
        [Paragraph("DeckLog Relate &nbsp; / &nbsp; Mission Brief", st["brand"])],
        [Paragraph(escape(loc["name"]), st["title"])],
        [Paragraph(meta, st["meta"])],
    ], style=[
        ("BACKGROUND", (0, 0), (-1, 0), SIGNAL),
        ("BACKGROUND", (0, 1), (-1, -1), INK),
        ("LEFTPADDING", (0, 0), (-1, -1), 11),
        ("RIGHTPADDING", (0, 0), (-1, -1), 11),
        ("TOPPADDING", (0, 1), (-1, 1), 7),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
    ])
    out = [masthead, Spacer(1, 7)]
    eq = "; ".join(f"{escape(e['label'])} ({escape(e['id'])}, {escape(e['model'] or '?')}, "
                   f"{escape(e['area'])})" for e in b["equipment"])
    out.append(Paragraph(f"<b>Installed equipment ({escape(loc['area_label'].lower())}s)</b><br/>{eq}", st["small"]))

    if b["summary"]:
        out.append(Paragraph("Summary", st["h"]))
        for s in b["summary"]:
            out.append(Paragraph(escape(s["text"]) + _cite(s["sid"], s["date"], s["location"]),
                                 st["line"], bulletText="•"))

    out.append(Paragraph(f"Known here ({len(b['local'])} approved)", st["h"]))
    if not b["local"]:
        out.append(Paragraph("No approved observations recorded at this location yet.", st["line"]))
    for l in b["local"][:nl]:
        eqn = f"{escape(l['equipment'])}: " if l["equipment"] else ""
        out.append(Paragraph(eqn + escape(l["text"]) + _cite(l["sid"], l["date"]), st["line"], bulletText="•"))
    if len(b["local"]) > nl:
        out.append(Paragraph(f"+ {len(b['local']) - nl} older approved notes in the app timeline.", st["small"]))

    out.append(Paragraph("Related observations elsewhere (shared equipment model)", st["h"]))
    if not b["related"]:
        out.append(Paragraph("No approved observations on the same equipment models at other locations.", st["line"]))
    for l in b["related"][:nr]:
        txt = (f"<b>{escape(l['location'])}</b> &middot; same {escape(l['model'])} as this "
               f"{escape(l['via']['here_equipment'].lower())}: {escape(l['text'])}"
               + (" <i>(disputed there; unresolved)</i>" if l.get("contested") else ""))
        out.append(Paragraph(txt + _cite(l["sid"], l["date"], l["location"]), st["line"], bulletText="•"))
    if len(b["related"]) > nr:
        out.append(Paragraph(f"+ {len(b['related']) - nr} more related notes in the app.", st["small"]))
    out.append(Paragraph(escape(b["caveat"]), st["small"]))

    if b["conflicts"] or b["missing"]:
        out.append(Paragraph("Unresolved and missing", st["h"]))
    for c in b["conflicts"]:
        out.append(Paragraph(
            f"Unresolved disagreement ({escape(c['equipment'] or '')}): " + escape(c["b_text"])
            + _cite(c["b_sid"], c["b_date"]) + " versus " + escape(c["a_text"]) + _cite(c["a_sid"], c["a_date"]),
            st["line"], bulletText="!"))
    for m in b["missing"][:nm]:
        out.append(Paragraph(f"No approved record yet for the {escape(m['equipment'].lower())} "
                             f"({escape(m['equipment_id'])}, {escape(m['model'] or '?')}).",
                             st["line"], bulletText="?"))
    if b["retired"]:
        ids = ", ".join(f"{escape(r['sid'])} ({escape(r['date'])}, {escape(r['location'])}, superseded by "
                        f"{escape(r['superseded_by'] or '?')})" for r in b["retired"])
        out.append(Paragraph(f"Retired advice kept in history only, not current: {ids}.", st["small"]))
    if b.get("report"):
        r = b["report"]
        first = escape((r["body"] or "").splitlines()[0][:220]) if r["body"] else ""
        out.append(Paragraph("Latest approved visit report", st["h"]))
        out.append(Paragraph(f"{first} &middot; visit {escape(r['visit_id'])} {escape(r['date'])}"
                             f"{' (report v%s)' % r['version'] if (r.get('version') or 1) > 1 else ''}, "
                             f"approved by {escape(r['approver'] or '?')}", st["line"]))
    if b.get("photo") and photo_path:
        p = b["photo"]
        img = Image(photo_path, width=1.45 * inch, height=0.8 * inch, kind="proportional")
        caption = Paragraph(
            "<b>Shared photo</b><br/>" + escape(p["text"]) + _cite(p["sid"], p["date"]), st["small"],
        )
        out.extend([
            Spacer(1, 5),
            Table([[img, caption]], colWidths=[1.65 * inch, None], style=[
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEABOVE", (0, 0), (-1, 0), 0.7, RULE),
                ("LEFTPADDING", (0, 0), (0, 0), 0),
            ]),
        ])
    if b["pending_count"]:
        out.append(Paragraph(f"{b['pending_count']} submission(s) awaiting review are not included.", st["small"]))
    out.append(HRFlowable(width="100%", thickness=0.7, color=RULE, spaceBefore=5, spaceAfter=5))
    out.append(Paragraph(
        f"Every bracketed ID is an approved DeckLog source. To open one, search its ID in the app or go to "
        f"{escape(base_url)}/#/source/&lt;ID&gt;. Synthetic demo data.", st["small"]))
    return out


def render(brief: dict, photo_path: str | None = None, base_url: str = "http://127.0.0.1:8000",
           viewer: str = "") -> tuple[bytes, dict]:
    """Return (pdf bytes, info) where info records which limits produced one page."""
    attempts = [(1.0, (6, 4, 3)), (0.95, (5, 3, 3)), (0.9, (4, 3, 2)), (0.85, (3, 2, 2)), (0.8, (2, 2, 1))]
    for scale, limits in attempts:
        buf = io.BytesIO()
        pages = []
        doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=0.52 * inch, rightMargin=0.52 * inch,
                                topMargin=0.46 * inch, bottomMargin=0.46 * inch,
                                title=f"Mission Brief {brief['location']['name']}", author="DeckLog Relate demo")
        doc.build(_story(brief, _styles(scale), limits, photo_path, base_url, viewer),
                  onLaterPages=lambda c, d: pages.append(d.page), onFirstPage=lambda c, d: pages.append(d.page))
        if len(pages) == 1:
            return buf.getvalue(), {"scale": scale, "limits": limits, "pages": 1}
    raise RuntimeError("brief does not fit on one page")
