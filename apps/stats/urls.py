from django.urls import path

from . import views

urlpatterns = [
    path("overview/", views.OverviewView.as_view(), name="stats-overview"),
    path("trends/", views.TrendsView.as_view(), name="stats-trends"),
    path("hotspots/", views.HotspotsView.as_view(), name="stats-hotspots"),
]
