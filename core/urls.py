from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("p/<slug:slug>/", views.page_detail, name="page"),
]
