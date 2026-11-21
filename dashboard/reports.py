"""Printable reports (PDF) and spreadsheet versions (CSV). Every one carries the shop name, logo, contact details,
the title, the period, who made it and when, and ends with a signature line and the shop stamp."""
import calendar
import csv
import io
from datetime import date, datetime, time, timedelta

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import F, Sum
from django.http import Http404, HttpResponse
from django.template.response import TemplateResponse
from django.utils import timezone

from catalog.models import ProductPrice, Variant
from core import branding
from core.models import Country, Expense, SiteSettings
from orders.models import Order, OrderItem

from .analytics import COUNTED, can_see_profit

KINDS = {
    "summary": ("Sales and profit report", "Totals, online vs shop, profit, expenses and best sellers."),
    "sales": ("Sales list", "Every pair sold: date, price, cost and profit."),
    "stock": ("Stock report", "Every size in stock with its value."),
    "expenses": ("Expenses report", "Rent, transport, ads and other spending."),
    "orders": ("Orders report", "Online and shop orders with delivery and payment status."),
}


# --------------------------------------------------------------------------------------------- period
def parse_period(text):
    """'2026-11' -> November 2026, '2026' -> whole year. Returns (start date, end date inclusive, label)."""
    text = (text or "").strip()
    today = timezone.localdate()
    try:
        if len(text) == 4:
            y = int(text)
            return date(y, 1, 1), date(y, 12, 31), f"Year {y}"
        y, m = (int(x) for x in text.split("-"))
        return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1]), date(y, m, 1).strftime("%B %Y")
    except (ValueError, TypeError):
        return date(today.year, today.month, 1), date(today.year, today.month, calendar.monthrange(today.year, today.month)[1]), today.strftime("%B %Y")


def _bounds(start, end):
    tz = timezone.get_current_timezone()
    return (timezone.make_aware(datetime.combine(start, time.min), tz),
            timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), tz))


def _money(n):
    return f"{int(n):,}"


# ------------------------------------------------------------------------------------------- builders
def _items(country, a, b):
    return OrderItem.objects.filter(order__country=country, order__status__in=COUNTED,
                                    order__created_at__gte=a, order__created_at__lt=b)


