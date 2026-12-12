from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTFont
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from fpdf.fonts import FontFace

from app.core.config import APP_BRAND
from app.models.purchase_order import PurchaseOrder

FONT_PATH = Path(__file__).resolve().parents[1] / "assets" / "fonts" / "NotoSansJP-Regular.ttf"
BODY_FONT = "Noto Sans JP"
NEXT_LINE = {"new_x": XPos.LMARGIN, "new_y": YPos.NEXT}
LABEL = FontFace(family="Helvetica", emphasis="BOLD", size_pt=9)


class PurchaseOrderPDF(FPDF):
    def __init__(self, order_number: str) -> None:
        super().__init__()
        self.order_number = order_number

    def footer(self) -> None:
        self.set_y(-13)
        self.set_text_color(71, 85, 105)
        self.set_font(BODY_FONT, size=8)
        self.cell(0, 5, _pdf_text(self.order_number))
        self.set_x(self.l_margin)
        self.set_font("Helvetica", size=8)
        self.cell(0, 5, f"Page {self.page_no()} of {{nb}}", align="R")


@lru_cache(maxsize=1)
def _supported_codepoints() -> frozenset[int]:
    with TTFont(FONT_PATH, lazy=True) as font:
        return frozenset(font.getBestCmap())


def _pdf_text(text: str) -> str:
    supported = _supported_codepoints()
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)
    return "".join(
        char if char == "\n" or ord(char) in supported else f"[U+{ord(char):04X}]"
        for char in normalized
    )


def render_purchase_order_pdf(po: PurchaseOrder) -> bytes:
    pdf = PurchaseOrderPDF(po.po_number)
    pdf.set_margins(14, 14, 14)
    pdf.set_auto_page_break(auto=True, margin=19)
    pdf.add_font(BODY_FONT, fname=FONT_PATH)
    pdf.set_title(f"{APP_BRAND} - Purchase Order {po.po_number}")
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 10, f"{APP_BRAND} - Purchase Order", **NEXT_LINE)
    pdf.set_font(BODY_FONT, size=10)
    pdf.set_text_color(71, 85, 105)
    pdf.multi_cell(
        0, 6, _pdf_text(f"{po.po_number} | {po.status.value.replace('_', ' ')}"), **NEXT_LINE
    )
    expected = po.expected_date.isoformat() if po.expected_date else "TBD"
    pdf.multi_cell(
        0,
        6,
        f"Created {po.created_at:%Y-%m-%d %H:%M} UTC | Expected delivery {expected}",
        **NEXT_LINE,
    )
    pdf.ln(6)

    pdf.set_text_color(15, 23, 42)
    with pdf.table(
        borders_layout="NONE",
        first_row_as_headings=False,
        col_widths=(1, 1),
        padding=(0, 2),
        text_align="LEFT",
        v_align="TOP",
        line_height=5,
    ) as parties:
        row = parties.row()
        row.cell("Supplier", style=LABEL)
        row.cell("Ship-to warehouse", style=LABEL)
        parties.row(
            [
                _pdf_text(
                    f"{po.supplier.name}\nAttn {po.supplier.contact_name}\n"
                    f"Terms {po.supplier.payment_terms}"
                ),
                _pdf_text(f"{po.warehouse.name} ({po.warehouse.code})\n{po.warehouse.location}"),
            ]
        )
    pdf.ln(7)

    pdf.set_font(BODY_FONT, size=9)
    pdf.set_draw_color(203, 213, 225)
    grand_total = Decimal("0.00")
    with pdf.table(
        col_widths=(26, 53, 16, 17, 14, 24, 32),
        padding=(1.5, 1.5),
        line_height=4.8,
        text_align=("LEFT", "LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"),
        v_align="TOP",
        borders_layout="HORIZONTAL_LINES",
        headings_style=FontFace(
            family="Helvetica", emphasis="BOLD", size_pt=8, fill_color=(235, 241, 248)
        ),
    ) as table:
        table.row(
            ["SKU", "Product", "Ordered", "Received", "Closed", "Unit cost (USD)", "Subtotal (USD)"]
        )
        for item in po.items:
            line_total = item.unit_cost * item.ordered_qty
            grand_total += line_total
            table.row(
                [
                    _pdf_text(item.product.sku),
                    _pdf_text(item.product.name),
                    str(item.ordered_qty),
                    str(item.received_qty),
                    str(item.closed_qty),
                    f"{item.unit_cost:,.2f}",
                    f"{line_total:,.2f}",
                ]
            )

    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 9, f"Total order amount (USD) {grand_total:,.2f}", align="R", **NEXT_LINE)

    if po.notes:
        if pdf.will_page_break(15):
            pdf.add_page()
        pdf.ln(5)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 6, "Notes", **NEXT_LINE)
        pdf.set_font(BODY_FONT, size=10)
        pdf.multi_cell(0, 5, _pdf_text(po.notes), align="L", **NEXT_LINE)

    return bytes(pdf.output())
