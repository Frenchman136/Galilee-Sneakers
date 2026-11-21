from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

STAFF_APPS = {"orders": None, "inventory": ["view", "add"], "catalog": ["view", "add", "change"]}


class Command(BaseCommand):
    help = "Creates the Owner and Staff groups. Owner = everything. Staff = orders, stock and products, no deletes or settings."

    def handle(self, *args, **options):
        owner, _ = Group.objects.get_or_create(name="Owner")
        owner.permissions.set(Permission.objects.all())
        staff, _ = Group.objects.get_or_create(name="Staff")
        perms = []
        for app, actions in STAFF_APPS.items():
            qs = Permission.objects.filter(content_type__app_label=app)
            if actions:
                qs = qs.filter(codename__regex=r"^(" + "|".join(actions) + ")_")
            else:
                qs = qs.filter(codename__regex=r"^(view|change)_")
            perms += list(qs)
        staff.permissions.set(perms)
        assistant, _ = Group.objects.get_or_create(name="Shop assistant")
        assistant.permissions.set(Permission.objects.filter(codename__in=["view_order", "view_product", "view_variant"]))
        self.stdout.write(self.style.SUCCESS(
            "Groups ready: Owner (everything), Staff (orders, stock, products), Shop assistant (sell in shop, look things up, no money figures)."))