def build(kind, country, start, end):
    a, b = _bounds(start, end)
    cur = country.currency_code
    if kind == "summary":
        items = _items(country, a, b)
        sales = items.aggregate(s=Sum(F("unit_price") * F("quantity")))["s"] or 0
        costed = items.filter(unit_cost__gt=0)
        csales = costed.aggregate(s=Sum(F("unit_price") * F("quantity")))["s"] or 0
        cost = costed.aggregate(c=Sum(F("unit_cost") * F("quantity")))["c"] or 0
        profit = csales - cost
        exp = Expense.objects.filter(country=country, date__gte=start, date__lte=end).aggregate(s=Sum("amount"))["s"] or 0
        orders = Order.objects.filter(country=country, status__in=COUNTED, created_at__gte=a, created_at__lt=b)
        online = items.filter(order__source=Order.ONLINE).aggregate(s=Sum(F("unit_price") * F("quantity")))["s"] or 0
        shop = items.filter(order__source=Order.WALK_IN).aggregate(s=Sum(F("unit_price") * F("quantity")))["s"] or 0
        no_cost = items.filter(unit_cost=0).count()
        summary = [
            ("Total sales", f"{cur} {_money(sales)}"), ("   of which online", f"{cur} {_money(online)}"),
            ("   of which in the shop", f"{cur} {_money(shop)}"),
            ("Cost of the shoes sold", f"{cur} {_money(cost)}"),
            ("Profit on shoes", f"{cur} {_money(profit)}"
             + (f"  ({round(100 * profit / csales)}% of sales)" if csales else "")),
            ("Expenses", f"{cur} {_money(exp)}"),
            ("PROFIT YOU KEEP" if profit - exp >= 0 else "LOSS", f"{cur} {_money(profit - exp)}"),
            ("Orders / pairs sold", f"{orders.count()} orders / {items.aggregate(q=Sum('quantity'))['q'] or 0} pairs"),
        ]
        if no_cost:
            summary.append(("Note", f"{no_cost} sold item(s) have no cost price, so they are left out of profit."))
        best = (items.filter(unit_cost__gt=0).values("product_name").annotate(
            q=Sum("quantity"), s=Sum(F("unit_price") * F("quantity")), c=Sum(F("unit_cost") * F("quantity"))).order_by("-s"))
        rows = []
        for r in best:
            p = r["s"] - r["c"]
            rows.append([r["product_name"], r["q"], _money(r["s"]), _money(r["c"]), _money(p), f"{round(100 * p / r['s'])}%" if r["s"] else ""])
        sections = [{"heading": "Sales by shoe (best profit first)", "headers": ["Shoe", "Pairs", f"Sales ({cur})", f"Cost ({cur})", f"Profit ({cur})", "Margin"],
                     "rows": rows, "align": "LRRRRR", "totals": None}]
        by_cat = Expense.objects.filter(country=country, date__gte=start, date__lte=end).values("category").annotate(s=Sum("amount")).order_by("-s")
        labels = dict(Expense.CATEGORY_CHOICES)
        if by_cat:
            sections.append({"heading": "Expenses by type", "headers": ["Type", f"Amount ({cur})"],
                             "rows": [[labels.get(r["category"], r["category"]), _money(r["s"])] for r in by_cat], "align": "LR", "totals": ["Total", _money(exp)]})
        return {"summary": summary, "sections": sections, "landscape": False}

    if kind == "sales":
        rows, ts, tc, tp = [], 0, 0, 0
        for i in _items(country, a, b).select_related("order").order_by("order__created_at"):
            s_, c_ = i.unit_price * i.quantity, i.unit_cost * i.quantity
            p_ = s_ - c_ if i.unit_cost else None
            ts += s_
            tc += c_ if i.unit_cost else 0
            tp += p_ or 0
            rows.append([timezone.localtime(i.order.created_at).strftime("%d %b %Y"), i.order.reference,
                         "Shop" if i.order.source == Order.WALK_IN else "Online", i.product_name, i.size, i.quantity,
                         _money(i.unit_price), _money(i.unit_cost) if i.unit_cost else "-", _money(s_),
                         _money(p_) if p_ is not None else "-", i.order.payment_method_label])
        return {"summary": [], "landscape": True, "sections": [{
            "heading": "", "headers": ["Date", "Receipt / order", "Where", "Shoe", "Size", "Qty", f"Price ({cur})", f"Cost ({cur})", f"Sales ({cur})", f"Profit ({cur})", "Paid by"],
            "rows": rows, "align": "LLLLLRRRRRL", "totals": ["Total", "", "", "", "", "", "", "", _money(ts), _money(tp), ""]}]}

    if kind == "stock":
        prices = {p.product_id: p for p in ProductPrice.objects.filter(country=country)}
        rows, tv, tp_, pairs = [], 0, 0, 0
        for v in Variant.objects.filter(is_active=True, stock__gt=0).select_related("product").order_by("product__name", "size"):
            pr = prices.get(v.product_id)
            cost, price = (pr.cost, pr.current) if pr else (0, 0)
            tv += v.stock * cost
            tp_ += v.stock * price
            pairs += v.stock
            rows.append([v.product.name, v.size_label, v.color or "-", v.stock, _money(cost) if cost else "-", _money(v.stock * cost) if cost else "-",
                         _money(price) if price else "-", _money(v.stock * price) if price else "-"])
        return {"summary": [("Pairs in stock", str(pairs)), (f"Value at cost", f"{cur} {_money(tv)}"),
                            ("Value at selling price", f"{cur} {_money(tp_)}"), ("Profit waiting on the shelf", f"{cur} {_money(tp_ - tv)}")],
                "landscape": True, "sections": [{"heading": "", "headers": ["Shoe", "Size", "Colour", "In stock", f"Cost ({cur})", f"Value at cost", f"Price ({cur})", "Value at price"],
                                                 "rows": rows, "align": "LLLRRRRR", "totals": ["Total", "", "", str(pairs), "", _money(tv), "", _money(tp_)]}]}

    if kind == "expenses":
        qs = Expense.objects.filter(country=country, date__gte=start, date__lte=end).order_by("date")
        total = qs.aggregate(s=Sum("amount"))["s"] or 0
        rows = [[e.date.strftime("%d %b %Y"), e.get_category_display(), e.note or "-", _money(e.amount)] for e in qs]
        return {"summary": [("Total expenses", f"{cur} {_money(total)}")], "landscape": False, "sections": [
            {"heading": "", "headers": ["Date", "Type", "Note", f"Amount ({cur})"], "rows": rows, "align": "LLLR", "totals": ["Total", "", "", _money(total)]}]}

    if kind == "orders":
        qs = Order.objects.filter(country=country, created_at__gte=a, created_at__lt=b).order_by("created_at")
        rows, total = [], 0
        for o in qs:
            if o.status != Order.CANCELLED:
                total += o.total
            rows.append([timezone.localtime(o.created_at).strftime("%d %b %Y"), o.reference, "Shop" if o.source == Order.WALK_IN else "Online",
                         o.customer_name, o.delivery_zone_name or "-", _money(o.total), o.payment_method_label, o.get_payment_status_display(), o.get_status_display()])
        return {"summary": [("Orders", str(len(rows))), ("Total (not counting cancelled)", f"{cur} {_money(total)}")], "landscape": True, "sections": [
            {"heading": "", "headers": ["Date", "Order", "Where", "Customer", "Delivery area", f"Total ({cur})", "Payment", "Paid?", "Status"],
             "rows": rows, "align": "LLLLLRLLL", "totals": None}]}
    raise Http404()


