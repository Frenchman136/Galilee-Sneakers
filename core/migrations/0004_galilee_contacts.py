from django.db import migrations

OLD_NAMES = ("", "Sole & Stride")


def forward(apps, schema_editor):
    Country = apps.get_model("core", "Country")
    SiteSettings = apps.get_model("core", "SiteSettings")
    Country.objects.filter(whatsapp_number__in=["", "256000000000", "254000000000"]).update(whatsapp_number="256741408191")
    for s in SiteSettings.objects.all():
        if s.shop_name in OLD_NAMES:
            s.shop_name = "Galilee Sneakers"
        if not s.phone:
            s.phone = "+256 741 408191"
        if not s.email:
            s.email = "galileesneakers@gmail.com"
        s.save()


class Migration(migrations.Migration):
    dependencies = [("core", "0003_cost_expense_branding")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
