import hashlib
import hmac
import json

from django.test import TestCase, override_settings

from core.models import Country
from core.testutils import make_product, make_zone
from orders.models import Order, Payment
from orders.services import Line, OrderError, cancel_order, confirm_order, create_order, record_walk_in_sale, set_order_status
from payments.services import handle_payment_event


def place(variant, qty=1, code="UG", method="cash_on_delivery", fee=8000, phone="+256772123456"):
    country = Country.objects.get(code=code)
    return create_order(country=country, lines=[Line(variant, qty)], customer_name="Ann Test", phone=phone,
                        payment_method=method, zone=make_zone(code, fee), address="Somewhere")


class OrderLifecycle(TestCase):
    def setUp(self):
        self.product = make_product()
        self.v41 = self.product.variants.get(size="41")

    def test_creating_an_order_does_not_touch_stock(self):
        order = place(self.v41, 2)
        self.v41.refresh_from_db()
        self.assertEqual((self.v41.stock, order.total, order.status), (3, 2 * 100000 + 8000, Order.PENDING))
        self.assertRegex(order.reference, r"^SS-\d{8}-[A-Z2-9]{5}$")

    def test_confirm_takes_stock_and_cancel_returns_it(self):
        order = place(self.v41, 2)
        confirm_order(order)
        self.v41.refresh_from_db()
        self.assertEqual(self.v41.stock, 1)
        cancel_order(order)
        self.v41.refresh_from_db()
        self.assertEqual(self.v41.stock, 3)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.CANCELLED)

    def test_cancel_twice_does_not_return_stock_twice(self):
        order = place(self.v41, 1)
        confirm_order(order)
        cancel_order(order)
        with self.assertRaises(OrderError):
            cancel_order(order)
        self.v41.refresh_from_db()
        self.assertEqual(self.v41.stock, 3)

    def test_cannot_skip_steps(self):
        order = place(self.v41)
        with self.assertRaises(OrderError):
            set_order_status(order, Order.DELIVERED)

    def test_cannot_order_more_than_stock(self):
        with self.assertRaises(OrderError):
            place(self.v41, 4)

    def test_sold_out_size_rejected_and_nothing_created(self):
        v = self.product.variants.get(size="42")
        place(v, 1)  # fine: 1 in stock
        with self.assertRaises(OrderError):
            place(v, 2)
        self.assertEqual(Order.objects.count(), 1)

    def test_price_comes_from_server_not_customer(self):
        order = place(self.v41, 1)
        self.assertEqual(order.items.get().unit_price, 100000)

    def test_walk_in_sale_reduces_stock_immediately(self):
        record_walk_in_sale(country=Country.objects.get(code="UG"), lines=[Line(self.v41, 1)], payment_method="cash")
        self.v41.refresh_from_db()
        self.assertEqual(self.v41.stock, 2)

    def test_kenya_order_is_priced_in_kes(self):
        order = place(self.v41, 1, code="KE", fee=350, phone="+254712345678")
        self.assertEqual((order.currency, order.total), ("KES", 3850))

    def test_free_delivery_over_threshold(self):
        v = make_product("Pricey", ug_price=450000, sizes=(("41", 2),)).variants.get()
        self.assertEqual(place(v, 1).delivery_fee, 0)


@override_settings(PAYMENT_WEBHOOK_SECRET="s3cret")
class Payments(TestCase):
    def setUp(self):
        self.v = make_product().variants.get(size="41")
        self.order = place(self.v, 1, method="mtn_momo")
        self.payment = Payment.objects.create(order=self.order, provider="mock", method="mtn_momo", reference="R1",
                                              amount=self.order.amount_due_now, phone="+256772123456")

    def test_success_confirms_and_deducts_once_even_if_repeated(self):
        for event in ("e1", "e1", "e2"):  # same event twice, then another event for the same payment
            handle_payment_event("mock", event, "R1", "success", self.payment.amount)
        self.order.refresh_from_db()
        self.v.refresh_from_db()
        self.assertEqual((self.order.status, self.order.payment_status, self.v.stock), (Order.PAID, Order.PAYMENT_PAID, 2))

    def test_wrong_amount_is_flagged_not_paid(self):
        self.assertEqual(handle_payment_event("mock", "e1", "R1", "success", 1), "amount_mismatch")
        self.order.refresh_from_db()
        self.assertTrue(self.order.needs_review)
        self.assertEqual(self.order.status, Order.PENDING)

    def test_webhook_needs_valid_signature(self):
        body = json.dumps({"event_id": "x1", "reference": "R1", "status": "success", "amount": self.payment.amount}).encode()
        bad = self.client.post("/payments/webhook/mock/", body, content_type="application/json", headers={"X-Signature": "nope"})
        self.assertEqual(bad.status_code, 400)
        sig = hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
        good = self.client.post("/payments/webhook/mock/", body, content_type="application/json", headers={"X-Signature": sig})
        self.assertEqual((good.status_code, good.json()["result"]), (200, "paid"))

    def test_paid_but_sold_out_meanwhile_is_flagged_for_a_human(self):
        from inventory.models import StockMovement
        from inventory.services import change_stock
        change_stock(self.v, -3, StockMovement.CORRECTION)
        self.assertEqual(handle_payment_event("mock", "e9", "R1", "success", self.payment.amount), "paid_needs_review")
        self.order.refresh_from_db()
        self.assertTrue(self.order.needs_review)


