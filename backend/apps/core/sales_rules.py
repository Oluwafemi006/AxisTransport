"""Règles de vente : prix réservation / jour du voyage, vente en ligne par trajet, places du contrôleur.
Tout est décidé ici ; le site et l'application affichent. Les jours sont ceux du Bénin (TIME_ZONE)."""
import re
from datetime import time
from decimal import Decimal
from types import SimpleNamespace

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework.exceptions import ValidationError as ApiValidationError

CONTACT_AGENCY = "Contactez l'agence."
FULL_MESSAGE = "Plus de place disponible, essayez une autre date"
CALL_MESSAGE = "L'agence vous appellera pour convenir du lieu de montée."


class SaleRefused(ValidationError):
    """Refus de vente avec un code stable ; une ancienne application affiche au moins `detail`."""

    def __init__(self, code, message):
        super().__init__(message)
        self.sale_code = code

    def api_error(self):
        return ApiValidationError({"code": self.sale_code, "detail": self.messages[0]})


def _setting(key, default):
    from .models import SystemSetting

    row = SystemSetting.objects.filter(key=key).first()
    return default if row is None else row.value


def online_cutoff():
    """Heure limite d'achat en ligne le jour du voyage (« online_cutoff_time », HH:MM ; 06:00 provisoire)."""
    value = str(_setting("online_cutoff_time", settings.AXIS_ONLINE_CUTOFF_DEFAULT)).strip()
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        value = "06:00"
    return time.fromisoformat(value)


def is_travel_day(trip, at=None):
    return timezone.localdate(trip.departure_at) <= timezone.localdate(at or timezone.now())


def fare_amount(fare, trip, at=None):
    """Jour du voyage : prix « jour J » s'il est saisi ; sinon prix de base."""
    if fare.same_day_amount and is_travel_day(trip, at):
        return fare.same_day_amount
    return fare.amount


def _is_forward(fare, origin):
    return fare.start.location_id == origin.pk


def online_enabled(fare, origin):
    return fare.online_forward if _is_forward(fare, origin) else fare.online_backward


def intermediate_online():
    """Montée en cours de ligne vendue en ligne : fermée sauf réglage « online_intermediate_enabled » (l'agence vend)."""
    return _setting("online_intermediate_enabled", False) is True


def is_intermediate_boarding(trip, origin, destination):
    """Montée en cours de ligne vers le terminus : seule exception ouverte en ligne, jusqu'à la veille."""
    return origin.pk != trip.route.origin_id and destination.pk == trip.route.destination_id


def _priced(fare, amount):
    return SimpleNamespace(id=fare.id, name=fare.label, label=fare.label, amount=Decimal(amount), currency=fare.currency)


def sale_fare(trip, origin, destination, *, at=None):
    """
    Prix facturé, le même pour le public et le personnel : celui du tronçon. Exception : montées en cours de ligne
    ouvertes en ligne par l'admin, au prix du trajet complet jusqu'à la veille.
    """
    from .services import resolve_segment_fare

    if is_intermediate_boarding(trip, origin, destination) and not is_travel_day(trip, at) and intermediate_online():
        full = resolve_segment_fare(trip.route.origin, trip.route.destination)
        return _priced(full, full.amount)
    fare = resolve_segment_fare(origin, destination)
    return _priced(fare, fare_amount(fare, trip, at))


def online_refusal(trip, origin, destination, at=None):
    """None si le public peut acheter ce trajet maintenant, sinon SaleRefused."""
    from .services import resolve_segment_fare

    at = at or timezone.now()
    travel_day = is_travel_day(trip, at)
    if is_intermediate_boarding(trip, origin, destination):
        if not intermediate_online():
            return SaleRefused("online_not_bookable", CONTACT_AGENCY)
        if travel_day:
            return SaleRefused(
                "online_intermediate_same_day",
                f"La montée à {origin.name} ne s'achète plus en ligne le jour du voyage. {CONTACT_AGENCY}",
            )
        full = resolve_segment_fare(trip.route.origin, trip.route.destination)
        if not online_enabled(full, trip.route.origin):
            return SaleRefused("online_not_bookable", CONTACT_AGENCY)
        return None
    if origin.pk != trip.route.origin_id or not online_enabled(resolve_segment_fare(origin, destination), origin):
        return SaleRefused("online_not_bookable", CONTACT_AGENCY)
    if travel_day and timezone.localtime(at).time() >= online_cutoff():
        return SaleRefused(
            "online_cutoff_passed",
            f"La vente en ligne de ce départ est fermée depuis {online_cutoff():%H:%M}. {CONTACT_AGENCY}",
        )
    return None


def online_sale_info(trip, origin, destination):
    """Ce que l'écran public affiche pour ce départ et ce trajet."""
    refusal = online_refusal(trip, origin, destination)
    info = {
        "allowed": refusal is None,
        "code": refusal.sale_code if refusal else None,
        "message": refusal.messages[0] if refusal else "",
        "notice": "",
    }
    if refusal is None and is_intermediate_boarding(trip, origin, destination):
        info["notice"] = CALL_MESSAGE
    return info


# ─── Places ──────────────────────────────────────────────────────────────────


