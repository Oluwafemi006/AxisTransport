"""
Clients passés par l'agence (décision d'Eddy, 18/12/2026) : tous les agents voient la liste et les numéros.
Un client = un numéro de téléphone, retrouvé dans les billets (passager) et les colis payés (expéditeur),
avec ou sans compte. Lecture seule : rien n'est créé ni modifié ici.
"""
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from . import parcel_payments
from .models import Parcel, Ticket
from .permissions import IsOperationsStaff

# Billets qui comptent : payés, quel que soit leur sort ensuite (jamais une place seulement tenue).
VISITED = [
    Ticket.Status.PAID,
    Ticket.Status.ISSUED,
    Ticket.Status.CHECKED,
    Ticket.Status.COMPLETED,
    Ticket.Status.CANCELLED,
    Ticket.Status.REFUNDED,
]
LIST_LIMIT = 200


def phone_key(value):
    """Chiffres seuls, sans l'indicatif 229 : « +229 01 97 02 26 06 » et « 0197022606 » sont le même client."""
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if digits.startswith("229") and len(digits) > 10:
        digits = digits[3:]
    return digits


def _tickets():
    return Ticket.objects.filter(status__in=VISITED).exclude(passenger_phone="")


def _parcels():
    return parcel_payments.only_paid(Parcel.objects.exclude(sender_phone=""))


def directory():
    """Un enregistrement par numéro : dernier nom connu, téléphone tel que saisi, compteurs, dernier passage."""
    clients = {}

    def add(phone, name, moment, kind):
        key = phone_key(phone)
        if len(key) < 6:
            return
        entry = clients.setdefault(key, {"phone": key, "name": "", "tickets": 0, "parcels": 0, "last_visit": None})
        entry[kind] += 1
        if entry["last_visit"] is None or moment > entry["last_visit"]:
            entry["last_visit"] = moment
            entry["name"] = (name or "").strip() or entry["name"]
        elif not entry["name"]:
            entry["name"] = (name or "").strip()

    for phone, name, moment in _tickets().values_list("passenger_phone", "passenger_name", "created_at"):
        add(phone, name, moment, "tickets")
    for phone, name, moment in _parcels().values_list("sender_phone", "sender_name", "created_at"):
        add(phone, name, moment, "parcels")
    return sorted(clients.values(), key=lambda entry: entry["last_visit"], reverse=True)


def search(query):
    text = (query or "").strip().lower()
    digits = phone_key(text)
    rows = directory()
    if text:
        rows = [row for row in rows if text in row["name"].lower() or (len(digits) >= 2 and digits in row["phone"])]
    return rows


class StaffClientViewSet(viewsets.ViewSet):
    """/staff/clients/?q=… : liste ; /staff/clients/<numéro>/ : fiche et historique."""

    permission_classes = [IsOperationsStaff]

    def list(self, request):
        rows = search(request.query_params.get("q"))
        return Response({"count": len(rows), "results": rows[:LIST_LIMIT]})

    def retrieve(self, request, pk=None):
        key = phone_key(pk)
        tickets = [t for t in _tickets().select_related("trip__route__origin", "trip__route__destination", "seat").order_by("-created_at") if phone_key(t.passenger_phone) == key]
        parcels = [p for p in _parcels().select_related("origin", "destination").order_by("-created_at") if phone_key(p.sender_phone) == key]
        if len(key) < 6 or not (tickets or parcels):
            raise NotFound("Aucun client avec ce numéro.")
        name = (tickets[0].passenger_name if tickets else "") or (parcels[0].sender_name if parcels else "")
        return Response(
            {
                "phone": key,
                "name": name,
                "tickets": [
                    {
                        "id": t.pk,
                        "reference": t.reference,
                        "passenger_name": t.passenger_name,
                        "route": str(t.trip.route) if t.trip_id else "",
                        "departure_at": t.trip.departure_at if t.trip_id else None,
                        "seat": t.seat.number if t.seat_id else "",
                        "amount": int(t.amount),
                        "status": t.status,
                        "status_display": t.get_status_display(),
                        "created_at": t.created_at,
                    }
                    for t in tickets
                ],
                "parcels": [
                    {
                        "id": p.pk,
                        "tracking_number": p.tracking_number,
                        "recipient_name": p.recipient_name,
                        "route": f"{p.origin} → {p.destination}",
                        "status": p.status,
                        "status_display": p.get_status_display(),
                        "created_at": p.created_at,
                    }
                    for p in parcels
                ],
            }
        )
