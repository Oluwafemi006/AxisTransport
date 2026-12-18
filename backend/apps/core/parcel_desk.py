"""Guichet : retrouver un colis et noter son chargement, son arrivée ou sa remise (toutes les villes)."""
import re
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Func, Q, Value
from django.utils import timezone

from . import parcel_payments
from .models import Parcel, Trip
from .phone import normalize_benin_phone
from .services import transition_parcel

RESULT_LIMIT = 20
# Départs proposés au chargement : un car parti la veille peut être noté en retard, pas au-delà.
TRIPS_BEFORE = timedelta(hours=24)
TRIPS_LIMIT = 10

Status = Parcel.Status
WAITING = (Status.REGISTERED, Status.DEPOSITED, Status.ACCEPTED, Status.ASSIGNED)
ON_ROAD = (Status.LOADED, Status.IN_TRANSIT)
AT_DESTINATION = (Status.ARRIVED, Status.READY_FOR_PICKUP)
# Un bouton franchit plusieurs étapes du cycle : le cycle lui-même (PARCEL_TRANSITIONS) reste inchangé.
CYCLE = (*WAITING, *ON_ROAD, *AT_DESTINATION, Status.PICKED_UP)
GOALS = {
    "load": (WAITING, Status.LOADED),
    "arrive": (ON_ROAD, Status.ARRIVED),
    "deliver": (AT_DESTINATION, Status.PICKED_UP),
}


def search(query):
    """Colis d'un code, d'un téléphone (6 chiffres au moins) ou d'un nom (3 lettres) ; None si la requête ne convient pas."""
    base = Parcel.objects.select_related("origin", "destination", "trip__route__origin", "trip__route__destination", "trip__vehicle")
    if re.fullmatch(r"(?i)AX-COL-[A-Z0-9]+", query):
        return list(base.filter(tracking_number__iexact=query)[:1])
    compact = re.sub(r"[\s.()\-]", "", query)
    if re.fullmatch(r"\+?\d+", compact):
        phone = normalize_benin_phone(query)
        digits = phone[4:] if phone else compact.lstrip("+")
        if len(digits) < 6:
            return None

        def only_digits(name):
            return Func(F(name), Value(r"\D"), Value(""), Value("g"), function="regexp_replace")

        rows = base.annotate(sender_digits=only_digits("sender_phone"), recipient_digits=only_digits("recipient_phone")).filter(
            Q(sender_digits__endswith=digits) | Q(recipient_digits__endswith=digits)
        )
    else:
        words = query.split()
        if len(re.sub(r"[\W\d_]", "", query)) < 3:
            return None
        sender, recipient = Q(), Q()
        for word in words:
            sender &= Q(sender_name__icontains=word)
            recipient &= Q(recipient_name__icontains=word)
        rows = base.filter(sender | recipient)
    return list(rows.order_by("-created_at")[:RESULT_LIMIT])


def loading_trips(parcel):
    """Départs non annulés, récents ou à venir, qui passent par la ville de départ puis par celle d'arrivée."""
    trips, sequences = [], {}
    rows = Trip.objects.filter(departure_at__gte=timezone.now() - TRIPS_BEFORE).exclude(status=Trip.Status.CANCELLED)
    for trip in rows.select_related("route__origin", "route__destination", "vehicle").order_by("departure_at"):
        if trip.route_id not in sequences:
            sequences[trip.route_id] = [place.pk for place in trip.route.get_stops_sequence()]
        ids = sequences[trip.route_id]
        if parcel.origin_id in ids and parcel.destination_id in ids and ids.index(parcel.origin_id) < ids.index(parcel.destination_id):
            trips.append(trip)
            if len(trips) == TRIPS_LIMIT:
                break
    return trips


