#!/usr/bin/env python3
"""CorakKita Invoice PDF API.

Dependency-free micro-SaaS API:
- GET  /health
- POST /invoice          -> application/pdf
- POST /invoice/base64   -> JSON containing base64 PDF and totals

Run: python3 app.py --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import argparse
import base64
import json
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MAX_BODY = 1_000_000
MAX_ITEMS = 200


def dec(value: Any, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{field} must be a number")
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def clean_text(value: Any, limit: int = 200) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ").strip()
    # Built-in PDF Helvetica supports Latin-1; replace unsupported glyphs safely.
    return text.encode("latin-1", "replace").decode("latin-1")[:limit]


def validate(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("JSON body must be an object")
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("items must be a non-empty array")
    if len(items) > MAX_ITEMS:
        raise ValueError(f"items cannot exceed {MAX_ITEMS}")

    normalized_items = []
    subtotal = Decimal("0")
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError(f"items[{index}] must be an object")
        description = clean_text(item.get("description"), 120)
        if not description:
            raise ValueError(f"items[{index}].description is required")
        qty = dec(item.get("qty", 1), f"items[{index}].qty")
        unit_price = dec(item.get("unit_price"), f"items[{index}].unit_price")
        if qty <= 0 or unit_price < 0:
            raise ValueError(f"items[{index}] qty must be > 0 and unit_price >= 0")
        line_total = money(qty * unit_price)
        subtotal += line_total
        normalized_items.append({
            "description": description,
            "qty": qty,
            "unit_price": money(unit_price),
            "line_total": line_total,
        })

    tax_rate = dec(payload.get("tax_rate", 0), "tax_rate")
    discount = dec(payload.get("discount", 0), "discount")
    if tax_rate < 0 or tax_rate > 100:
        raise ValueError("tax_rate must be between 0 and 100")
    if discount < 0 or discount > subtotal:
        raise ValueError("discount must be between 0 and subtotal")

    taxable = subtotal - discount
    tax = money(taxable * tax_rate / Decimal("100"))
    total = money(taxable + tax)
    currency = clean_text(payload.get("currency", "USD"), 8).upper() or "USD"
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("currency must be a 3-letter code such as USD or MYR")

    return {
        "invoice_no": clean_text(payload.get("invoice_no", "INV-001"), 60),
        "issue_date": clean_text(payload.get("issue_date", ""), 30),
        "due_date": clean_text(payload.get("due_date", ""), 30),
        "seller_name": clean_text(payload.get("seller_name", "Seller"), 100),
        "seller_email": clean_text(payload.get("seller_email", ""), 100),
        "buyer_name": clean_text(payload.get("buyer_name", "Buyer"), 100),
        "buyer_email": clean_text(payload.get("buyer_email", ""), 100),
        "notes": clean_text(payload.get("notes", ""), 300),
        "currency": currency,
        "items": normalized_items,
        "subtotal": money(subtotal),
        "discount": money(discount),
        "tax_rate": tax_rate,
        "tax": tax,
        "total": total,
    }


def pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def fmt_qty(value: Decimal) -> str:
    return format(value.normalize(), "f") if value == value.to_integral() else format(value.normalize(), "f")


def build_pdf(invoice: dict[str, Any]) -> bytes:
    # Simple multi-page PDF writer using built-in Helvetica fonts.
    pages: list[list[str]] = []
    commands: list[str] = []
    y = 800

    def new_page() -> None:
        nonlocal commands, y
        if commands:
            pages.append(commands)
        commands = []
        y = 800

    def text(x: int, value: str, size: int = 11, bold: bool = False) -> None:
        font = "F2" if bold else "F1"
        commands.append(f"BT /{font} {size} Tf {x} {y} Td ({pdf_escape(value)}) Tj ET")

    def line() -> None:
        commands.append(f"0.7 w 48 {y} m 547 {y} l S")

    def advance(amount: int = 18) -> None:
        nonlocal y
        y -= amount
        if y < 70:
            new_page()

    currency = invoice["currency"]
    text(48, "INVOICE", 26, True)
    text(390, invoice["invoice_no"], 12, True)
    advance(30)
    text(48, invoice["seller_name"], 13, True)
    if invoice["seller_email"]:
        advance(16)
        text(48, invoice["seller_email"], 10)
    advance(28)
    text(48, "Bill to:", 11, True)
    advance(16)
    text(48, invoice["buyer_name"], 11)
    if invoice["buyer_email"]:
        advance(15)
        text(48, invoice["buyer_email"], 10)
    if invoice["issue_date"]:
        advance(24)
        text(48, f"Issue date: {invoice['issue_date']}", 10)
    if invoice["due_date"]:
        advance(15)
        text(48, f"Due date: {invoice['due_date']}", 10)

    advance(30)
    line()
    advance(18)
    text(48, "Description", 10, True)
    text(350, "Qty", 10, True)
    text(410, "Unit price", 10, True)
    text(490, "Amount", 10, True)
    advance(10)
    line()

    for item in invoice["items"]:
        advance(20)
        text(48, item["description"][:52], 10)
        text(350, fmt_qty(item["qty"]), 10)
        text(410, f"{item['unit_price']:.2f}", 10)
        text(490, f"{item['line_total']:.2f}", 10)

    advance(14)
    line()
    totals = [
        ("Subtotal", invoice["subtotal"]),
        ("Discount", -invoice["discount"]),
        (f"Tax ({fmt_qty(invoice['tax_rate'])}%)", invoice["tax"]),
        ("TOTAL DUE", invoice["total"]),
    ]
    for label, amount in totals:
        advance(20)
        bold = label == "TOTAL DUE"
        text(360, label, 11, bold)
        text(465, f"{currency} {amount:.2f}", 11, bold)

    if invoice["notes"]:
        advance(34)
        text(48, "Notes:", 10, True)
        advance(15)
        text(48, invoice["notes"][:105], 9)

    pages.append(commands)

    objects: list[bytes] = []
    # 1 catalog, 2 pages, 3 regular font, 4 bold font, then page/content pairs.
    page_ids = [5 + i * 2 for i in range(len(pages))]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    for page_commands in pages:
        content = "\n".join(page_commands).encode("latin-1")
        content_id = len(objects) + 2
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode()
        )
        objects.append(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream")

    output = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode())
        output.extend(obj)
        output.extend(b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(output)


class Handler(BaseHTTPRequestHandler):
    server_version = "CorakKitaInvoiceAPI/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.rstrip("/") in ("", "/health"):
            self.send_json(200, {"status": "ok", "service": "invoice-pdf-api", "version": "1.0.0"})
        else:
            self.send_json(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path not in ("/invoice", "/invoice/base64"):
            self.send_json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                raise ValueError("request body size is invalid")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            invoice = validate(payload)
            pdf = build_pdf(invoice)
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            self.send_json(400, {"error": str(exc)})
            return

        if self.path == "/invoice/base64":
            self.send_json(200, {
                "filename": f"{invoice['invoice_no']}.pdf",
                "content_type": "application/pdf",
                "pdf_base64": base64.b64encode(pdf).decode(),
                "currency": invoice["currency"],
                "subtotal": str(invoice["subtotal"]),
                "discount": str(invoice["discount"]),
                "tax": str(invoice["tax"]),
                "total": str(invoice["total"]),
            })
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Disposition", f'attachment; filename="{invoice["invoice_no"]}.pdf"')
        self.send_header("Content-Length", str(len(pdf)))
        self.end_headers()
        self.wfile.write(pdf)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
