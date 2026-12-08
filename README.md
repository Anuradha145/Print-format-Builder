# Print Format Builder (print_studio)

Build a Frappe / ERPNext **Jinja print format** that looks like a PDF or scan of an
existing format (from your old ERP, Word, Excel, etc.).

**No AI or LLM is used.** Everything runs on your own server:

1. **Read the file.** [pdfplumber](https://github.com/jsvine/pdfplumber) reads every piece of
   text with its exact position, font size and weight, plus lines, boxes, shading and logos.
   Scanned PDFs and PNG/JPEG images are read with Tesseract OCR (optional, see below).
2. **Fuzzy matching.** Labels such as `Customer Name:`, `Order No`, `Qty`, `Rate` are compared with
   the labels and fieldnames of the chosen DocType (and its child tables) using string similarity
   plus a list of common print synonyms (`Price → rate`, `S.No → idx`, `Particulars → item_name`…).
   The row of table headings that best matches a child table (e.g. `items`) becomes the items table.
3. **Field mapping (like Data Import).** If every match is clear, the print format is created right
   away. Otherwise the job stops at **Needs Mapping** and the workspace shows each label with its
   sample value, the suggested field and a searchable list of *all* fields of the DocType (or
   all fields of the items table for columns). Each row can also be kept as the original text or left blank.
4. **Build.** The page is rebuilt with the same positions as the original. The sample values are
   replaced with `{{ doc.get_formatted(...) }}`, and the sample item rows are replaced with a
   `{% for row in doc.items %}` loop. Content below the table moves down as the table grows.

## Using it

Open the **Print Format Builder** workspace (or go to `/app/print-studio`):

1. Choose the DocType (e.g. *Sales Order*).
2. Attach the reference format (PDF works best).
3. Optionally give the print format a name and add comments.
4. Click **Build Print Format**. A **Print Studio Job** is queued on the `long` queue.
5. If the job says **Needs Mapping**, fix the rows marked *Review* / *Unmatched* and click
   **Build Print Format**. You can come back and rebuild at any time.
6. Use **Preview** or open the Print Format. You can still edit the generated HTML/CSS by hand.

### Custom comments

Comments are saved with the job. Lines in this form force a mapping:

```
Ref No = name
Price -> items.rate
Bank Details = text      (keep the original text from the file)
Remarks = blank          (print nothing for this value)
```

## Install

```bash
bench get-app https://github.com/Anuradha145/Print-format-Builder
bench --site your-site install-app print_studio
bench --site your-site migrate
```

A background worker must be running (`bench start` in development).

For scanned PDFs and images (optional):

```bash
sudo apt install tesseract-ocr
bench pip install pytesseract numpy
```

## What it does not do

- Only the **first page** of the reference is used.
- One child table per format (the one whose headings match best).
- Values are placed to the right of their label on the same line. A value printed *below*
  its label (e.g. an address block under "Bill To") is kept as static text; map it by
  adding it to the HTML or by using a comment line.
- Fonts are approximated with Helvetica/Arial, Times or Courier.
- Word/Excel files: export them to PDF first.

## Development

```bash
pip install pdfplumber reportlab jinja2 pytest
pytest
```

The matching (`print_studio/matching.py`), layout reader (`layout.py`) and renderer
(`render.py`) do not import Frappe, so they can be tested on their own.
