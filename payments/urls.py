from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("webhook/<slug:provider>/", views.webhook, name="webhook"),
    path("mock/<str:reference>/<str:outcome>/", views.mock_outcome, name="mock_outcome"),
]
