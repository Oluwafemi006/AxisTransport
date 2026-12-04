"""Montées en cours de ligne à confirmer par l'agence, places réservées d'un départ et contact d'urgence."""
from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from .models import Booking, EmergencyContactChange, Ticket, Trip, User
from .permissions import IsOperationsStaff
from .sales_rules import SaleRefused, check_emergency_contact

LIVE = [Ticket.Status.PAID, Ticket.Status.ISSUED, Ticket.Status.CHECKED]


class StaffBoardingViewSet(viewsets.GenericViewSet):
    permission_classes = [IsOperationsStaff]
    queryset = Booking.objects.select_related("trip__route__origin", "trip__route__destination", "origin", "destination")

    def _agency_only(self):
        if self.request.user.role not in {User.Role.COUNTER, User.Role.ADMIN}:
            raise PermissionDenied("Réservé au guichet et à l'administrateur.")

    def list(self, request):
        """Réservations payées du lendemain (heure du Bénin) dont la montée n'est pas au départ du bus, par ville."""
        self._agency_only()
        day = timezone.localdate() + timedelta(days=1)
        bookings = (
            self.get_queryset().filter(trip__departure_at__date=day, status=Booking.Status.CONFIRMED)
            .exclude(trip__status=Trip.Status.CANCELLED).prefetch_related("tickets").order_by("trip__departure_at", "pk")
        )
        cities = {}
        for booking in bookings:
            place, route = booking.boarding_location, booking.trip.route
            tickets = [t for t in booking.tickets.all() if t.status in LIVE and t.trip_id == booking.trip_id]
            if booking.boards_en_route:
                place = booking.boarding_point.location
            if place.pk == route.origin_id or not tickets:
                continue
            cities.setdefault(booking.boarding_point_name if booking.boards_en_route else place.name, []).append({
                "booking": booking.pk,
                "reference": booking.reference,
                "names": [t.passenger_name for t in tickets],
                "phone": booking.contact_phone or next((t.passenger_phone for t in tickets if t.passenger_phone), ""),
                "departure_at": timezone.localtime(booking.trip.departure_at),
                "direction": f"{route.origin.name} → {route.destination.name}",
                "destination": booking.alighting_location.name,
                "contacted": booking.boarding_contacted_at is not None,
                "emergency_contact": booking.emergency_contact,
            })
        return Response({"date": day, "cities": [{"city": name, "bookings": rows} for name, rows in sorted(cities.items())]})

    @action(detail=False, methods=["get"])
    def trip(self, request):
        """Places réservées d'un départ ; le contrôleur ne voit que les départs du jour."""
        pk = str(request.query_params.get("trip") or "")
        trip = Trip.objects.select_related("route").filter(pk=pk).first() if pk.isdigit() else None
        if trip is None:
            raise ValidationError({"trip": "Ce départ n'est pas disponible pour cet agent."})
        if request.user.role == User.Role.CONTROLLER and timezone.localdate(trip.departure_at) != timezone.localdate():
            # L'application interroge chaque départ en vente (tous les départs à venir depuis le 03/12/2026) :
            # un départ d'un autre jour rend une liste vide, et non une erreur qui bloquait tout l'écran.
            return Response({"seats": []})
        tickets = trip.tickets.filter(status__in=LIVE).select_related("seat", "origin", "destination", "booking")
        rows = []
        for ticket in tickets:
            origin = ticket.boarding_point.location if ticket.boards_en_route else ticket.origin or trip.route.origin
            if origin.pk == trip.route.origin_id:
                continue
            booking = ticket.booking
            rows.append({
                "ticket": ticket.pk, "booking": ticket.booking_id,
                "emergency_contact": booking.emergency_contact if booking else ticket.emergency_contact, "seat": ticket.seat.number, "name": ticket.passenger_name, "city": ticket.boarding_point_name if ticket.boards_en_route else origin.name,
                "phone": ticket.passenger_phone or (booking.contact_phone if booking else ""),
                "checked": ticket.status == Ticket.Status.CHECKED,
            })
        return Response({"seats": sorted(rows, key=lambda row: (row["city"], row["seat"]))})

    @action(detail=True, methods=["post"])
    def contacted(self, request, pk=None):
        self._agency_only()
        booking = get_object_or_404(Booking, pk=pk)
        done = request.data.get("contacted")
        if not isinstance(done, bool):
            raise ValidationError({"contacted": "Indiquez oui ou non."})
        booking.boarding_contacted_at = timezone.now() if done else None
        booking.boarding_contacted_by = request.user if done else None
        booking.save(update_fields=["boarding_contacted_at", "boarding_contacted_by", "updated_at"])
        return Response({"contacted": done})

    @action(detail=True, methods=["post"], url_path="emergency-contact")
    def emergency_contact(self, request, pk=None):
        with transaction.atomic():
            booking = get_object_or_404(Booking.objects.select_for_update(), pk=pk)
            if request.user.role == User.Role.CONTROLLER and timezone.localdate(booking.trip.departure_at) != timezone.localdate():
                raise PermissionDenied("Le contrôleur modifie seulement les réservations du jour.")
            try:
                value = check_emergency_contact(request.data.get("emergency_contact"), request, staff=True)
            except (SaleRefused, DjangoValidationError) as exc:
                raise exc.api_error()
            if value != booking.emergency_contact:
                booking.emergency_contact = value
                booking.save(update_fields=["emergency_contact", "updated_at"])
                EmergencyContactChange.objects.create(booking=booking, changed_by=request.user)
        return Response({"emergency_contact": booking.emergency_contact})
