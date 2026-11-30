from django.urls import path
from . import views

urlpatterns = [
    path("availability", views.availability),
    path("open-play", views.open_play),
    path("holds", views.create_hold),
    path("holds/<uuid:hold_id>", views.hold_detail),
]