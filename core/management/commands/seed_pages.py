from django.core.management.base import BaseCommand

from core.models import Page, SiteSettings


class Command(BaseCommand):
    help = "Create the starter About, Delivery, Returns, Privacy and Terms pages (never overwrites a page that exists)."

    def handle(self, *args, **options):
        site = SiteSettings.load()
        shop = site.shop_name or "Galilee Sneakers"
        phone = site.phone or ""
        email = site.email or ""
        contact = "\n".join(x for x in (f"WhatsApp / phone: {phone}" if phone else "", f"Email: {email}" if email else "") if x)

        pages = {
            "about": ("About us", f"""{shop} is a shoe shop in Kampala, Uganda. We sell stylish, comfortable sneakers and everyday shoes, in the shop and online.

We deliver in Uganda and Kenya. If you are not sure about a size or a style, message us and we will help you choose.

{contact}"""),
            "delivery": ("Delivery", f"""We deliver to the areas listed at checkout. The delivery fee for your area is shown before you place your order.

After you order, we confirm your order and agree the delivery time with you by phone or WhatsApp. Please keep your phone on so our rider can reach you.

You can pay cash when your order arrives. Please check your shoes at the door.

Questions about a delivery? Contact us:
{contact}"""),
            "returns": (f"Returns and size swaps", f"""Wrong size? Tell us within 7 days of receiving your order and we will help you swap it.

Shoes must be unworn, clean and in their original box. Please keep your receipt or order number.

To start a swap, contact us with your order number:
{contact}"""),
            "privacy": ("Privacy", f"""When you order from {shop} we collect your name, phone number, delivery address and, if you give it, your email. We use them only to prepare, deliver and follow up your order, and to answer your questions.

We do not sell your details. We share them only with the people who help us deliver your order, such as our riders.

To ask us to correct or delete your details, contact us:
{contact}"""),
            "terms": ("Terms", f"""By ordering from {shop} you agree to these terms.

Prices are shown in the currency of the country you shop in. We may correct a price that was shown by mistake, and we will tell you before we go ahead with your order.

Orders depend on stock. If a pair is sold out we will contact you and offer another size, a different pair or a refund of anything you have paid.

Delivery and returns are covered on the Delivery and Returns pages.

Questions about these terms? Contact us:
{contact}"""),
        }
        for slug, (title, body) in pages.items():
            page, created = Page.objects.get_or_create(slug=slug, defaults={"title": title, "body": body, "is_published": True})
            self.stdout.write(("Created  " if created else "Kept     ") + f"/p/{slug}/")
