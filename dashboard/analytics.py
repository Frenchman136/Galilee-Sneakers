"""Sales and profit numbers for the owner's dashboard. One country (one currency) at a time: never mixes currencies.

Definitions (kept simple on purpose):
  sales   = price x quantity of every pair on orders that are confirmed or later (shop sales included)
  cost    = what those pairs cost the shop (copied onto the order line when it was sold)
  profit  = sales - cost            (called "gross profit")
  net     = profit - expenses       (what the owner really keeps)
Delivery fees are not counted as sales. Order lines with no cost entered are left out of profit and counted separately.
"""
from datetime import timedelta

from django.core.files.storage import default_storage
from django.db.models import Count, F, Max, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from catalog.models import ProductPrice, Variant
from core.models import Expense
from orders.models import Order, OrderItem

COUNTED = [Order.CONFIRMED, Order.PAID, Order.PACKED, Order.OUT_FOR_DELIVERY, Order.DELIVERED]
SALES = F("unit_price") * F("quantity")
COST = F("unit_cost") * F("quantity")


def can_see_profit(user):
    return user.is_active and (user.is_superuser or user.groups.filter(name="Owner").exists())


def _window(days):
    """(start, end) as aware datetimes. days=1 means today only."""
    end = timezone.now()
    start = timezone.localtime(end).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    return start, end


def _totals(country, start, end):
    items = OrderItem.objects.filter(order__country=country, order__status__in=COUNTED,
                                     order__created_at__gte=start, order__created_at__lt=end)
    costed = items.filter(unit_cost__gt=0)
    sales = items.aggregate(s=Sum(SALES))["s"] or 0
    costed_sales = costed.aggregate(s=Sum(SALES))["s"] or 0
    cost = costed.aggregate(c=Sum(COST))["c"] or 0
    expenses = Expense.objects.filter(country=country, date__gte=timezone.localtime(start).date(),
                                      date__lte=timezone.localtime(end).date()).aggregate(a=Sum("amount"))["a"] or 0
    profit = costed_sales - cost
    return {
        "sales": sales, "cost": cost, "profit": profit, "expenses": expenses, "net": profit - expenses,
        "orders": Order.objects.filter(country=country, status__in=COUNTED, created_at__gte=start, created_at__lt=end).count(),
        "pairs": items.aggregate(q=Sum("quantity"))["q"] or 0,
        "no_cost_lines": items.filter(unit_cost=0).count(),
    }


def _change(now, before):
    if not before:
        return None
    return round(100 * (now - before) / abs(before))


