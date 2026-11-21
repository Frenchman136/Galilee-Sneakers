from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("", views.home, name="home"),
    path("shop/", views.shop, name="shop"),
    path("shop/<slug:category>/", views.shop, name="category"),
    path("search/", views.search, name="search"),
    path("product/<slug:slug>/", views.product_detail, name="product"),
]
