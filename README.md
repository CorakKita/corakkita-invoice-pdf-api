# CorakKita Invoice PDF API

Dependency-free micro-SaaS API that converts invoice JSON into a clean PDF.

## Endpoints

- `GET /health` — service status
- `POST /invoice` — returns `application/pdf`
- `POST /invoice/base64` — returns JSON with `pdf_base64` and calculated totals

## Example request

```json
{
  "invoice_no": "INV-100",
  "issue_date": "2026-12-06",
  "due_date": "2026-12-20",
  "seller_name": "CorakKita",
  "seller_email": "hello@example.com",
  "buyer_name": "Example Buyer",
  "currency": "MYR",
  "tax_rate": 6,
  "discount": 10,
  "items": [
    {"description": "Design service", "qty": 2, "unit_price": 50},
    {"description": "Hosting", "qty": 1, "unit_price": 20}
  ],
  "notes": "Payment due within 14 days."
}
```

## Run

```bash
python3 app.py --host 0.0.0.0 --port 8000
```

## RapidAPI listing draft

**Name:** Invoice PDF Generator API  
**Tagline:** Generate professional invoice PDFs from JSON in one API call.  
**Features:** itemised totals, discount, percentage tax, multi-page invoices, direct PDF or base64 response, no stored invoice data.  
**Suggested plans:** Free 25 requests/month; Basic US$5 for 500 requests; Pro US$15 for 3,000 requests. Pricing must be checked against hosting costs and RapidAPI fees before publishing.