# ---------------------------------------------------------------------------------------------- outputs
def _meta(request, kind, country, label):
    site = SiteSettings.load()
    return {"shop": site.shop_name, "contact": " · ".join(x for x in [site.address, site.phone, site.email] if x),
            "title": KINDS[kind][0], "period": label, "country": f"{country.name} ({country.currency_code})",
            "by": request.user.get_full_name() or request.user.get_username(),
            "when": timezone.localtime().strftime("%d %B %Y, %H:%M"), "footer": site.receipt_footer}


def make_csv(meta, data):
    buf = io.StringIO()
    w = csv.writer(buf)
    for k, v in (("Shop", meta["shop"]), ("Contact", meta["contact"]), ("Report", meta["title"]), ("Period", meta["period"]),
                 ("Country / currency", meta["country"]), ("Prepared by", meta["by"]), ("Generated", meta["when"])):
        w.writerow([k, v])
    w.writerow([])
    for k, v in data["summary"]:
        w.writerow([k.strip(), v])
    for sec in data["sections"]:
        w.writerow([])
        if sec["heading"]:
            w.writerow([sec["heading"]])
        w.writerow(sec["headers"])
        w.writerows(sec["rows"])
        if sec.get("totals"):
            w.writerow(sec["totals"])
    w.writerow([])
    w.writerow(["Signature: ____________________", "", "Shop stamp:"])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel shows the text correctly


