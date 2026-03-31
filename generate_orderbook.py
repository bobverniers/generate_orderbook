#!/usr/bin/env python3
"""Generate a weekly Orderbook from a Khalid Orders CSV."""

import argparse
import csv
import os
import re
import sys

from fpdf import FPDF

DEFAULT_CSV = "orders.csv"

SKIP_NAMES = {
    "total", "number of customers", "total khalid price",
    "orders complete", "orders payed", "delivery costs",
    "names", "total bobs revenue",
}

NON_PRODUCT_COLS = {"Name", "TOTAL"}


def safe_float(value: str) -> float:
    if not value:
        return 0.0
    cleaned = value.replace("€", "").replace(",", ".").strip()
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def load_csv(path: str):
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        raw_headers = next(reader)
        headers = [h.strip() for h in raw_headers]
        rows = []
        for row in reader:
            padded = row + [""] * (len(headers) - len(row))
            rows.append(dict(zip(headers, padded)))
    return headers, rows


def extract_prices(rows, product_cols):
    for row in rows:
        if row.get("Name", "").strip().lower() == "khalid price":
            return {col: safe_float(row.get(col, "")) for col in product_cols}
    return None


def extract_customer_block(rows):
    """Return only the rows between 'Khalid Price' and the first empty-name row."""
    started = False
    block = []
    for row in rows:
        name = row.get("Name", "").strip()
        if name.lower() == "khalid price":
            started = True
            continue
        if not started:
            continue
        if not name:
            break
        block.append(row)
    return block


def is_valid_customer(row, product_cols):
    name = row.get("Name", "").strip()
    if not name or name.lower() == "nan":
        return False
    if name.lower().rstrip(" =") in SKIP_NAMES:
        return False
    has_order = any(safe_float(row.get(col, "")) > 0 for col in product_cols)
    return has_order


def get_product_cols(headers):
    return [h for h in headers if h not in NON_PRODUCT_COLS]


def build_prep_summary(customers, product_cols):
    totals = {}
    for col in product_cols:
        total = sum(safe_float(c.get(col, "")) for c in customers)
        if total > 0:
            totals[col] = int(total) if total == int(total) else total
    return totals


def format_orderbook(headers, rows, week_label="Week 10", date_label="Apr 4"):
    product_cols = get_product_cols(headers)

    prices = extract_prices(rows, product_cols)
    if prices is None:
        print("ERROR: Could not find 'Khalid Price' row in CSV.")
        sys.exit(1)

    customer_block = extract_customer_block(rows)
    customers = [r for r in customer_block if is_valid_customer(r, product_cols)]
    if not customers:
        print("ERROR: No valid customer orders found.")
        sys.exit(1)

    lines = []

    lines.append(f"**Orderbook - {week_label} ({date_label})**")
    lines.append("")
    lines.append("Please:")
    lines.append("- Put the name on each bag")
    lines.append("- Double check all items")
    lines.append("- Ensure no missing products")
    lines.append("")

    prep = build_prep_summary(customers, product_cols)
    lines.append("**Prep Summary**")
    for item, qty in prep.items():
        lines.append(f"- {item}: {qty}")
    lines.append("")

    grand_total = 0.0
    for cust in customers:
        name = cust.get("Name", "").strip()
        lines.append(f"# {name}")

        subtotal = 0.0
        for col in product_cols:
            qty = safe_float(cust.get(col, ""))
            if qty > 0:
                display_qty = int(qty) if qty == int(qty) else qty
                lines.append(f"  • {col} x{display_qty}")
                subtotal += qty * prices.get(col, 0.0)

        lines.append(f"  **Total: €{subtotal:.2f}**")
        lines.append("")
        grand_total += subtotal

    lines.append(f"**Total Khalid Price: €{grand_total:.2f}**")
    lines.append("")

    return "\n".join(lines)


