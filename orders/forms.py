from django import forms

from core.models import MOBILE_MONEY_METHODS, DeliveryZone
from payments.providers import online_payments_available


class ZoneChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, z):
        fee = "Free" if not z.fee else f"{z.country.currency_code} {z.fee:,}"
        return f"{z.name} - {fee} - {z.estimated_days}"


class CheckoutForm(forms.Form):
    customer_name = forms.CharField(label="Full name", max_length=100)
    phone = forms.CharField(label="Phone number", max_length=20)
    email = forms.EmailField(label="Email (optional)", required=False)
    delivery_zone = ZoneChoiceField(label="Delivery area", queryset=DeliveryZone.objects.none(), empty_label=None, widget=forms.RadioSelect)
    delivery_address = forms.CharField(
        label="Address or landmark", required=False, widget=forms.Textarea(attrs={"rows": 2})
    )
    notes = forms.CharField(label="Note for the rider (optional)", required=False, widget=forms.Textarea(attrs={"rows": 2}))
    payment_method = forms.ChoiceField(label="Payment", widget=forms.RadioSelect, choices=[])
    mobile_money_phone = forms.CharField(label="Mobile Money number", required=False, max_length=20)

    def __init__(self, *args, country, **kwargs):
        super().__init__(*args, **kwargs)
        self.country = country
        self.fields["delivery_zone"].queryset = DeliveryZone.objects.filter(country=country, is_active=True).select_related("country")
        choices = country.payment_method_choices()
        if not online_payments_available():
            choices = [(k, v) for k, v in choices if k == "cash_on_delivery"]
        self.fields["payment_method"].choices = choices
        if choices:
            self.fields["payment_method"].initial = choices[0][0]

    def clean_phone(self):
        raw = self.cleaned_data["phone"]
        phone = self.country.normalize_phone(raw)
        if not phone:
            raise forms.ValidationError(
                f"Enter a valid {self.country.name} mobile number, for example "
                f"{'0772 123 456' if self.country.code == 'UG' else '0712 345 678'}."
            )
        return phone

    def clean(self):
        data = super().clean()
        zone, method = data.get("delivery_zone"), data.get("payment_method")
        if zone and zone.method != DeliveryZone.PICKUP and not (data.get("delivery_address") or "").strip():
            self.add_error("delivery_address", "Tell the rider where to find you.")
        needs_online = method in MOBILE_MONEY_METHODS or (
            method == "cash_on_delivery" and self.country.cod_deposit > 0 and online_payments_available()
        )
        if needs_online:
            raw = (data.get("mobile_money_phone") or "").strip() or data.get("phone") or ""
            mm = self.country.normalize_phone(raw)
            if not mm:
                self.add_error("mobile_money_phone", "Enter the Mobile Money number that will pay.")
            data["mobile_money_phone"] = mm
        return data
