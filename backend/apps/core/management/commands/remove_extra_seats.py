"""
Retire des départs à venir les sièges qui n'existent plus dans le plan du car (ex. car passé de 45 à 43 places).

Les sièges d'un départ sont créés une fois, à la création du départ : changer ensuite la capacité du car ne les
retire pas. Sans --apply : liste seulement. Avec --apply : supprime le siège s'il est libre et n'a jamais porté de
billet ni de report ; sinon il est gardé et signalé (à traiter à la main dans /admin).
"""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.core.models import Seat, Trip


class Command(BaseCommand):
    help = "Retire les sièges absents du plan du car sur les départs à venir (sans --apply : liste seulement)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Supprimer réellement les sièges libres en trop.")

    def handle(self, *args, apply=False, **options):
        trips = (
            Trip.objects.select_related("vehicle", "route__origin", "route__destination")
            .exclude(status__in=[Trip.Status.CANCELLED, Trip.Status.COMPLETED])
            .filter(departure_at__date__gte=timezone.localdate())
            .order_by("departure_at")
        )
        removed = kept = 0
        with transaction.atomic():
            for trip in trips:
                labels = set(trip.vehicle.seat_labels)
                if not labels:
                    continue
                for seat in Seat.objects.select_for_update().filter(trip=trip).exclude(number__in=labels).order_by("number"):
                    label = f"{timezone.localtime(trip.departure_at):%d/%m/%Y %H:%M} {trip.route.origin.name} → {trip.route.destination.name} : siège {seat.number}"
                    used = seat.status != Seat.Status.AVAILABLE or seat.tickets.exists() or seat.reports.exists()
                    if used:
                        kept += 1
                        self.stdout.write(f"GARDÉ (déjà utilisé, à traiter à la main) · {label}")
                        continue
                    removed += 1
                    self.stdout.write(f"{'RETIRÉ' if apply else 'À RETIRER'} · {label}")
                    if apply:
                        seat.delete()
        verb = "retiré(s)" if apply else "à retirer (relancer avec --apply)"
        self.stdout.write(f"{removed} siège(s) {verb} ; {kept} gardé(s) car déjà utilisé(s).")