def generate_pdf(headers, rows, week_label, date_label, output_path):
    product_cols = get_product_cols(headers)
    prices = extract_prices(rows, product_cols)
    if prices is None:
        print("ERROR: Could not find 'Khalid Price' row in CSV.")
        sys.exit(1)

    customer_block = extract_customer_block(rows)
    customers = [r for r in customer_block if is_valid_customer(r, product_cols)]
    if not customers:
        print("ERROR: No valid customer orders found.")
        sys.exit(1)

    prep = build_prep_summary(customers, product_cols)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 20)
    pdf.cell(0, 12, f"Orderbook - {week_label} ({date_label})", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Please:", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 11)
    for instruction in [
        "Put the name on each bag",
        "Double check all items",
        "Ensure no missing products",
    ]:
        pdf.cell(0, 7, f"   -  {instruction}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)

    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 10, "Prep Summary", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    pdf.set_font("Helvetica", "B", 10)
    col_w_item, col_w_qty = 120, 30
    pdf.cell(col_w_item, 7, "Item", border="B")
    pdf.cell(col_w_qty, 7, "Qty", border="B", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    for item, qty in prep.items():
        pdf.cell(col_w_item, 7, item)
        pdf.cell(col_w_qty, 7, str(qty), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)

    pdf.set_draw_color(200, 200, 200)

    grand_total = 0.0
    for cust in customers:
        name = cust.get("Name", "").strip()

        space_needed = 10 + 7 * (sum(1 for c in product_cols if safe_float(cust.get(c, "")) > 0) + 1)
        if pdf.get_y() + space_needed > pdf.h - 20:
            pdf.add_page()

        pdf.set_font("Helvetica", "B", 13)
        pdf.cell(0, 10, name, new_x="LMARGIN", new_y="NEXT")

        subtotal = 0.0
        pdf.set_font("Helvetica", "", 10)
        for col in product_cols:
            qty = safe_float(cust.get(col, ""))
            if qty > 0:
                display_qty = int(qty) if qty == int(qty) else qty
                pdf.cell(col_w_item, 7, f"   {col}")
                pdf.cell(col_w_qty, 7, f"x{display_qty}", align="R", new_x="LMARGIN", new_y="NEXT")
                subtotal += qty * prices.get(col, 0.0)

        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(col_w_item, 7, "   Subtotal")
        pdf.cell(col_w_qty, 7, f"EUR {subtotal:.2f}", align="R", new_x="LMARGIN", new_y="NEXT")
        grand_total += subtotal

        pdf.line(pdf.l_margin, pdf.get_y() + 2, pdf.l_margin + col_w_item + col_w_qty, pdf.get_y() + 2)
        pdf.ln(6)

    if pdf.get_y() + 14 > pdf.h - 20:
        pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.ln(4)
    pdf.cell(0, 10, f"Total Khalid Price: EUR {grand_total:.2f}", new_x="LMARGIN", new_y="NEXT")

    pdf.output(output_path)
    return grand_total


FILENAME_PATTERN = re.compile(
    r"Week\s+(\d+)\s+([A-Za-z]+\s+\d+)", re.IGNORECASE
)


def parse_week_date_from_filename(path: str):
    """Try to extract week number and date from a filename like
    'Khalid Orders Week 10 Apr 4 (1).csv'."""
    basename = os.path.basename(path)
    m = FILENAME_PATTERN.search(basename)
    if m:
        return f"Week {m.group(1)}", m.group(2)
    return None, None


def main():
    parser = argparse.ArgumentParser(description="Generate a weekly Orderbook.")
    parser.add_argument("file", nargs="?", default=DEFAULT_CSV, help="CSV file path")
    parser.add_argument("--week", help="Week label, e.g. 'Week 10'")
    parser.add_argument("--date", help="Date label, e.g. 'Apr 4'")
    args = parser.parse_args()

    try:
        headers, rows = load_csv(args.file)
    except FileNotFoundError:
        print(f"ERROR: File '{args.file}' not found.")
        sys.exit(1)

    product_cols = get_product_cols(headers)
    expected = [
        "WOK (500g)", "Chicken Thigh (500g)", "Marinated Chicken Wings (500g)",
        "Chicken Fillet (500g)", "Minced Beef (500g)", "Steak (250g)",
        "Lambleg (500g)", "Sausages (1x)", "Eggs (1 pack)",
        "Vegetable Box (8 euros worth)", "Fresh Bread", "Wraps",
        "Hummus", "Yoghurt", "Olives",
    ]
    missing = [c for c in expected if c not in product_cols]
    if missing:
        print(f"WARNING: Missing expected columns: {', '.join(missing)}")
        print(f"  Found columns: {', '.join(product_cols)}")
        print()

    auto_week, auto_date = parse_week_date_from_filename(args.file)
    week_label = args.week or auto_week or "Week ?"
    date_label = args.date or auto_date or "TBD"

    safe_week = week_label.replace(" ", "_")
    pdf_name = f"Orderbook_{safe_week}.pdf"
    pdf_path = os.path.join(os.path.dirname(os.path.abspath(args.file)), pdf_name)

    generate_pdf(headers, rows, week_label, date_label, pdf_path)
    print(f"PDF saved to: {pdf_path}")

    print()
    output = format_orderbook(headers, rows, week_label, date_label)
    print(output)


if __name__ == "__main__":
    main()