def build_report(country, days):
    start, end = _window(days)
    prev_start, prev_end = start - timedelta(days=days), start
    now, before = _totals(country, start, end), _totals(country, prev_start, prev_end)
    now["sales_change"] = _change(now["sales"], before["sales"])
    now["profit_change"] = _change(now["profit"], before["profit"])
    now["net_change"] = _change(now["net"], before["net"])

    # per day, online vs shop
    items = OrderItem.objects.filter(order__country=country, order__status__in=COUNTED,
                                     order__created_at__gte=start, order__created_at__lt=end)
    rows = (items.annotate(d=TruncDate("order__created_at", tzinfo=timezone.get_current_timezone()))
            .values("d").annotate(
                online=Sum(SALES, filter=Q(order__source=Order.ONLINE)),
                shop=Sum(SALES, filter=Q(order__source=Order.WALK_IN)),
                cost=Sum(COST, filter=Q(unit_cost__gt=0)),
                costed_sales=Sum(SALES, filter=Q(unit_cost__gt=0)),
            ).order_by("d"))
    by_day = {r["d"]: r for r in rows}
    exp_by_day = {r["date"]: r["a"] for r in Expense.objects.filter(
        country=country, date__gte=timezone.localtime(start).date()).values("date").annotate(a=Sum("amount"))}
    labels, online, shop, profit, expenses = [], [], [], [], []
    day = timezone.localtime(start).date()
    for _ in range(days):
        r = by_day.get(day, {})
        labels.append(day.strftime("%d %b"))
        online.append(r.get("online") or 0)
        shop.append(r.get("shop") or 0)
        profit.append((r.get("costed_sales") or 0) - (r.get("cost") or 0))
        expenses.append(exp_by_day.get(day, 0))
        day += timedelta(days=1)

    split = {}
    for source in (Order.ONLINE, Order.WALK_IN):
        part = items.filter(order__source=source)
        s = part.aggregate(s=Sum(SALES))["s"] or 0
        c = part.filter(unit_cost__gt=0)
        split[source] = {"sales": s, "profit": (c.aggregate(s=Sum(SALES))["s"] or 0) - (c.aggregate(c=Sum(COST))["c"] or 0),
                         "pairs": part.aggregate(q=Sum("quantity"))["q"] or 0}

    best = list(items.filter(unit_cost__gt=0).values("product_name").annotate(
        units=Sum("quantity"), sales=Sum(SALES), profit=Sum(SALES) - Sum(COST), image=Max("image_base"),
        product_id=Max("variant__product_id")).order_by("-profit")[:5])
    for row in best:
        row["photo"] = default_storage.url(f"{row['image']}-200w.webp") if row["image"] else ""

    detail = {}
    if days <= 90:
        for r in (items.annotate(d=TruncDate("order__created_at", tzinfo=timezone.get_current_timezone()))
                  .values("d", "product_name", "order__source").annotate(q=Sum("quantity"), s=Sum(SALES)).order_by("d", "-s")):
            detail.setdefault(r["d"].strftime("%d %b"), []).append(
                {"name": r["product_name"], "qty": r["q"], "sales": r["s"],
                 "source": "Shop" if r["order__source"] == Order.WALK_IN else "Online"})

    # stock on the shelf right now
    stock = {"pairs": 0, "at_cost": 0, "at_price": 0, "no_cost_products": 0}
    sold_recently = set(OrderItem.objects.filter(
        order__country=country, order__status__in=COUNTED,
        order__created_at__gte=timezone.now() - timedelta(days=30)).values_list("variant__product_id", flat=True))
    slow = []
    for pp in (ProductPrice.objects.filter(country=country, product__status="published")
               .select_related("product").annotate(
                   units=Sum("product__variants__stock", filter=Q(product__variants__is_active=True)))):
        units = pp.units or 0
        stock["pairs"] += units
        stock["at_cost"] += units * pp.cost
        stock["at_price"] += units * pp.current
        if not pp.cost:
            stock["no_cost_products"] += 1
        if units and pp.product_id not in sold_recently:
            slow.append({"name": pp.product.name, "units": units, "tied_up": units * pp.cost, "product_id": pp.product_id})
    slow.sort(key=lambda r: -r["units"])
    stock["potential_profit"] = stock["at_price"] - stock["at_cost"]

    return {
        "country": country.code, "currency": country.currency_code, "days": days,
        "totals": now, "split": split, "detail": detail, "best": best, "stock": stock, "slow": slow[:8],
        "chart": {"labels": labels, "online": online, "shop": shop, "profit": profit, "expenses": expenses},
    }


# ------------------------------------------------------------------------------ home page pieces
PERIOD_WORDS = {1: ("today", "yesterday"), 7: ("this week", "the week before"),
                30: ("in the last 30 days", "the 30 days before"), 365: ("in the last year", "the year before")}


def greeting(user):
    hour = timezone.localtime().hour
    part = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
    name = (user.first_name or user.get_username() or "there").split()[0].title()
    return {"line": f"Good {part}, {name}", "date": timezone.localtime().strftime("%A %d %B")}


def headline(report, days):
    t = report["totals"]
    cur = report["currency"]
    when, before = PERIOD_WORDS.get(days, PERIOD_WORDS[30])
    if t["sales"] == 0:
        return {"tone": "quiet", "big": f"No sales {when} yet", "small": "Sales you record or customers order will show here.", "when": when}
    if t["no_cost_lines"] and t["profit"] == 0:
        return {"tone": "nocost", "big": f"{cur} {t['sales']:,} sold {when}",
                "small": "Enter what each shoe cost you to see your profit.", "when": when}
    word, amount = ("made", t["profit"]) if t["profit"] >= 0 else ("lost", -t["profit"])
    change = t["profit_change"]
    return {"tone": "gain" if t["profit"] >= 0 else "loss", "big": f"You {word} {cur} {amount:,} {'profit ' if word == 'made' else ''}{when}".replace("  ", " "),
            "small": "before expenses", "when": when, "change": change, "before": before}


