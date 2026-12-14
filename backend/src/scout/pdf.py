"""The market brief as a PDF (fpdf2, pure Python: no system libraries needed).

Built from the structured ``MarketBrief`` (not from the Markdown), with the same
sections as the web brief: Summary, Market snapshot, Insights, Recommendations,
Hiring outlook and Run notes. Every number is printed exactly as computed; this
module formats, it never calculates. DejaVu Sans is bundled so currency symbols,
arrows and accented employer names print (core PDF fonts are Latin-1 only).
"""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos

from scout.schemas import MarketBrief

FONTS = Path(__file__).parent / "fonts"
FONT = "DejaVu"
INK = (28, 25, 23)
MUTED = (110, 104, 98)
ACCENT = (166, 52, 13)
RULE = (225, 219, 210)
OUTLOOK_COLOUR = {
    "Favourable": (21, 110, 85),
    "Competitive": (166, 98, 13),
    "Hard to fill": (176, 38, 38),
}


def _money(v: float | None, currency: str) -> str:
    return "n/a" if v is None else f"{currency} {v:,.0f}"


def _pct(x: float) -> str:
    return f"{round(x * 100)}%"


class _Brief(FPDF):
    def __init__(self, title: str) -> None:
        super().__init__(format="A4")
        self.add_font(FONT, "", str(FONTS / "DejaVuSans.ttf"))
        self.add_font(FONT, "B", str(FONTS / "DejaVuSans-Bold.ttf"))
        self.set_margins(18, 18, 18)
        self.set_auto_page_break(True, margin=18)
        self.set_title(title)
        self.set_creator("Talent Market Scout")
        self.footer_text = title

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font(FONT, "", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 5, f"{self.footer_text}  ·  page {self.page_no()}/{{nb}}", align="C")

    # --- building blocks -------------------------------------------------------
    def para(
        self,
        text: str,
        size: float = 10,
        colour: tuple[int, int, int] = INK,
        bold: bool = False,
        h: float = 5,
    ) -> None:
        self.set_font(FONT, "B" if bold else "", size)
        self.set_text_color(*colour)
        self.multi_cell(0, h, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def heading(self, n: int, title: str) -> None:
        if self.get_y() > self.h - 45:  # keep a heading with its first lines
            self.add_page()
        self.ln(4)
        self.set_font(FONT, "", 9)
        self.set_text_color(*ACCENT)
        self.cell(8, 7, f"{n:02d}")
        self.set_font(FONT, "B", 13)
        self.set_text_color(*INK)
        self.cell(0, 7, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(*RULE)
        self.line(self.l_margin, self.get_y() + 1, self.w - self.r_margin, self.get_y() + 1)
        self.ln(3)

    def label(self, text: str) -> None:
        self.ln(1)
        self.para(text.upper(), size=7.5, colour=MUTED, bold=True, h=4)

    def bullets(self, items: list[str], empty: str = "None.") -> None:
        if not items:
            self.para(empty, size=9.5, colour=MUTED)
            return
        for item in items:
            self.set_font(FONT, "", 9.5)
            self.set_text_color(*INK)
            self.cell(5, 5, "•")
            self.multi_cell(0, 5, item, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def kv_rows(self, rows: list[tuple[str, str]], split: float = 0.7) -> None:
        total = self.w - self.l_margin - self.r_margin
        self.set_font(FONT, "", 9.5)
        self.set_text_color(*INK)
        for left, right in rows:
            self.cell(total * split, 5.5, left)
            self.multi_cell(
                total * (1 - split), 5.5, right, align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT
            )


def render_pdf(brief: MarketBrief) -> bytes:
    """Return the brief as PDF bytes."""
    req, rec, rn, s = brief.request, brief.recommendations, brief.run_notes, brief.stats
    title = f"{req.role}, {req.location}"
    pdf = _Brief(f"Talent market brief: {title}")
    pdf.alias_nb_pages()
    pdf.add_page()

    # Title block
    pdf.para("TALENT MARKET BRIEF", size=8, colour=ACCENT, bold=True, h=4)
    pdf.para(title, size=20, bold=True, h=9)
    details = [
        f"seniority: {req.seniority}" if req.seniority != "any" else "",
        f"work mode: {req.work_mode}" if req.work_mode != "any" else "",
        f"currency: {req.currency}" if req.currency else "",
        f"generated {rn.generated_at:%d %b %Y}",
    ]
    pdf.para(" · ".join(d for d in details if d), size=9, colour=MUTED)

    # 1. Summary
    pdf.heading(1, "Summary")
    pdf.para(brief.summary, size=11, h=5.6)

    # 2. Insights (opens with the Step 4 market snapshot)
    pdf.heading(2, "Insights")
    pdf.label("Demand & volume")
    pdf.para(
        f"{s.relevant_count} relevant postings · posted in last 7 / 14 / 30 days: "
        f"{_pct(s.recency.share_7d)} / {_pct(s.recency.share_14d)} / {_pct(s.recency.share_30d)}",
        size=9.5,
    )
    if s.top_employers:
        pdf.kv_rows(
            [
                (e.name, f"{e.count} posting{'' if e.count == 1 else 's'}")
                for e in s.top_employers[:5]
            ]
        )
    sal = s.salary
    pdf.label("Compensation")
    if sal and sal.median is not None:
        line = f"Median {_money(sal.median, sal.currency)} ({sal.period})"
        if sal.p25 is not None and sal.p75 is not None:
            line += (
                f" · middle 50%: {_money(sal.p25, sal.currency)} to {_money(sal.p75, sal.currency)}"
            )
        pdf.para(line, size=9.5)
    else:
        pdf.para("Not enough salary data for a range.", size=9.5, colour=MUTED)
    if sal and sal.source_currency and sal.fx_rate:
        pdf.para(
            f"Converted from {sal.source_currency} at 1 {sal.source_currency} = {sal.fx_rate} "
            f"{sal.currency} (approximate reference rate).",
            size=8.5,
            colour=MUTED,
        )
    pdf.para(
        f"Pay disclosed: {_pct(sal.disclosure_share if sal else 0)} "
        f"({sal.n_disclosed if sal else 0} postings)",
        size=9.5,
    )
    pdf.label("Skills (counted once per posting)")
    if brief.top_skills:
        pdf.kv_rows(
            [
                (
                    k.skill
                    + (f"  (merged: {', '.join(k.variants_merged)})" if k.variants_merged else ""),
                    f"{k.posting_count} · {_pct(k.share)}",
                )
                for k in brief.top_skills[:8]
            ]
        )
    else:
        pdf.para("No skills extracted.", size=9.5, colour=MUTED)

    pdf.label("Findings")
    if not brief.insights:
        pdf.para("No insights: there was not enough evidence.", size=9.5, colour=MUTED)
    for ins in brief.insights:
        pdf.ln(1)
        pdf.para(
            f"{ins.category.upper()} · {ins.confidence.upper()} CONFIDENCE · "
            f"based on {ins.postings_behind} postings",
            size=7.5,
            colour=ACCENT,
            bold=True,
            h=4,
        )
        pdf.para(ins.text, size=10)
        pdf.para(ins.confidence_reason, size=8.5, colour=MUTED, h=4.4)

    # 3. Recommendations
    pdf.heading(3, "Recommendations")
    band = rec.salary_band
    if band and band.low is not None and band.high is not None:
        band_text = (
            f"{_money(band.low, band.currency)} to {_money(band.high, band.currency)} "
            f"({band.period})"
        )
    else:
        band_text = "Not enough data"
    pdf.kv_rows(
        [
            ("Suggested job title", rec.job_title),
            ("Salary band", band_text),
            ("Lead the job description with", ", ".join(rec.lead_skills) or "n/a"),
        ],
        split=0.4,
    )
    if band:
        pdf.para(f"Salary basis: {band.basis}", size=8.5, colour=MUTED, h=4.4)
    if rec.jd_tips or rec.next_steps:
        pdf.ln(1)
        pdf.bullets(
            [f"Tip: {t}" for t in rec.jd_tips] + [f"Next step: {t}" for t in rec.next_steps]
        )

    # 4. Hiring outlook
    pdf.heading(4, "Hiring outlook")
    outlook = brief.hiring_outlook
    pdf.para(outlook.label.upper(), size=13, bold=True,
             colour=OUTLOOK_COLOUR.get(outlook.label, INK), h=7)  # fmt: skip
    pdf.para(outlook.reason, size=10)

    # 5. Run notes: exactly what the brief asks for.
    pdf.heading(5, "Run notes")
    pdf.label("Questions and answers")
    pdf.bullets(
        [f"Round {q.round}: {q.question} → {q.answer}" for q in rn.questions_and_answers],
        empty="The request was clear; no questions were asked.",
    )
    pdf.label("Postings analysed")
    pdf.para(
        f"{rn.postings_analysed} read by the model; {rn.postings_relevant} judged relevant "
        "and used in the statistics.",
        size=9.5,
    )
    pdf.label("Assumptions")
    pdf.bullets(rn.assumptions)

    return bytes(pdf.output())
