from django.urls import path

from . import pages, reports, views

app_name = "dashboard"

urlpatterns = [
    path("orders.csv", views.export_orders, name="orders_csv"),
    path("stock.csv", views.export_stock, name="stock_csv"),
    path("sell/", pages.sell, name="sell"),
    path("sell/submit/", pages.sell_submit, name="sell_submit"),
    path("sell/<int:pk>/undo/", pages.void_sale, name="void"),
    path("receipt/<int:pk>/", pages.receipt, name="receipt"),
    path("receive/", pages.receive, name="receive"),
    path("receive/submit/", pages.receive_submit, name="receive_submit"),
    path("reports/", reports.reports_page, name="reports"),
    path("reports/<slug:kind>.<str:fmt>", reports.download, name="report"),
]