def controller_seat_ids(trip, seats=None):
    """Les N premiers sièges (ordre des numéros), réservés au contrôleur ; N est réglé sur le véhicule."""
    from .services import _seat_numeric_order

    count = trip.vehicle.controller_seats
    if not count:
        return set()
    seats = list(trip.seats.all()) if seats is None else seats
    return {seat.pk for seat in sorted(seats, key=_seat_numeric_order)[:count]}


def ordinary_remaining(trip, seats=None, *, ignoring=()):
    """Places encore vendables hors places du contrôleur, dans la limite `sellable_seats` du véhicule."""
    from .models import Seat

    seats = list(trip.seats.all()) if seats is None else seats
    reserved = controller_seat_ids(trip, seats)
    ordinary = [seat for seat in seats if seat.pk not in reserved]
    free = sum(1 for seat in ordinary if seat.status == Seat.Status.AVAILABLE or seat.pk in ignoring)
    limit = trip.vehicle.sellable_seats
    if limit is None:
        return free
    return max(0, min(free, limit - (len(ordinary) - free)))


def sells_front_seats(user):
    """Places de devant : tout membre de l'agence les vend (décision d'Eddy, 19/12/2026), jamais un client."""
    return bool(user and getattr(user, "is_authenticated", False) and user.is_axis_staff)


def check_seats(trip, seats, chosen_ids, unassigned, *, controller=False):
    """Refuse une place de l'agence à un client, et toute vente au-delà des places ouvertes à tous."""
    reserved = controller_seat_ids(trip, seats)
    if not controller and reserved & set(chosen_ids):
        raise SaleRefused("seat_reserved", "Ce siège n'est pas disponible. Choisissez une autre place.")
    ordinary = len([pk for pk in chosen_ids if pk not in reserved]) + unassigned
    if ordinary > ordinary_remaining(trip, seats):
        front = [seat.number for seat in seats if seat.pk in reserved and seat.status == "AVAILABLE"]
        if controller and front:
            # Jamais attribuées toutes seules : l'agent choisit, pour savoir qu'il prend une place de devant.
            raise SaleRefused("trip_full", f"Il ne reste que les places de l'agence : choisissez sur le plan ({', '.join(sorted(front, key=lambda n: (len(n), n)))}).")
        raise SaleRefused("trip_full", FULL_MESSAGE)
    return reserved


# ─── Contact d'urgence ───────────────────────────────────────────────────────


MOBILE_APP_HEADER = "HTTP_X_AXIS_CLIENT"
APP_VERSION_HEADER = "HTTP_X_AXIS_APP_VERSION"
# Versions du texte des conditions de vente encore acceptées ; la dernière est celle affichée aujourd'hui.
TERMS_VERSIONS = ("2026-11-29", "2026-11-29-2", "2026-12-13")


def sale_channel(request):
    """(« app » ou « site », version de l'application). Les toutes premières applications se voient au client HTTP Dart."""
    if request is None:
        return "site", ""
    app = request.META.get(MOBILE_APP_HEADER, "").strip().lower() == "app-mobile"
    app = app or request.META.get("HTTP_USER_AGENT", "").startswith("Dart/")
    return ("app", request.META.get(APP_VERSION_HEADER, "").strip()[:32]) if app else ("site", "")


def is_legacy_app(request):
    """Application publiée avant l'en-tête de version, tant que l'admin la tolère (« legacy_app_tolerated »)."""
    channel, version = sale_channel(request)
    return channel == "app" and not version and _setting("legacy_app_tolerated", True) is not False


def check_terms(request, data):
    """
    Conditions de vente acceptées par le client qui achète lui-même : renvoie la version acceptée.
    Vide seulement pour une ancienne application tolérée, qui n'a pas la case à cocher.
    """
    version = str(data.get("terms_version") or "").strip()
    if version in TERMS_VERSIONS:
        return version
    if not version and (is_legacy_app(request) or not settings.AXIS_TERMS_REQUIRED_DEFAULT):
        return ""
    raise SaleRefused("terms_required", "Acceptez les conditions de vente pour continuer. Si la case n'apparaît pas, rechargez la page ou mettez l'application à jour.")


def record_terms(request, version, *, booking=None, ticket=None):
    from .models import SaleTermsAcceptance

    if version:
        channel, app_version = sale_channel(request)
        SaleTermsAcceptance.objects.create(
            version=version, channel=channel, app_version=app_version, booking=booking, ticket=ticket
        )


def check_emergency_contact(value, request=None, *, staff=False):
    """
    Téléphone du contact d'urgence (« emergency_contact_required » pour suspendre l'obligation).
    Toujours exigé du site et du personnel ; d'un client, l'ancienne application publiée en est dispensée.
    """
    from .services import is_plausible_phone

    text = str(value or "").strip()
    if not text and not staff and is_legacy_app(request):
        return ""
    if not text and _setting("emergency_contact_required", settings.AXIS_EMERGENCY_CONTACT_DEFAULT) is False:
        return ""
    if not is_plausible_phone(text) or len(text) > 32:
        raise SaleRefused(
            "emergency_contact_required",
            "Le numéro d'un contact d'urgence est obligatoire. Si ce champ n'apparaît pas, mettez l'application à jour.",
        )
    return text
