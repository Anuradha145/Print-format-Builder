"""A bordered challan-style PDF: grouped/multi-line table headings, 'Label : value'
pairs with a separate colon, a multi-line address and an unlabeled totals row."""
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def make(path):
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    y = lambda v: H - v  # noqa: E731 - top-based coordinates
    c.setFont("Helvetica-Bold", 13)
    c.drawString(40, y(50), "Northwind Tools Ltd")
    c.setFont("Helvetica", 8)
    c.drawString(40, y(62), "4 Lake Road, Pune")
    c.setFont("Helvetica-Bold", 8)
    c.drawString(380, y(50), "Challan No.:")
    c.drawString(380, y(64), "Challan Date:")
    c.setFont("Helvetica", 8)
    c.drawString(450, y(50), "CH-0099")
    c.drawString(450, y(64), "02.03.2026")
    # bill to block: Label   :   value (+ wrapped address)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(40, y(95), "Bill To")
    for i, (label, value) in enumerate([("Name", "Acme Retail"), ("Address", "12 Hill St, Block B")]):
        c.setFont("Helvetica-Bold", 8)
        c.drawString(40, y(110 + i * 12), label)
        c.drawString(110, y(110 + i * 12), ":")
        c.setFont("Helvetica", 8)
        c.drawString(120, y(110 + i * 12), value)
    c.drawString(120, y(132), "Mumbai 400001")
    # table with a 2-level header
    top, mid, hb, rb, tb = 160, 172, 191, 207, 223
    cols = [40, 65, 230, 280, 340, 400, 460, 520, 555]
    c.setLineWidth(0.6)
    for yy in (top, hb, rb, tb):
        c.line(cols[0], y(yy), cols[-1], y(yy))
    c.line(cols[5], y(mid), cols[-1], y(mid))
    for i, x in enumerate(cols):
        upper = top if i in (0, 1, 2, 3, 4, 5, 7, 8) else mid
        c.line(x, y(upper), x, y(tb))
    c.setFont("Helvetica-Bold", 7)
    heads = [("Sr", "No"), ("Item", "Description"), ("Qty.", ""), ("Rate", "(Rs)"), ("Taxable", "Value")]
    for i, (a, b) in enumerate(heads):
        c.drawString(cols[i] + 3, y(178), a)
        if b:
            c.drawString(cols[i] + 3, y(187), b)
    c.drawCentredString((cols[5] + cols[7]) / 2, y(169), "GST")
    c.drawString(cols[5] + 3, y(184), "Rate (%)")
    c.drawString(cols[6] + 3, y(181), "Amou")
    c.drawString(cols[6] + 3, y(189), "nt (Rs)")
    c.drawString(cols[7] + 3, y(178), "Total")
    c.setFont("Helvetica", 7)
    row = ["1", "Hex bolt M8", "10.00", "5.00", "50.00", "18.00", "9.00", "59.00"]
    for i, v in enumerate(row):
        if i in (0, 1):
            c.drawString(cols[i] + 3, y(202), v)
        else:
            c.drawRightString(cols[i + 1] - 3, y(202), v)
    c.setFont("Helvetica-Bold", 7)
    for i, v in ((4, "50.00"), (6, "9.00"), (7, "59.00")):
        c.drawRightString(cols[i + 1] - 3, y(218), v)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(40, y(240), "Amount in Words: Fifty Nine Only")
    c.drawString(40, y(300), "Prepared By : clerk@northwind.example")
    c.save()