def state(parcel):
    """Réponse à « le colis est-il arrivé ? », en clair."""
    if parcel.status in WAITING:
        return "waiting", "En attente"
    if parcel.status in ON_ROAD:
        if parcel.trip and parcel.trip.departure_at > timezone.now():
            return "loaded", "Chargé, car pas encore parti"
        return "road", "En route"
    if parcel.status in AT_DESTINATION:
        return "arrived", "Arrivé"
    if parcel.status == Status.PICKED_UP:
        return "delivered", "Retiré"
    return "cancelled", "Annulé"


def _action(parcel):
    return next((name for name, (sources, _) in GOALS.items() if parcel.status in sources), None)


def _trip_row(trip):
    return {
        "id": trip.pk,
        "departure_at": timezone.localtime(trip.departure_at).isoformat(),
        "label": f"{trip.route.origin.name} → {trip.route.destination.name}",
        "bus": trip.vehicle.name,
    }


def describe(parcel):
    key, label = state(parcel)
    action = _action(parcel)
    return {
        "id": parcel.pk,
        "tracking_number": parcel_payments.visible_number(parcel),
        "origin": parcel.origin.name,
        "destination": parcel.destination.name,
        "kind": parcel.kind,
        "kind_display": parcel.get_kind_display(),
        "sender_name": parcel.sender_name,
        "sender_phone": parcel.sender_phone,
        "recipient_name": parcel.recipient_name,
        "recipient_phone": parcel.recipient_phone,
        "description": parcel.description,
        "amount": int(parcel.amount) if parcel.amount is not None else None,
        "paid": parcel.transactions.filter(status="SUCCEEDED").exists(),
        "state": key,
        "state_label": label,
        "trip": _trip_row(parcel.trip) if parcel.trip else None,
        "action": action,
        "trips": [_trip_row(trip) for trip in loading_trips(parcel)] if action == "load" else [],
        # Les changements de prix (même étape avant et après) ne sont pas des étapes du colis.
        "history": [
            {
                "label": row.get_to_status_display(),
                "at": timezone.localtime(row.changed_at).isoformat(),
                "by": (row.changed_by.get_full_name() or row.changed_by.username) if row.changed_by else "",
            }
            for row in parcel.status_history.select_related("changed_by") if row.from_status != row.to_status
        ],
    }


@transaction.atomic
def advance(parcel, goal, *, actor, trip_id=None, identity=""):
    """Franchit les étapes jusqu'au but demandé ; chacune est inscrite à l'historique. Tout ou rien."""
    if goal not in GOALS:
        raise ValidationError("Action inconnue.")
    locked = Parcel.objects.select_for_update(of=("self",)).get(pk=parcel.pk)
    parcel_payments.require_paid(locked)
    sources, target = GOALS[goal]
    if locked.status not in sources:
        raise ValidationError(f"Ce colis est déjà à l'étape « {locked.get_status_display()} ». Relancez la recherche.")
    if goal == "load":
        wanted = str(trip_id or locked.trip_id or "")
        trip = next((row for row in loading_trips(locked) if str(row.pk) == wanted), None)
        if trip is None:
            raise ValidationError("Choisissez un départ qui dessert ce colis.")
        if locked.trip_id != trip.pk:
            locked.trip = trip
            locked.save(update_fields=["trip", "updated_at"])
    if goal == "arrive" and locked.trip and locked.trip.departure_at > timezone.now():
        raise ValidationError("Le car de ce colis n'est pas encore parti : il ne peut pas être arrivé.")
    if goal == "deliver":
        identity = str(identity or "").strip()
        if not identity:
            raise ValidationError("Saisissez la pièce d'identité ou le code de retrait.")
        if len(identity) > 255:
            raise ValidationError("Pièce d'identité : 255 caractères au plus.")
        locked.pickup_recipient_identity = identity
        locked.save(update_fields=["pickup_recipient_identity", "updated_at"])
    for step in CYCLE[CYCLE.index(locked.status) + 1 : CYCLE.index(target) + 1]:
        locked = transition_parcel(locked, step, actor=actor, note="" if step == target else "Étape franchie avec la suivante, au guichet")
    return locked
