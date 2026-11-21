from django.db import migrations


def create_countries(apps, schema_editor):
    Country = apps.get_model("core", "Country")
    rows = [
        dict(code="UG", name="Uganda", currency_code="UGX", phone_prefix="+256", mobile_prefixes="7,3",
             payment_methods="mtn_momo,airtel_money,cash_on_delivery", whatsapp_number="256000000000",
             cod_deposit=5000, free_delivery_threshold=400000, position=1),
        dict(code="KE", name="Kenya", currency_code="KES", phone_prefix="+254", mobile_prefixes="1,7",
             payment_methods="mpesa,airtel_money,cash_on_delivery", whatsapp_number="254000000000",
             cod_deposit=200, free_delivery_threshold=15000, position=2),
    ]
    for row in rows:
        Country.objects.get_or_create(code=row["code"], defaults=row)


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [migrations.RunPython(create_countries, migrations.RunPython.noop)]