def month_goal(country):
    today = timezone.localdate()
    start = timezone.make_aware(timezone.datetime(today.year, today.month, 1))
    sold = OrderItem.objects.filter(order__country=country, order__status__in=COUNTED, order__created_at__gte=start
                                    ).aggregate(s=Sum(SALES))["s"] or 0
    if not country.monthly_target:
        return {"set": False, "sold": sold}
    import calendar

    days_left = calendar.monthrange(today.year, today.month)[1] - today.day
    pct = min(100, round(100 * sold / country.monthly_target))
    return {"set": True, "sold": sold, "target": country.monthly_target, "pct": pct,
            "to_go": max(0, country.monthly_target - sold), "days_left": days_left}


def attention(user):
    from django.urls import reverse

    from inventory.services import low_stock_variants

    from catalog.models import Variant

    changelist = reverse("admin:orders_order_changelist")
    rows = []

    def add(n, one, many, button, url, tone="todo"):
        if n:
            rows.append({"text": (one if n == 1 else many).format(n=n), "button": button, "url": url, "tone": tone})

    add(Order.objects.filter(status=Order.PENDING).count(), "{n} order is waiting for you to confirm",
        "{n} orders are waiting for you to confirm", "Confirm", f"{changelist}?status__exact=pending")
    add(Order.objects.filter(status__in=[Order.CONFIRMED, Order.PAID]).count(), "{n} order is ready to pack",
        "{n} orders are ready to pack", "Pack", f"{changelist}?status__exact=confirmed")
    add(Order.objects.filter(status=Order.OUT_FOR_DELIVERY).count(), "{n} order is out for delivery",
        "{n} orders are out for delivery", "See", f"{changelist}?status__exact=out_for_delivery", "info")
    add(Order.objects.filter(needs_review=True).count(), "{n} order needs a closer look",
        "{n} orders need a closer look", "Check", f"{changelist}?needs_review__exact=1", "alert")
    if user.has_perm("inventory.add_stockmovement"):
        stock_url = reverse("dashboard:receive")
        add(low_stock_variants().count(), "{n} size is almost out of stock", "{n} sizes are almost out of stock", "Restock", stock_url)
        add(Variant.objects.filter(is_active=True, stock=0, product__status="published").count(),
            "{n} size is sold out but still on the website", "{n} sizes are sold out but still on the website", "Restock", stock_url, "alert")
    return rows


def activity(limit=8):
    from django.utils.timesince import timesince

    out = []
    for o in Order.objects.select_related("country").prefetch_related("items")[:limit]:
        first = o.items.all()[0].product_name if o.items.all() else "Order"
        more = o.items.count() - 1
        label = f"{first}" + (f" +{more} more" if more > 0 else "")
        if o.source == Order.WALK_IN:
            text, icon = f"Shop sale: {label}", "shop"
        else:
            text, icon = f"{o.customer_name}: {label} ({o.get_status_display().lower()})", "online"
        out.append({"icon": icon, "text": text, "amount": f"{o.currency} {o.total:,}", "ago": timesince(o.created_at).split(",")[0] + " ago",
                    "pk": o.pk})
    return out


def checklist():
    from catalog.models import Product, ProductPrice, Variant

    products = Product.objects.exists()
    costs = products and not ProductPrice.objects.filter(cost=0).exists()
    stock = Variant.objects.filter(stock__gt=0).exists()
    steps = [("Add your first shoes", products, "admin:catalog_product_add"),
             ("Enter what each shoe cost you", costs, "admin:catalog_product_changelist"),
             ("Add your stock (pairs per size)", stock, "dashboard:receive")]
    return steps if not all(done for _, done, _ in steps) else []
