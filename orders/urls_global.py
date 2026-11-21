from django.urls import path

from . import views

app_name = "tracking"

urlpatterns = [
    path("track/", views.track_lookup, name="lookup"),
    path("track/<str:token>/", views.track_detail, name="detail"),
]
