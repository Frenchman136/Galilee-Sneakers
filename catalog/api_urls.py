from django.urls import path

from . import api

urlpatterns = [
    path("countries/", api.CountryListView.as_view(), name="api-countries"),
    path("categories/", api.CategoryListView.as_view(), name="api-categories"),
    path("brands/", api.BrandListView.as_view(), name="api-brands"),
    path("products/", api.ProductListView.as_view(), name="api-products"),
    path("products/<slug:slug>/", api.ProductDetailView.as_view(), name="api-product"),
    path("products/<slug:slug>/related/", api.RelatedProductsView.as_view(), name="api-related"),
    path("stock-alerts/", api.StockAlertView.as_view(), name="api-stock-alert"),
]