class Tracking(TestCase):
    def setUp(self):
        self.order = place(make_product().variants.get(size="41"))

    def test_correct_reference_and_phone_opens_the_order(self):
        r = self.client.post("/track/", {"reference": self.order.reference.lower(), "phone": "0772 123 456"})
        self.assertRedirects(r, f"/track/{self.order.tracking_token}/")

    def test_wrong_phone_and_unknown_reference_give_the_same_message(self):
        a = self.client.post("/track/", {"reference": self.order.reference, "phone": "0701 000 000"}).content
        b = self.client.post("/track/", {"reference": "SS-20200101-AAAAA", "phone": "0772 123 456"}).content
        self.assertIn(b"couldn&#x27;t find an order", a)
        self.assertEqual(a.count(b"find an order"), b.count(b"find an order"))

    def test_order_api_hides_personal_details(self):
        data = self.client.get(f"/api/orders/{self.order.tracking_token}/").json()
        text = json.dumps(data)
        self.assertNotIn("772123456", text)
        self.assertNotIn("Somewhere", text)
        self.assertEqual(self.client.get("/api/orders/not-a-real-token/").status_code, 404)


@override_settings(ALLOW_MOCK_PAYMENTS=True)
class BagAndCheckout(TestCase):
    def setUp(self):
        self.v = make_product().variants.get(size="41")

    def test_cannot_add_more_than_stock(self):
        self.client.post("/api/cart/items/?country=ug", {"variant_id": self.v.pk, "quantity": 3}, content_type="application/json")
        r = self.client.post("/api/cart/items/?country=ug", {"variant_id": self.v.pk, "quantity": 1}, content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_checkout_places_cash_order_with_deposit_payment_started(self):
        zone = make_zone("UG")
        self.client.post("/api/cart/items/?country=ug", {"variant_id": self.v.pk, "quantity": 1}, content_type="application/json")
        r = self.client.post("/ug/checkout/", {
            "customer_name": "Ann", "phone": "0772123456", "delivery_zone": zone.pk, "delivery_address": "Ntinda",
            "payment_method": "cash_on_delivery", "mobile_money_phone": "",
        })
        order = Order.objects.get()
        self.assertRedirects(r, f"/ug/pay/{order.tracking_token}/", fetch_redirect_response=False)
        self.assertEqual(order.payments.get().amount, 5000)  # the COD deposit


@override_settings(DEBUG=False, PAYMENT_PROVIDER="mock")
class NoMockInProduction(TestCase):
    def test_cod_has_no_deposit_when_no_real_payment_provider(self):
        order = place(make_product().variants.get(size="41"))
        self.assertEqual((order.deposit_amount, order.amount_due_now), (0, 0))


class ProfitAndCost(TestCase):
    """Cost is copied onto the order, profit = sales - cost, and staff never see cost."""

    def setUp(self):
        from catalog.models import ProductPrice

        self.uganda = Country.objects.get(code="UG")
        self.product = make_product(ug_price=120000, sizes=(("41", 5),))
        self.v41 = self.product.variants.get(size="41")
        self.pp = ProductPrice.objects.get(product=self.product, country=self.uganda)
        self.pp.cost = 80000
        self.pp.save()

    def test_cost_is_snapshotted_and_survives_price_changes(self):
        order = place(self.v41, 2)
        self.pp.cost = 999999
        self.pp.save()
        item = order.items.get()
        self.assertEqual((item.unit_price, item.unit_cost, item.line_profit), (120000, 80000, 80000))

    def test_report_numbers(self):
        from django.utils import timezone

        from core.models import Expense
        from dashboard.analytics import build_report

        confirm_order(place(self.v41, 2))
        Expense.objects.create(country=self.uganda, amount=30000, category="rent", date=timezone.localdate())
        report = build_report(self.uganda, 7)
        t = report["totals"]
        self.assertEqual((t["sales"], t["cost"], t["profit"], t["expenses"], t["net"]), (240000, 160000, 80000, 30000, 50000))
        self.assertEqual(report["stock"]["at_cost"], 3 * 80000)

    def test_pending_orders_do_not_count(self):
        from dashboard.analytics import build_report

        place(self.v41, 1)
        self.assertEqual(build_report(self.uganda, 7)["totals"]["sales"], 0)

    def test_price_helper(self):
        from catalog.admin import PriceForm

        base = {"country": self.uganda.pk, "cost": 80000}
        for extra, expected in (({"pricing": "amount", "profit_value": "40000"}, 120000),
                                ({"pricing": "percent", "profit_value": "50"}, 120000),
                                ({"pricing": "type", "price": 150000}, 150000)):
            form = PriceForm({**base, **extra})
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.cleaned_data["price"], expected)
        self.assertFalse(PriceForm({**base, "pricing": "type"}).is_valid())
        self.assertFalse(PriceForm({**base, "pricing": "amount"}).is_valid())

    def test_only_owner_sees_profit(self):
        from django.contrib.auth import get_user_model
        from django.core.management import call_command

        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        owner = User.objects.create_user("o", password="x", is_staff=True, is_superuser=True)
        staff = User.objects.create_user("s", password="x", is_staff=True)
        staff.groups.add(__import__("django.contrib.auth.models", fromlist=["Group"]).Group.objects.get(name="Staff"))
        for user, sees in ((owner, True), (staff, False)):
            self.client.force_login(user)
            html = self.client.get("/admin/").content.decode()
            self.assertEqual("gx-hero" in html, sees)