def make_pdf(meta, data):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    size = landscape(A4) if data["landscape"] else A4
    W, H = size
    buf = io.BytesIO()
    logo, stamp = branding.logo_bytes(), branding.stamp_bytes()
    ink, mute, line = colors.HexColor("#1d1d1f"), colors.HexColor("#6e6e73"), colors.HexColor("#d2d2d7")

    def chrome(canvas, doc):
        canvas.saveState()
        lr = ImageReader(io.BytesIO(logo))
        iw, ih = lr.getSize()
        h = 13 * mm
        canvas.drawImage(lr, 15 * mm, H - 12 * mm - h, width=h * iw / ih, height=h, mask="auto")
        canvas.setFont("Helvetica", 8.5)
        canvas.setFillColor(mute)
        canvas.drawRightString(W - 15 * mm, H - 16 * mm, meta["contact"][:110])
        canvas.setStrokeColor(line)
        canvas.line(15 * mm, H - 29 * mm, W - 15 * mm, H - 29 * mm)
        canvas.line(15 * mm, 14 * mm, W - 15 * mm, 14 * mm)
        canvas.drawString(15 * mm, 9.5 * mm, f"{meta['shop']} · {meta['title']} · {meta['period']} · prepared by {meta['by']}, {meta['when']}")
        canvas.drawRightString(W - 15 * mm, 9.5 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=34 * mm, bottomMargin=19 * mm,
                            title=f"{meta['title']} {meta['period']}", author=meta["shop"])
    h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=19, leading=23, textColor=ink)
    sub = ParagraphStyle("sub", fontName="Helvetica", fontSize=10.5, leading=14, textColor=mute)
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=ink, spaceBefore=12, spaceAfter=5)
    cell = ParagraphStyle("cell", fontName="Helvetica", fontSize=8.8, leading=11, textColor=ink)
    story = [Paragraph(meta["title"], h1), Paragraph(f"{meta['period']} · {meta['country']}", sub), Spacer(1, 8)]

    if data["summary"]:
        rows = [[Paragraph(k.replace("   ", "&nbsp;&nbsp;&nbsp;"), cell), Paragraph(f"<b>{v}</b>", cell)] for k, v in data["summary"]]
        t = Table(rows, colWidths=[62 * mm, None], hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f5f5f7")), ("LINEBELOW", (0, 0), (-1, -2), 0.3, line),
                               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
        story += [t, Spacer(1, 6)]

    avail = W - 30 * mm
    for sec in data["sections"]:
        if sec["heading"]:
            story.append(Paragraph(sec["heading"], h2))
        right = [i for i, c in enumerate(sec["align"]) if c == "R"]
        body = [[Paragraph(str(c), cell) if i not in right else str(c) for i, c in enumerate(r)] for r in sec["rows"]] or [["Nothing in this period."] + [""] * (len(sec["headers"]) - 1)]
        head = [Paragraph(f"<b>{h}</b>", ParagraphStyle("th", parent=cell, textColor=colors.white, alignment=2 if i in right else 0)) for i, h in enumerate(sec["headers"])]
        data_rows = [head] + body + ([[Paragraph(f"<b>{c}</b>", cell) if i not in right else f"{c}" for i, c in enumerate(sec["totals"])]] if sec.get("totals") else [])
        # give text columns more room than number columns
        weights = [2.6 if c == "L" else 1.3 for c in sec["align"]]
        widths = [avail * w / sum(weights) for w in weights]
        t = Table(data_rows, colWidths=widths, repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), ink), ("FONTNAME", (0, 1), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 1), (-1, -1), 8.8),
                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f5f7")]),
                 ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LINEBELOW", (0, 0), (-1, -1), 0.25, line)]
        for i in right:
            style.append(("ALIGN", (i, 0), (i, -1), "RIGHT"))
        if sec.get("totals"):
            style += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("LINEABOVE", (0, -1), (-1, -1), 1, ink), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#ececf0"))]
        t.setStyle(TableStyle(style))
        story.append(t)

    sig = Table([["", Image(io.BytesIO(stamp), width=34 * mm, height=34 * mm)],
                 [Paragraph("Prepared by: " + meta["by"], cell), ""],
                 [Paragraph("Owner's signature: ______________________________", cell), Paragraph(meta["footer"], ParagraphStyle("f", parent=cell, textColor=mute, alignment=2))]],
                colWidths=[avail - 50 * mm, 50 * mm], hAlign="LEFT")
    sig.setStyle(TableStyle([("ALIGN", (1, 0), (1, 0), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("SPAN", (0, 0), (0, 1))]))
    story += [Spacer(1, 16), KeepTogether([sig])]
    doc.build(story, onFirstPage=chrome, onLaterPages=chrome)
    return buf.getvalue()


# ------------------------------------------------------------------------------------------------ views
def _allowed(request):
    if not can_see_profit(request.user):
        raise Http404()


@staff_member_required
def reports_page(request):
    _allowed(request)
    from django.contrib import admin

    today = timezone.localdate()
    months = []
    d = date(today.year, today.month, 1)
    for _ in range(12):
        months.append((d.strftime("%Y-%m"), d.strftime("%B %Y")))
        d = (d - timedelta(days=1)).replace(day=1)
    years = [(str(today.year), f"Whole year {today.year}"), (str(today.year - 1), f"Whole year {today.year - 1}")]
    ctx = {**admin.site.each_context(request), "title": "Reports", "months": months + years,
           "countries": Country.objects.filter(is_active=True).order_by("position", "name"),
           "kinds": [(k, v[0], v[1]) for k, v in KINDS.items()]}
    return TemplateResponse(request, "admin/reports.html", ctx)


@staff_member_required
def download(request, kind, fmt):
    _allowed(request)
    if kind not in KINDS or fmt not in ("pdf", "csv"):
        raise Http404()
    country = Country.objects.filter(code=request.GET.get("c", "").upper(), is_active=True).first() or Country.objects.filter(is_active=True).first()
    start, end, label = parse_period(request.GET.get("period"))
    meta = _meta(request, kind, country, label)
    data = build(kind, country, start, end)
    name = f"{meta['shop'].replace(' ', '-')}_{kind}_{label.replace(' ', '-')}.{fmt}"
    if fmt == "csv":
        response = HttpResponse(make_csv(meta, data), content_type="text/csv; charset=utf-8")
    else:
        response = HttpResponse(make_pdf(meta, data), content_type="application/pdf")
    disposition = "inline" if (fmt == "pdf" and request.GET.get("view")) else "attachment"
    response["Content-Disposition"] = f'{disposition}; filename="{name}"'
    return response
