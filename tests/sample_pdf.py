"""Builds a sample Sales Order PDF used by the tests."""
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
def make(path):
  c = canvas.Canvas(path, pagesize=A4); W,H = A4
  c.setFont("Helvetica-Bold", 16); c.drawString(40, H-50, "ACME Industries Pvt Ltd")
  c.setFont("Helvetica", 9); c.drawString(40, H-64, "12 MG Road, Bengaluru 560001")
  c.setFont("Helvetica-Bold", 14); c.drawRightString(W-40, H-50, "SALES ORDER")
  c.line(40, H-75, W-40, H-75)
  c.setFont("Helvetica", 10)
  y = H-95
  for l, v, l2, v2 in [("Customer Name:", "Sharma Traders", "Order No:", "SO-2026-00042"),
                       ("Billing Address:", "45 Park Street, Kolkata", "Order Date:", "05-12-2026"),
                       ("Customer PO:", "PO-7781", "Delivery Date:", "20-12-2026")]:
      c.setFont("Helvetica-Bold", 10); c.drawString(40, y, l); c.drawString(330, y, l2)
      c.setFont("Helvetica", 10); c.drawString(130, y, v); c.drawString(420, y, v2); y -= 16
  # table
  top = y - 10; cols = [40, 75, 285, 345, 395, 470, W-40]
  heads = ["S.No", "Item Description", "Qty", "UOM", "Rate", "Amount"]
  c.setFillColorRGB(0.85,0.85,0.85); c.rect(40, top-18, W-80, 18, fill=1, stroke=0); c.setFillColorRGB(0,0,0)
  c.setFont("Helvetica-Bold", 9)
  for i,h in enumerate(heads): c.drawString(cols[i]+4, top-13, h)
  rows = [("1","Steel Bolt M10","100","Nos","12.50","1,250.00"),("2","Hex Nut M10","200","Nos","4.00","800.00"),("3","Washer 10mm","200","Nos","1.25","250.00")]
  c.setFont("Helvetica", 9); ry = top-18
  for r in rows:
      ry -= 16
      for i,v in enumerate(r):
          if i in (2,4,5): c.drawRightString(cols[i+1]-4, ry+5, v)
          else: c.drawString(cols[i]+4, ry+5, v)
  for x in cols: c.line(x, top, x, ry)
  c.line(40, top, W-40, top); c.line(40, top-18, W-40, top-18); c.line(40, ry, W-40, ry)
  y = ry - 20
  for l, v in [("Total:", "2,300.00"), ("GST 18%:", "414.00"), ("Grand Total:", "2,714.00")]:
      c.setFont("Helvetica-Bold", 10); c.drawString(400, y, l); c.setFont("Helvetica", 10); c.drawRightString(W-44, y, v); y -= 15
  c.setFont("Helvetica", 9); c.drawString(40, y-10, "Amount in Words: Two Thousand Seven Hundred Fourteen Only")
  c.drawString(40, 80, "Terms: Payment within 30 days."); c.drawRightString(W-40, 60, "Authorised Signatory")
  c.save()
