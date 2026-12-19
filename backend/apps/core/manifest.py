"""
Manifeste d'un départ : passagers, places occupées par tronçon, montées et descentes par lieu.
Lecture seule, pour tout le personnel (guichet, contrôleur, admin) ; aucun montant (le financier reste à l'admin).
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AgencyProfile, Seat, Ticket, Trip
from .permissions import IsOperationsStaff
from .sales_rules import controller_seat_ids, ordinary_remaining
from .serializers import ticket_whatsapp_number

# Billets qui occupent une place : payés, émis, contrôlés, voyage terminé, ou réservés en attente de paiement.
ON_BOARD = (Ticket.Status.HELD, Ticket.Status.PAID, Ticket.Status.ISSUED, Ticket.Status.CHECKED, Ticket.Status.COMPLETED)
UPCOMING_DAYS = 14
# Voyages récents : retrouver un billet resté non contrôlé (demande d'un contrôleur, 19/12/2026).
PAST_DAYS = 14


def manifest_trips():
    """Départs non annulés des 14 jours passés, du jour et des 14 jours suivants."""
    today = timezone.localdate()
    return (
        Trip.objects.select_related("route__origin", "route__destination", "vehicle")
        .exclude(status=Trip.Status.CANCELLED)
        .filter(
            departure_at__date__gte=today - timedelta(days=PAST_DAYS),
            departure_at__date__lte=today + timedelta(days=UPCOMING_DAYS),
        )
        .order_by("departure_at")
    )


def build_manifest(trip):
    stops = list(trip.route.get_stops_sequence())
    index = {location.pk: position for position, location in enumerate(stops)}
    seats = list(trip.seats.all())
    reserved = controller_seat_ids(trip, seats)
    tickets = list(
        trip.tickets.filter(status__in=ON_BOARD)
        .filter(~Q(status=Ticket.Status.HELD) | Q(reservation_expires_at__gt=timezone.now()))
        .select_related("seat", "origin", "destination", "booking__sold_by", "booking__customer", "customer")
        # Numéro du manifeste = ordre de réservation : le premier client qui a réservé est le n° 1, quel que soit son siège.
        .order_by("created_at", "pk")
    )
    passengers, boarding, alighting = [], {}, {}
    legs = [0] * max(0, len(stops) - 1)
    for ticket in tickets:
        origin = ticket.origin or trip.route.origin
        destination = ticket.destination or trip.route.destination
        start, end = index.get(origin.pk, 0), index.get(destination.pk, len(stops) - 1)
        for leg in range(start, max(start, end)):
            if leg < len(legs):
                legs[leg] += 1
        up = (ticket.boarding_point_name or "").strip()
        down = (ticket.alighting_point_name or "").strip()
        boarding.setdefault((start, origin.name, up), 0)
        boarding[(start, origin.name, up)] += 1
        alighting.setdefault((end, destination.name, down), 0)
        alighting[(end, destination.name, down)] += 1
        seller = ticket.booking.sold_by if ticket.booking_id else None
        passengers.append({
            "order": len(passengers) + 1,
            "seat": ticket.seat.number if ticket.seat_id else "",
            "controller_seat": ticket.seat_id in reserved,
            "name": ticket.passenger_name,
            "phone": ticket.passenger_phone,
            "whatsapp_number": ticket_whatsapp_number(ticket),
            "reference": ticket.reference,
            "from": origin.name,
            "to": destination.name,
            "boarding": up,
            "alighting": down,
            "status": ticket.status,
            "status_display": ticket.get_status_display(),
            "paid": ticket.status != Ticket.Status.HELD,
            "channel": ticket.get_channel_display(),
            "sold_by": (seller.get_full_name() or seller.username) if seller else "",
        })
    capacity = trip.vehicle.capacity or len(seats)
    sellable = trip.vehicle.sellable_seats if trip.vehicle.sellable_seats is not None else len(seats) - len(reserved)
    return {
        "trip": {
            "id": trip.pk,
            "label": f"{trip.route.origin.name} → {trip.route.destination.name}",
            "departure_at": timezone.localtime(trip.departure_at).isoformat(),
            "status": trip.status,
            "status_display": trip.get_status_display(),
            "bus": trip.vehicle.name,
            # Vides tant qu'ils ne sont pas saisis dans /admin : la feuille imprimée laisse alors une ligne à remplir.
            "registration": (trip.vehicle.registration_number or "").strip(),
            "company": (AgencyProfile.current().legal_name or "").strip(),
        },
        "seats": {
            "capacity": capacity,
            "controller": len(reserved),
            "sellable": sellable,
            "occupied": len(tickets),
            "paid": sum(1 for row in passengers if row["paid"]),
            "held": sum(1 for row in passengers if not row["paid"]),
            "checked": sum(1 for row in passengers if row["status"] in (Ticket.Status.CHECKED, Ticket.Status.COMPLETED)),
            "free_sellable": ordinary_remaining(trip, seats),
            "free_controller": sum(1 for seat in seats if seat.pk in reserved and seat.status == Seat.Status.AVAILABLE),
        },
        # Places occupées entre deux arrêts : ce qui reste à vendre sur chaque tronçon.
        "legs": [
            {"from": stops[i].name, "to": stops[i + 1].name, "on_board": legs[i], "free": max(0, capacity - legs[i])}
            for i in range(len(legs))
        ],
        # Montées et descentes par ville et par lieu, dans l'ordre du bus.
        "boarding": [{"city": city, "point": point, "count": count} for (_, city, point), count in sorted(boarding.items())],
        "alighting": [{"city": city, "point": point, "count": count} for (_, city, point), count in sorted(alighting.items())],
        "passengers": passengers,
    }


class StaffManifestView(APIView):
    """GET sans paramètre : départs proposés ; « ?trip=<id> » : manifeste de ce départ."""

    permission_classes = [IsOperationsStaff]

    def get(self, request):
        trip_id = request.query_params.get("trip")
        if not trip_id:
            return Response([
                {"id": trip.pk, "label": f"{trip.route.origin.name} → {trip.route.destination.name}",
                 "departure_at": timezone.localtime(trip.departure_at).isoformat(), "status_display": trip.get_status_display()}
                for trip in manifest_trips()
            ])
        if not str(trip_id).isdigit():
            raise ValidationError({"trip": "Départ inconnu."})
        trip = manifest_trips().filter(pk=trip_id).first()
        if trip is None:
            raise ValidationError({"trip": "Départ inconnu ou trop éloigné : le manifeste couvre 14 jours avant et après aujourd'hui."})
        return Response(build_manifest(trip))
