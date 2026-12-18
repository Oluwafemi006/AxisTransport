"""
Router dédié à la surface /api/v1/staff/.
Réservé aux employés d'AXIS (Contrôleurs, Guichet, Admin).
"""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .report_views import StaffReportViewSet
from .boardings import StaffBoardingViewSet
from .clients import StaffClientViewSet
from .views import StaffSaleViewSet, StaffTicketViewSet
from .manifest import StaffManifestView

staff_router = DefaultRouter()
staff_router.register("tickets", StaffTicketViewSet, basename="staff-ticket")
staff_router.register("reports", StaffReportViewSet, basename="staff-report")
staff_router.register("boardings", StaffBoardingViewSet, basename="staff-boarding")
staff_router.register("sales", StaffSaleViewSet, basename="staff-sale")
staff_router.register("clients", StaffClientViewSet, basename="staff-client")

staff_urlpatterns = [
    path("manifest/", StaffManifestView.as_view(), name="staff-manifest"),
    path("", include(staff_router.urls)),
]
