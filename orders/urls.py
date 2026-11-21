from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("bag/", views.cart_page, name="cart"),
    path("checkout/", views.checkout, name="checkout"),
    path("pay/<str:token>/", views.pay, name="pay"),
    path("thanks/<str:token>/", views.thanks, name="thanks"),
]
