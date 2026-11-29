"""Nettoyage des données de test avant l'ouverture. Simulation par défaut : rien n'est supprimé sans
--supprimer, --sauvegarde-faite et la phrase de confirmation saisie au clavier."""
import json
import logging
from datetime import datetime

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core import models as m

logger = logging.getLogger("apps.core.purge")
PHRASE = "SUPPRIMER LES DONNEES DE TEST"


def test_clients(names):
    """Jamais un compte du personnel, même nommé par erreur ; sans liste, aucun client."""
    return m.User.objects.filter(username__in=list(names), role=m.User.Role.CLIENT, is_staff=False, is_superuser=False)


def plan(clients=(), times=()):
    """(libellé, requête) dans l'ordre imposé par les clés protégées."""
    wanted = Q(pk__in=[])
    for moment in times:
        wanted |= Q(departure_at__hour=moment.hour, departure_at__minute=moment.minute)
    trips = m.Trip.objects.filter(wanted)
    return [
        ("Incidents de paiement", m.PaymentIncident.objects.all()),
        ("Tentatives de paiement", m.PaymentAttempt.objects.all()),
        ("Transactions", m.Transaction.objects.all()),
        ("Reçus de paiement", m.PaymentReceipt.objects.all()),
        ("Corrections de caisse", m.CashHandover.objects.filter(corrects__isnull=False)),
        ("Remises de caisse", m.CashHandover.objects.filter(corrects__isnull=True)),
        ("Notifications", m.ClientNotification.objects.all()),
        ("Reports de voyage", m.TicketReport.objects.all()),
        ("Contrôles de billets", m.TicketControl.objects.all()),
        ("Historique des billets", m.TicketStatusHistory.objects.all()),
        ("Billets", m.Ticket.objects.all()),
        ("Passagers", m.Passenger.objects.all()),
        ("Acceptations des conditions de vente", m.SaleTermsAcceptance.objects.all()),
        ("Journal des contacts d'urgence", m.EmergencyContactChange.objects.all()),
        ("Réservations", m.Booking.objects.all()),
        ("Photos de colis (en base ; les images restent chez l'hébergeur de photos)", m.ParcelPhoto.objects.all()),
        ("Historique des colis", m.ParcelStatusHistory.objects.all()),
        ("Colis", m.Parcel.objects.all()),
        ("Journal des locations", m.RentalChange.objects.all()),
        ("Locations", m.RentalBooking.objects.all()),
        ("Arrivées des départs de test", m.TripStopArrival.objects.filter(trip__in=trips)),
        ("Sièges des départs de test", m.Seat.objects.filter(trip__in=trips)),
        ("Départs de test", trips),
        ("Clients de test", test_clients(clients)),
    ]


def undecided():
    test_name = Q(name__icontains="démo") | Q(name__icontains="test")
    return [
        ("Clients (seuls ceux de --clients sont supprimés)", m.User.objects.filter(role=m.User.Role.CLIENT).count()),
        ("Départs dont l'heure n'est pas 07:00 (seules les --heures sont supprimées)",
         m.Trip.objects.exclude(departure_at__hour=7, departure_at__minute=0).count()),
        ("Départs passés", m.Trip.objects.filter(departure_at__lt=timezone.now()).count()),
        ("Invitations du personnel", m.StaffInvitation.objects.count()),
        ("Journal des comptes", m.AccountChange.objects.count()),
        ("Journal des tarifs", m.SegmentFareChange.objects.count()),
        ("Journal de la ligne", m.LineChange.objects.count()),
        ("Journal de l'agence", m.AgencySettingChange.objects.count()),
        ("Véhicules nommés DÉMO/TEST", m.Vehicle.objects.filter(test_name).count()),
        ("Villes nommées DÉMO/TEST", m.Location.objects.filter(test_name).count()),
        ("Points nommés DÉMO/TEST", m.BoardingPoint.objects.filter(test_name).count()),
    ]


class Command(BaseCommand):
    help = "Compte (par défaut) ou supprime les données de test : ventes, colis, locations, caisse, départs et clients nommés."

    def add_arguments(self, parser):
        parser.add_argument("--supprimer", action="store_true", help="Suppression réelle (sinon simulation).")
        parser.add_argument("--sauvegarde-faite", action="store_true", help="Confirme que la sauvegarde de la base est faite.")
        parser.add_argument("--clients", default="", help="Identifiants des clients de test, séparés par des virgules.")
        parser.add_argument("--heures", default="", help="Heures des départs de test (heure du Bénin) : 06:55,12:30")

    def handle(self, *args, **options):
        clients = [name.strip() for name in options["clients"].split(",") if name.strip()]
        try:
            times = [datetime.strptime(text.strip(), "%H:%M") for text in options["heures"].split(",") if text.strip()]
        except ValueError as exc:
            raise CommandError("Heures attendues au format HH:MM, séparées par des virgules.") from exc
        unknown = set(clients) - set(test_clients(clients).values_list("username", flat=True))
        if unknown:
            raise CommandError(f"Pas des comptes clients : {', '.join(sorted(unknown))}. Rien n'a été supprimé.")
        for label, queryset in plan(clients, times):
            self.stdout.write(f"{queryset.count():>7}  {label}")
        self.stdout.write("À décider (jamais supprimé d'office) :")
        for label, count in undecided():
            self.stdout.write(f"{count:>7}  {label}")
        if not options["supprimer"]:
            self.stdout.write("Simulation : rien n'a été supprimé.")
            return
        if not options["sauvegarde_faite"]:
            raise CommandError("Faites d'abord la sauvegarde, puis ajoutez --sauvegarde-faite. Rien n'a été supprimé.")
        if input(f"Suppression définitive. Tapez « {PHRASE} » : ").strip() != PHRASE:
            raise CommandError("Confirmation incorrecte. Rien n'a été supprimé.")
        done = {}
        # Tout ou rien : la moindre ligne encore protégée annule l'ensemble.
        with transaction.atomic():
            for label, queryset in plan(clients, times):
                done[label] = queryset.count()
                queryset.delete()
            # Plus aucun billet : toutes les places des départs gardés redeviennent libres.
            m.Seat.objects.update(status=m.Seat.Status.AVAILABLE, hold_expires_at=None)
        summary = json.dumps({"at": timezone.localtime().isoformat(), "deleted": done}, ensure_ascii=False)
        logger.warning("Nettoyage des données de test : %s", summary)
        self.stdout.write(f"Supprimé : {summary}")