class TillReceiveReports(TestCase):
    """The shop till, undo, receive stock, reports and the assistant's limits."""

    def setUp(self):
        import json  # noqa: F401
        from django.contrib.auth import get_user_model
        from django.core.management import call_command

        from catalog.models import ProductPrice

        call_command("setup_roles", verbosity=0)
        self.uganda = Country.objects.get(code="UG")
        self.product = make_product(ug_price=120000, sizes=(("41", 5),))
        self.v41 = self.product.variants.get(size="41")
        pp = ProductPrice.objects.get(product=self.product, country=self.uganda)
        pp.cost = 80000
        pp.save()
        User = get_user_model()
        self.owner = User.objects.create_user("own", password="x", is_staff=True, is_superuser=True)
        self.assistant = User.objects.create_user("asst", password="x", is_staff=True)
        from django.contrib.auth.models import Group
        self.assistant.groups.add(Group.objects.get(name="Shop assistant"))

    def post_json(self, url, payload):
        import json
        return self.client.post(url, json.dumps(payload), content_type="application/json")

    def test_sell_with_bargained_price_then_undo(self):
        self.client.force_login(self.owner)
        r = self.post_json("/dashboard/sell/submit/", {"country": "UG", "payment_method": "cash",
                           "items": [{"variant": self.v41.pk, "qty": 2, "price": 100000}]})
        self.assertEqual(r.status_code, 200, r.content)
        self.v41.refresh_from_db()
        self.assertEqual(self.v41.stock, 3)
        order = Order.objects.get(reference=r.json()["reference"])
        self.assertEqual((order.total, order.source, order.needs_review), (200000, Order.WALK_IN, False))
        self.assertEqual(self.client.get(r.json()["receipt"]).status_code, 200)
        self.assertEqual(self.client.post(f"/dashboard/sell/{order.pk}/undo/").status_code, 302)
        self.v41.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual((self.v41.stock, order.status), (5, Order.CANCELLED))

    def test_selling_below_cost_is_flagged_and_too_many_is_refused(self):
        self.client.force_login(self.owner)
        r = self.post_json("/dashboard/sell/submit/", {"country": "UG", "payment_method": "cash",
                           "items": [{"variant": self.v41.pk, "qty": 1, "price": 50000}]})
        self.assertTrue(Order.objects.get(reference=r.json()["reference"]).needs_review)
        r = self.post_json("/dashboard/sell/submit/", {"country": "UG", "payment_method": "cash",
                           "items": [{"variant": self.v41.pk, "qty": 99, "price": 1}]})
        self.assertEqual(r.status_code, 400)

    def test_receive_stock_averages_the_cost(self):
        from catalog.models import ProductPrice

        self.client.force_login(self.owner)
        r = self.post_json("/dashboard/receive/submit/", {"product": self.product.pk, "country": "UG", "color": "",
                           "rows": [{"size": "41", "qty": 5}, {"size": "42", "qty": 0}], "cost": 100000})
        self.assertEqual(r.status_code, 200, r.content)
        self.v41.refresh_from_db()
        self.assertEqual(self.v41.stock, 10)
        # 5 pairs at 80,000 + 5 pairs at 100,000 = 90,000 on average
        self.assertEqual(ProductPrice.objects.get(product=self.product, country=self.uganda).cost, 90000)

    def test_reports_download(self):
        self.client.force_login(self.owner)
        for kind in ("summary", "sales", "stock", "expenses", "orders"):
            pdf = self.client.get(f"/dashboard/reports/{kind}.pdf?c=UG")
            self.assertEqual((pdf.status_code, pdf.content[:4]), (200, b"%PDF"), kind)
            csv_ = self.client.get(f"/dashboard/reports/{kind}.csv?c=UG")
            from core.models import SiteSettings
            self.assertIn(SiteSettings.load().shop_name, csv_.content.decode("utf-8-sig"))

    def test_assistant_can_sell_but_not_see_money_or_reports(self):
        self.client.force_login(self.assistant)
        self.assertEqual(self.client.get("/dashboard/sell/").status_code, 200)
        self.assertEqual(self.client.get("/dashboard/reports/").status_code, 404)
        self.assertEqual(self.client.get("/dashboard/reports/summary.pdf?c=UG").status_code, 404)
        self.assertEqual(self.client.get("/dashboard/receive/").status_code, 404)
        html = self.client.get("/dashboard/sell/").content.decode()
        self.assertNotIn("80000", html)  # cost price never reaches the assistant's browser
