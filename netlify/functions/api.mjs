const MAX_ITEMS = 200;

function clean(value, limit = 200) {
  return String(value ?? "").replace(/[\r\n]/g, " ").trim()
    .replace(/[^\x20-\x7E]/g, "?").slice(0, limit);
}
function num(value, field) {
  const result = Number(value);
  if (!Number.isFinite(result)) throw new Error(`${field} must be a number`);
  return result;
}
function round2(value) { return Math.round((value + Number.EPSILON) * 100) / 100; }
function validate(payload) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) throw new Error("JSON body must be an object");
  if (!Array.isArray(payload.items) || payload.items.length === 0) throw new Error("items must be a non-empty array");
  if (payload.items.length > MAX_ITEMS) throw new Error(`items cannot exceed ${MAX_ITEMS}`);
  let subtotal = 0;
  const items = payload.items.map((item, index) => {
    if (!item || typeof item !== "object") throw new Error(`items[${index + 1}] must be an object`);
    const description = clean(item.description, 120);
    if (!description) throw new Error(`items[${index + 1}].description is required`);
    const qty = num(item.qty ?? 1, `items[${index + 1}].qty`);
    const unitPrice = num(item.unit_price, `items[${index + 1}].unit_price`);
    if (qty <= 0 || unitPrice < 0) throw new Error(`items[${index + 1}] qty must be > 0 and unit_price >= 0`);
    const lineTotal = round2(qty * unitPrice);
    subtotal += lineTotal;
    return { description, qty, unitPrice: round2(unitPrice), lineTotal };
  });
  subtotal = round2(subtotal);
  const taxRate = num(payload.tax_rate ?? 0, "tax_rate");
  const discount = num(payload.discount ?? 0, "discount");
  if (taxRate < 0 || taxRate > 100) throw new Error("tax_rate must be between 0 and 100");
  if (discount < 0 || discount > subtotal) throw new Error("discount must be between 0 and subtotal");
  const currency = clean(payload.currency ?? "USD", 8).toUpperCase() || "USD";
  if (!/^[A-Z]{3}$/.test(currency)) throw new Error("currency must be a 3-letter code such as USD or MYR");
  const tax = round2((subtotal - discount) * taxRate / 100);
  return {
    invoiceNo: clean(payload.invoice_no ?? "INV-001", 60),
    issueDate: clean(payload.issue_date, 30), dueDate: clean(payload.due_date, 30),
    sellerName: clean(payload.seller_name ?? "Seller", 100), sellerEmail: clean(payload.seller_email, 100),
    buyerName: clean(payload.buyer_name ?? "Buyer", 100), buyerEmail: clean(payload.buyer_email, 100),
    notes: clean(payload.notes, 300), currency, items, subtotal,
    discount: round2(discount), taxRate, tax, total: round2(subtotal - discount + tax),
  };
}
function esc(text) { return text.replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)"); }
function buildPdf(inv) {
  const pages = []; let commands = []; let y = 800;
  const newPage = () => { if (commands.length) pages.push(commands); commands = []; y = 800; };
  const text = (x, value, size = 11, bold = false) =>
    commands.push(`BT /${bold ? "F2" : "F1"} ${size} Tf ${x} ${y} Td (${esc(value)}) Tj ET`);
  const line = () => commands.push(`0.7 w 48 ${y} m 547 ${y} l S`);
  const advance = (amount = 18) => { y -= amount; if (y < 70) newPage(); };
  text(48, "INVOICE", 26, true); text(390, inv.invoiceNo, 12, true); advance(30);
  text(48, inv.sellerName, 13, true);
  if (inv.sellerEmail) { advance(16); text(48, inv.sellerEmail, 10); }
  advance(28); text(48, "Bill to:", 11, true); advance(16); text(48, inv.buyerName);
  if (inv.buyerEmail) { advance(15); text(48, inv.buyerEmail, 10); }
  if (inv.issueDate) { advance(24); text(48, `Issue date: ${inv.issueDate}`, 10); }
  if (inv.dueDate) { advance(15); text(48, `Due date: ${inv.dueDate}`, 10); }
  advance(30); line(); advance(18);
  text(48, "Description", 10, true); text(350, "Qty", 10, true);
  text(410, "Unit price", 10, true); text(490, "Amount", 10, true);
  advance(10); line();
  for (const item of inv.items) {
    advance(20); text(48, item.description.slice(0, 52), 10); text(350, String(item.qty), 10);
    text(410, item.unitPrice.toFixed(2), 10); text(490, item.lineTotal.toFixed(2), 10);
  }
  advance(14); line();
  for (const [label, amount] of [["Subtotal", inv.subtotal], ["Discount", -inv.discount],
      [`Tax (${inv.taxRate}%)`, inv.tax], ["TOTAL DUE", inv.total]]) {
    advance(20); const bold = label === "TOTAL DUE";
    text(360, label, 11, bold); text(465, `${inv.currency} ${amount.toFixed(2)}`, 11, bold);
  }
  if (inv.notes) { advance(34); text(48, "Notes:", 10, true); advance(15); text(48, inv.notes.slice(0, 105), 9); }
  pages.push(commands);

  const objects = [];
  const pageIds = pages.map((_, i) => 5 + i * 2);
  objects.push("<< /Type /Catalog /Pages 2 0 R >>");
  objects.push(`<< /Type /Pages /Kids [${pageIds.map(id => `${id} 0 R`).join(" ")}] /Count ${pages.length} >>`);
  objects.push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>");
  objects.push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>");
  for (const page of pages) {
    const content = page.join("\n");
    const contentId = objects.length + 2;
    objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${contentId} 0 R >>`);
    objects.push(`<< /Length ${content.length} >>\nstream\n${content}\nendstream`);
  }
  let output = "%PDF-1.4\n"; const offsets = [];
  objects.forEach((obj, index) => { offsets.push(output.length); output += `${index + 1} 0 obj\n${obj}\nendobj\n`; });
  const xref = output.length;
  output += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const offset of offsets) output += `${String(offset).padStart(10, "0")} 00000 n \n`;
  output += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return new TextEncoder().encode(output);
}
function json(status, payload) {
  return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } });
}
export default async (request) => {
    const url = new URL(request.url);
    if (request.method === "GET" && (url.pathname === "/" || url.pathname === "/health")) {
      return json(200, { status: "ok", service: "invoice-pdf-api", version: "1.0.0" });
    }
    if (request.method !== "POST" || !["/invoice", "/invoice/base64"].includes(url.pathname)) {
      return json(404, { error: "not found" });
    }
    try {
      const invoice = validate(await request.json());
      const pdf = buildPdf(invoice);
      if (url.pathname === "/invoice/base64") {
        let binary = ""; for (const byte of pdf) binary += String.fromCharCode(byte);
        return json(200, {
          filename: `${invoice.invoiceNo}.pdf`, content_type: "application/pdf",
          pdf_base64: btoa(binary), currency: invoice.currency,
          subtotal: invoice.subtotal.toFixed(2), discount: invoice.discount.toFixed(2),
          tax: invoice.tax.toFixed(2), total: invoice.total.toFixed(2),
        });
      }
      return new Response(pdf, { headers: {
        "Content-Type": "application/pdf",
        "Content-Disposition": `attachment; filename="${invoice.invoiceNo}.pdf"`,
      }});
    } catch (error) {
      return json(400, { error: error.message || "invalid request" });
    }
};
export const config = { path: ["/health", "/invoice", "/invoice/base64"] };
