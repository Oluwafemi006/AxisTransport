from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    BoardingPointViewSet,
    BookingViewSet,
    DashboardReportView,
    DashboardView,
    FareRuleViewSet,
    FeatureFlagViewSet,
    LocationViewSet,
    MeView,
    StaffPhotoView,
    RegisterView,
    ParcelViewSet,
    PaymentIncidentViewSet,
    SegmentFareChangeViewSet,
    ManualTicketChangeViewSet,
    AgencyProfileView,
    LineView,
    BusPositionView,
    AgencySettingChangeViewSet,
    TaxViewSet,
    SegmentFareViewSet,
    PaymentMethodViewSet,
    RentalBookingViewSet,
    RentalZoneViewSet,
    CashHandoverViewSet,
    RouteViewSet,
    SeatViewSet,
    SystemSettingViewSet,
    TicketViewSet,
    TransactionViewSet,
    TripViewSet,
    StaffInvitationViewSet,
    UserViewSet,
    VehicleViewSet,
    WeeklyScheduleViewSet,
    health,
)


router = DefaultRouter()
router.register("locations", LocationViewSet)
router.register("boarding-points", BoardingPointViewSet)
router.register("routes", RouteViewSet)
router.register("vehicles", VehicleViewSet)
router.register("trips", TripViewSet)
router.register("weekly-schedules", WeeklyScheduleViewSet)
router.register("seats", SeatViewSet)
router.register("fare-rules", FareRuleViewSet)
router.register("feature-flags", FeatureFlagViewSet)
router.register("settings", SystemSettingViewSet)
router.register("users", UserViewSet)
router.register("staff-invitations", StaffInvitationViewSet, basename="staff-invitation")
router.register("tickets", TicketViewSet)
router.register("bookings", BookingViewSet)
router.register("parcels", ParcelViewSet)
router.register("rentals", RentalBookingViewSet)
router.register("rental-zones", RentalZoneViewSet)
router.register("cash-handovers", CashHandoverViewSet, basename="cash-handover")
router.register("payment-methods", PaymentMethodViewSet)
router.register("payment-incidents", PaymentIncidentViewSet)
router.register("segment-fares", SegmentFareViewSet)
router.register("segment-fare-changes", SegmentFareChangeViewSet)
router.register("ticket-manual-changes", ManualTicketChangeViewSet, basename="ticket-manual-change")
router.register("taxes", TaxViewSet)
router.register("agency-changes", AgencySettingChangeViewSet)
router.register("transactions", TransactionViewSet)

urlpatterns = [
    path("health/", health),
    path("auth/me/", MeView.as_view()),
    path("auth/me/photo/", StaffPhotoView.as_view()),
    path("auth/register/", RegisterView.as_view()),
    path("dashboard/", DashboardView.as_view()),
    path("dashboard/report/", DashboardReportView.as_view()),
    path("agency-profile/", AgencyProfileView.as_view()),
    path("line/", LineView.as_view()),
    path("bus-positions/", BusPositionView.as_view()),
    path("", include(router.urls)),
]
