from datetime import datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.core.models import FareRule, LineStop, Location, PaymentMethod, Route, SegmentFare, SystemSetting, Trip, User, Vehicle
from apps.core.services import generate_trip_seats


def build_operational_context(*, trip_date=None):
    origin = Location.objects.create(name="Ville départ")
    destination = Location.objects.create(name="Ville arrivée")
    route = Route.objects.create(origin=origin, destination=destination)
    vehicle = Vehicle.objects.create(category=Vehicle.Category.BUS, name="Bus test", capacity=4)
    trip_date = trip_date or timezone.localdate()
    # 23 h 59 : un départ « du jour » (scan du contrôleur) qui n'est pas encore parti quand les tests tournent,
    # car un départ déjà parti n'est plus réservable.
    departure = timezone.make_aware(datetime.combine(trip_date, time(hour=23, minute=59)))
    trip = Trip.objects.create(route=route, vehicle=vehicle, departure_at=departure)
    generate_trip_seats(trip)
    # Prix du billet : grille par tronçon (trajet complet). La règle du parcours, gardée, ne fixe plus le prix.
    segment_fare = SegmentFare.objects.create(
        start=LineStop.objects.create(location=origin, position=1),
        end=LineStop.objects.create(location=destination, position=2),
        amount=1000,
    )
    FareRule.objects.create(
        route=route,
        name="Tarif test configuré",
        rule_type=FareRule.RuleType.STANDARD,
        amount=Decimal("1000.00"),
    )
    SystemSetting.objects.create(key="ticket_hold_minutes", value=10)
    payment_method = PaymentMethod.objects.create(code="test", label="Paiement test", active=True)
    client = User.objects.create_user(username="client", password="secret", role=User.Role.CLIENT)
    controller = User.objects.create_user(username="controller", password="secret", role=User.Role.CONTROLLER)
    admin = User.objects.create_user(username="admin", password="secret", role=User.Role.ADMIN)
    return {
        "origin": origin,
        "destination": destination,
        "route": route,
        "vehicle": vehicle,
        "trip": trip,
        "payment_method": payment_method,
        "segment_fare": segment_fare,
        "client": client,
        "controller": controller,
        "admin": admin,
    }



def rental_identity():
    """Champs obligatoires d'une nouvelle demande de location (valeurs fictives, zone créée à la volée)."""
    from apps.core.models import RentalZone

    zone, _ = RentalZone.objects.get_or_create(name="Zone TEST")
    return {"renter_full_name": "Locataire TEST", "cip_number": "CIP-TEST", "licence_number": "PERMIS-TEST", "zone": zone.pk}


def pay_parcel_for_test(parcel, amount=2000):
    """Colis payé (transaction réussie) : sans paiement, il n'a ni numéro visible ni étape suivante."""
    from apps.core.models import Transaction

    method, _ = PaymentMethod.objects.get_or_create(code="especes-test", defaults={"label": "Espèces TEST", "active": True})
    Transaction.objects.create(
        payment_method=method, amount=parcel.amount or amount, currency="XOF", parcel=parcel, status=Transaction.Status.SUCCEEDED
    )
    return parcel
