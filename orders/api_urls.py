from django.urls import path

from . import api

urlpatterns = [
    path("cart/", api.cart_get, name="api-cart"),
    path("cart/items/", api.cart_add, name="api-cart-add"),
    path("cart/items/<int:item_id>/", api.cart_item, name="api-cart-item"),
    path("orders/<str:token>/", api.order_status, name="api-order"),
]
