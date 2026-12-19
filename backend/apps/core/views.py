import hashlib
import hmac
import json
import logging
import math
import re
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta
from types import SimpleNamespace

from django.conf import settings

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ImproperlyConfigured, ValidationError as DjangoValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Count, Prefetch, ProtectedError, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, Throttled, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer

from . import cash_closing, email_verification, parcel_payments, password_reset, reporting
from django.http import Http404
from .sale_void import can_void, void_sale_ticket
from .phone import normalize_benin_phone
from .models import (
    RentalChange,
    CashHandover,
    LineChange,
    BoardingPoint,
    Booking,
    FareRule,
    FeatureFlag,
    Location,
    Parcel,
    ParcelPhoto,
    TripStopArrival,
    TicketControl,
    ParcelStatusHistory,
    PaymentAttempt,
    PaymentMethod,
    RentalBooking,
    RentalZone,
    Route,
    Seat,
    SystemSetting,
    Ticket,
    TicketStatusHistory,
    AgencyProfile,
    AgencySettingChange,
    Tax,
    Transaction,
    Trip,
    User,
    Vehicle,
    PaymentIncident,
    PaymentReceipt,
    SegmentFare,
    SegmentFareChange,
    AccountChange,
    PasswordAdminReset,
    StaffInvitation,
    WeeklySchedule,
)
from .sales_rules import SaleRefused, check_emergency_contact, check_terms, sells_front_seats, record_terms, sale_fare
from .grants import admin_or
from .permissions import (
    IsAxisAdmin,
    IsClient,
    IsClientCounterOrAdmin,
    IsControllerOrAdmin,
    IsCounterOrAdmin,
    IsOperationsStaff,
)
from .serializers import (
    public_ticket_url,
    BoardingPointSerializer,
    PaymentIncidentSerializer,
    ManualTicketChangeSerializer,
    AgencyProfileSerializer,
    AgencySettingChangeSerializer,
    TaxSerializer,
    SegmentFareChangeSerializer,
    SegmentFareSerializer,
    BookingCreateSerializer,
    BookingSerializer,
    FareRuleSerializer,
    FeatureFlagSerializer,
    LocationSerializer,
    ParcelSerializer,
    PaymentMethodSerializer,
    PublicFeatureFlagSerializer,
    PublicPaymentMethodSerializer,
    PublicTicketDetailSerializer,
    ticket_is_unpaid,
    PublicVehicleSerializer,
    RentalBookingSerializer,
    RentalZoneSerializer,
    ticket_whatsapp_number,
    RouteSerializer,
    SeatSerializer,
    SystemSettingSerializer,
    TicketCreateSerializer,
    ControllerTicketSerializer,
    TicketSerializer,
    TransactionSerializer,
    TripSerializer,
    UserSerializer,
    VehicleSerializer,
    WeeklyScheduleSerializer,
)
from .payments import (
    ONLINE_PROVIDERS,
    REFUND_DUE_MESSAGE,
    SIMULATION,
    STAFF_RETURN_SPACES,
    PaymentNotApproved,
    ProviderUnavailable,
    create_checkout,
    payment_quote,
    record_payment_incident,
    settle_booking_payment,
    settle_from_fedapay_webhook,
    settle_ticket_payment,
    verify_fedapay_signature,
)
from .photo_storage import STAFF_FOLDER, VEHICLE_FOLDER, prepare_vehicle_photo, upload_parcel_photo, upload_photo
from .rental_admin import manage_rental
from .line_admin import update_segment_fare_rules
from .line_admin import create_segment_fare, line_payload, log_line_change, save_line, set_segment_fare_active
from .services import (
    parse_fcfa_amount,
    resolve_location,
    ReservationsClosed,
    SEGMENT_DIRECTION_FORWARD,
    SegmentFareMissing,
    confirm_trip_arrival,
    resolve_segment_fare,
    segment_catalog,
    cancel_held_booking,
    generate_alternating_trips,
    realign_after_rest,
    realign_following_trips,
    generate_trips_from_schedule,
    generate_trip_seats,
    hash_guest_token,
    release_expired_holds,
    reserve_booking,
    reserve_ticket,
    trip_fare,
    transition_parcel,
    update_segment_fare,
    transition_ticket,
    validate_ticket,
)

logger = logging.getLogger(__name__)


def service_validation_error(exc, *, staff=False):
    if isinstance(exc, (SegmentFareMissing, SaleRefused)):
        return exc.api_error()
    # Réservations fermées (durée de blocage non saisie) : message sans texte technique, adapté au public.
    if isinstance(exc, ReservationsClosed):
        return ValidationError({"detail": ReservationsClosed.STAFF_MESSAGE if staff else ReservationsClosed.CLIENT_MESSAGE})
    # Statut du prestataire transmis tel quel, pour que les clients distinguent « en attente » d'un échec.
    if isinstance(exc, PaymentNotApproved):
        return ValidationError({"detail": exc.messages[0], "payment_status": exc.provider_status})
    if hasattr(exc, "message_dict"):
        return ValidationError(exc.message_dict)
    if hasattr(exc, "messages"):
        return ValidationError(exc.messages)
    return ValidationError(str(exc))


def refund_due_response():
    """Paiement reçu après expiration : reçu enregistré, aucun billet émis."""
    return Response({"detail": REFUND_DUE_MESSAGE, "refund_due": True}, status=status.HTTP_409_CONFLICT)


def checkout_response(target, request):
    payment_method = PaymentMethod.objects.filter(pk=request.data.get("payment_method"), active=True).first()
    if not payment_method:
        raise ValidationError({"payment_method": "Moyen de paiement introuvable ou inactif."})
    try:
        return Response(create_checkout(target, payment_method=payment_method))
    except DjangoValidationError as exc:
        raise service_validation_error(exc)


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    return Response({"status": "ok", "service": "axis-transport-api"})


CONTACT_SETTING_KEYS = ("contact_phone", "contact_whatsapp")


class PublicContactView(APIView):
    """Coordonnées publiques d'Axis, lues dans les réglages admin. Chaîne vide tant qu'elles ne sont pas renseignées."""

    permission_classes = [AllowAny]

    def get(self, request):
        values = dict(SystemSetting.objects.filter(key__in=CONTACT_SETTING_KEYS).values_list("key", "value"))
        return Response(
            {key: values[key].strip() if isinstance(values.get(key), str) else "" for key in CONTACT_SETTING_KEYS}
        )


class PublicPrivacyContactView(APIView):
    """Coordonnées affichées sur /privacy et /suppression-compte : saisies dans /admin, vides sinon.
    Jamais d'IFU, de RCCM ni de comptes bancaires."""

    permission_classes = [AllowAny]

    def get(self, request):
        values = dict(SystemSetting.objects.filter(key__in=CONTACT_SETTING_KEYS).values_list("key", "value"))
        agency = AgencyProfile.current()
        text = lambda value: value.strip() if isinstance(value, str) else ""  # noqa: E731
        return Response({
            "legal_name": text(agency.legal_name),
            "email": text(agency.email),
            "contact_phone": text(values.get("contact_phone")),
            "contact_whatsapp": text(values.get("contact_whatsapp")),
        })


# Étapes montrées au client. Les étapes internes de l'agence (dépôt, acceptation, affectation)
# restent regroupées sous « Enregistré ».
PARCEL_TRACKING_STEPS = [
    ("REGISTERED", "Enregistré", {"REGISTERED", "DEPOSITED", "ACCEPTED", "ASSIGNED"}),
    ("LOADED", "Chargé", {"LOADED"}),
    ("IN_TRANSIT", "En transit", {"IN_TRANSIT"}),
    ("ARRIVED", "Arrivé", {"ARRIVED"}),
    ("READY_FOR_PICKUP", "Disponible au retrait", {"READY_FOR_PICKUP"}),
    ("PICKED_UP", "Retiré", {"PICKED_UP"}),
]


class ParcelTrackingThrottle(SimpleRateThrottle):
    """Limite par adresse IP, connecté ou non : freine l'essai de codes en série."""

    scope = "parcel_tracking"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class PublicTicketThrottle(SimpleRateThrottle):
    """Limite par adresse IP sur la page publique d'un billet : freine l'essai de références en série."""

    scope = "public_ticket"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class ParcelTrackingView(APIView):
    """
    Suivi d'un colis par son code. Ne renvoie que le parcours, les étapes et les photos :
    aucun nom, téléphone ni description.
    """

    permission_classes = [AllowAny]
    throttle_classes = [ParcelTrackingThrottle]

    def get(self, request):
        code = str(request.query_params.get("code") or "").strip()
        if not code:
            raise ValidationError({"code": "Saisissez le code de suivi du colis."})
        parcel = (
            Parcel.objects.select_related("origin", "destination", "trip__route")
            .prefetch_related("status_history")
            .filter(tracking_number__iexact=code)
            .first()
        )
        # Colis non payé : même réponse qu'un code inconnu.
        if not parcel or not parcel_payments.is_paid(parcel):
            return Response({"detail": "Aucun colis ne correspond à ce code."}, status=status.HTTP_404_NOT_FOUND)
        # Colis annulé : aucune étape n'est en cours (il n'appartient à aucune étape du suivi).
        current = next(
            (index for index, (_, _, statuses) in enumerate(PARCEL_TRACKING_STEPS) if parcel.status in statuses),
            None,
        )
        history = list(parcel.status_history.all())
        steps = []
        for index, (key, label, statuses) in enumerate(PARCEL_TRACKING_STEPS):
            reached = [entry.changed_at for entry in history if entry.to_status in statuses]
            done = current is not None and index <= current
            steps.append(
                {
                    "key": key,
                    "label": label,
                    "done": done,
                    "current": index == current,
                    "reached_at": min(reached) if reached and done else None,
                }
            )
        return Response(
            {
                "tracking_number": parcel.tracking_number,
                "origin": parcel.origin.name,
                "destination": parcel.destination.name,
                "current_step": PARCEL_TRACKING_STEPS[current][1] if current is not None else parcel.get_status_display(),
                "steps": steps,
                "photos": [photo.url for photo in parcel.photos.all()],
                "bus": parcel_bus_position(parcel),
            }
        )


# Position du bus pour le suivi public d'un colis : seulement quand le colis est chargé ou en route.
# Villes du parcours et dernière arrivée confirmée par le contrôleur, à l'heure du Bénin.
# Ni passager, ni immatriculation, ni position GPS.
PARCEL_BUS_STATUSES = {Parcel.Status.LOADED, Parcel.Status.IN_TRANSIT}


def parcel_bus_position(parcel):
    trip = parcel.trip
    if trip is None or parcel.status not in PARCEL_BUS_STATUSES:
        return None
    sequence = list(trip.route.get_stops_sequence())
    stops = [location.name for location in sequence]
    # L'arrêt le plus avancé sur la ligne, même si les confirmations sont arrivées dans le désordre.
    order = {location.pk: index for index, location in enumerate(sequence)}
    arrivals = list(trip.stop_arrivals.select_related("location"))
    arrival = max(arrivals, key=lambda item: order.get(item.location_id, -1), default=None)
    return {
        "stops": stops,
        "departure_at": timezone.localtime(trip.departure_at).isoformat(),
        "last_stop": arrival.location.name if arrival else None,
        "last_confirmed_at": timezone.localtime(arrival.confirmed_at).isoformat() if arrival else None,
    }


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def throttled(self, request, wait):
        raise TooManyAttempts(wait)

    def get_throttles(self):
        # Suppression du compte : essais du mot de passe limités comme pour un changement de mot de passe.
        return [PasswordChangeThrottle()] if self.request.method == "DELETE" else []

    def delete(self, request):
        """Le client supprime son compte : anonymisation après confirmation par son mot de passe."""
        from .account_deletion import delete_client_account

        try:
            delete_client_account(request.user, request.data.get("password"))
        except PermissionError as error:
            raise PermissionDenied(str(error))
        except DjangoValidationError as error:
            raise ValidationError(error.message_dict if hasattr(error, "error_dict") else {"detail": error.messages})
        return Response(status=status.HTTP_204_NO_CONTENT)

    def get(self, request):
        from . import grants

        data = UserSerializer(request.user).data
        # Droits réglés par l'admin : le site affiche les onglets ouverts (le serveur revérifie toujours).
        if request.user.is_axis_staff:
            data["grants"] = grants.summary(request.user)
        return Response(data)

    PROFILE_FIELDS = {"first_name": "prénom", "last_name": "nom", "phone": "téléphone", "email": "e-mail"}

    # Personnel : prénom et nom seulement (décision d'Eddy, 19/12/2026). Téléphone et e-mail servent au compte : admin.
    STAFF_PROFILE_FIELDS = {"first_name", "last_name"}

    def patch(self, request):
        """
        Le client corrige son prénom, son nom, son téléphone ou son e-mail ; un membre de l'agence, son prénom et
        son nom. Chaque changement est journalisé.
        """
        user = request.user
        staff = user.role != User.Role.CLIENT
        if staff and set(request.data) - self.STAFF_PROFILE_FIELDS:
            raise PermissionDenied("Le téléphone et l'e-mail se modifient par un administrateur.")
        if not request.data or set(request.data) - set(self.PROFILE_FIELDS):
            raise ValidationError({"detail": "Seuls le prénom, le nom, le téléphone et l'e-mail peuvent être modifiés ici."})
        data = {key: str(request.data.get(key) or "").strip() for key in request.data}
        # Téléphone, et prénom une fois saisi, ne peuvent pas être effacés : ils identifient le client au guichet.
        # Un compte créé avec le seul téléphone (inscription allégée) ajoute son prénom plus tard.
        if "phone" in data and not data["phone"]:
            raise ValidationError({"phone": ["Le numéro de téléphone est obligatoire."]})
        if "first_name" in data and not data["first_name"] and user.first_name:
            raise ValidationError({"first_name": ["Le prénom est obligatoire."]})
        if "phone" in data:
            phone = normalize_benin_phone(data["phone"])
            if phone is None:
                raise ValidationError({"phone": ["Numéro béninois attendu : 10 chiffres commençant par 01."]})
            if phone != normalize_benin_phone(user.phone) and phone_account_exists(phone, exclude=user):
                raise ValidationError({"phone": ["Ce numéro est déjà utilisé par un autre compte."]})
            data["phone"] = phone
        if "email" in data:
            data["email"] = data["email"].lower()
        before = {key: getattr(user, key) for key in self.PROFILE_FIELDS}
        serializer = UserSerializer(user, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if before["email"] != user.email:
            # Nouvelle adresse : plus vérifiée tant que le code n'est pas saisi.
            user.email_verified = False
            user.save(update_fields=["email_verified"])
            email_verification.forget_code(user)
        changed = [label for key, label in self.PROFILE_FIELDS.items() if before[key] != getattr(user, key)]
        if changed:
            AccountChange.objects.create(
                target=user, actor=user, action=AccountChange.Action.UPDATED, detail=f"par {'le membre lui-même' if staff else 'le client'} : {', '.join(changed)}",
            )
        return Response(UserSerializer(user).data)


class StaffPhotoView(APIView):
    """Photo de profil d'un membre de l'agence : il l'ajoute, la remplace ou la retire lui-même."""

    permission_classes = [IsOperationsStaff]

    def _save(self, user, url, public_id):
        user.photo_url, user.photo_public_id = url, public_id
        user.save(update_fields=["photo_url", "photo_public_id"])
        AccountChange.objects.create(
            target=user, actor=user, action=AccountChange.Action.UPDATED,
            detail=f"par le membre lui-même : photo {'modifiée' if url else 'retirée'}",
        )
        return Response(UserSerializer(user).data)

    def post(self, request):
        upload = request.FILES.get("photo")
        if upload is None:
            raise ValidationError({"photo": "Choisissez une photo (JPG, PNG ou WebP, 5 Mo maximum)."})
        try:
            # Même contrôle et même réduction que les photos de véhicule.
            url, public_id = upload_photo(prepare_vehicle_photo(upload), folder=STAFF_FOLDER)
        except DjangoValidationError as exc:
            raise ValidationError({"photo": exc.messages})
        return self._save(request.user, url, public_id)

    def delete(self, request):
        return self._save(request.user, "", "")


def phone_digits_valid(phone):
    """Entre 8 et 15 chiffres, espaces, tirets, points, parenthèses et « + » initial acceptés ; aucun format de pays imposé."""
    import re

    if not re.fullmatch(r"\+?[0-9 ().-]+", phone):
        return False
    return 8 <= len(re.sub(r"\D", "", phone)) <= 15


class TooManyAttempts(Throttled):
    """Blocage temporaire, avec un message en français sans jargon ; l'en-tête Retry-After est conservé."""

    def __init__(self, wait, prefix="Trop de tentatives"):
        minutes = max(1, math.ceil(wait / 60)) if wait else 1
        super().__init__(
            wait=None,
            detail=f"{prefix}, réessayez dans {minutes} minute{'s' if minutes > 1 else ''}.",
        )
        self.wait = math.ceil(wait) if wait else None


class _LiveRateThrottle(SimpleRateThrottle):
    """Seuil relu dans les réglages à chaque demande (et non figé au chargement du module)."""

    def get_rate(self):
        from rest_framework.settings import api_settings

        return api_settings.DEFAULT_THROTTLE_RATES.get(self.scope)


class _AddressThrottle(_LiveRateThrottle):
    """Par adresse IP (lue derrière le proxy selon AXIS_NUM_PROXIES)."""

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class LoginAddressThrottle(_AddressThrottle):
    scope = "login_address"


class RegisterAddressThrottle(_AddressThrottle):
    scope = "register_address"


class PaymentRefreshThrottle(_AddressThrottle):
    """« Vérifier mon paiement » : chaque demande interroge FedaPay, donc limitée par adresse IP."""

    scope = "payment_refresh"


class PasswordResetAddressThrottle(_AddressThrottle):
    scope = "password_reset_address"


class PasswordResetConfirmThrottle(_AddressThrottle):
    scope = "password_reset_confirm"


class PasswordResetEmailThrottle(_LiveRateThrottle):
    """Par adresse saisie, que le compte existe ou non : le blocage ne révèle donc rien."""

    scope = "password_reset_email"

    def get_cache_key(self, request, view):
        email = password_reset.normalize_email(request.data.get("email"))
        ident = hashlib.sha256(email.encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": ident} if email else None


# Message des limites de réservation : dit quoi faire, pas seulement d'attendre.
BOOKING_LIMIT_PREFIX = (
    "Vous avez créé beaucoup de réservations en peu de temps. Payez ou annulez celle en attente "
    "(« Mes billets »), ou appelez l'agence ; sinon"
)


class BookingAddressThrottle(_AddressThrottle):
    """Toutes les tentatives par adresse IP (anti-rafale). Seuil large : une même IP peut servir tout un réseau mobile."""

    scope = "booking_address"


class BookingPhoneThrottle(_LiveRateThrottle):
    """
    Réservations CRÉÉES par compte client, sinon par téléphone de contact normalisé.
    Un essai refusé (siège pris, montée à bord, champ manquant…) ne compte pas : le client peut corriger et réessayer.
    La vue appelle `record_success` après une création réussie.
    """

    scope = "booking_phone"

    def allow_request(self, request, view):
        if self.rate is None:
            return True
        self.key = self.get_cache_key(request, view)
        if self.key is None:
            return True
        self.now = self.timer()
        self.history = [moment for moment in self.cache.get(self.key, []) if moment > self.now - self.duration]
        if len(self.history) >= self.num_requests:
            return self.throttle_failure()
        return True

    def record_success(self, request, view):
        self.rate = self.get_rate()
        if self.rate is None:
            return
        self.num_requests, self.duration = self.parse_rate(self.rate)
        key = self.get_cache_key(request, view)
        if key is None:
            return
        now = self.timer()
        history = [moment for moment in self.cache.get(key, []) if moment > now - self.duration]
        history.insert(0, now)
        self.cache.set(key, history, self.duration)

    def get_cache_key(self, request, view):
        from .booking_limits import normalize_phone

        if request.user.is_authenticated:
            ident = f"user-{request.user.pk}"
        else:
            phone = normalize_phone(request.data.get("contact_phone") if hasattr(request, "data") else "")
            if not phone:
                return None
            ident = hashlib.sha256(phone.encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": ident}


class TicketLookupAddressThrottle(_AddressThrottle):
    scope = "ticket_lookup_address"


class TicketLookupReferenceThrottle(_LiveRateThrottle):
    scope = "ticket_lookup_reference"

    def get_cache_key(self, request, view):
        reference = str(request.data.get("reference") or "").strip().upper() if hasattr(request, "data") else ""
        if not reference:
            return None
        return self.cache_format % {"scope": self.scope, "ident": hashlib.sha256(reference.encode()).hexdigest()}


class LoginAccountThrottle(_LiveRateThrottle):
    """
    Échecs de connexion par identifiant saisi, comptés de deux façons :
    - par identifiant ET adresse ensemble (seuil « login_account_address ») : des échecs venus d'une autre
      adresse ne bloquent pas le titulaire du compte ;
    - par identifiant, toutes adresses confondues (seuil « login_account », plus haut) : plafond contre
      une attaque répartie sur de nombreuses adresses.
    Seules les tentatives ÉCHOUÉES comptent (enregistrées par la vue de connexion). Une connexion réussie
    efface les échecs de son adresse, pas ceux des autres. Au-delà d'un seuil, le blocage est temporaire et
    s'applique aussi au bon mot de passe. Une seule entrée de cache par identifiant : {adresse: [instants]}.
    """

    scope = "login_account_address"
    total_scope = "login_account"

    @staticmethod
    def key_for(username):
        ident = hashlib.sha256(str(username or "").strip().lower().encode()).hexdigest()
        return LoginAccountThrottle.cache_format % {"scope": LoginAccountThrottle.total_scope, "ident": ident}

    def get_cache_key(self, request, view):
        username = str(request.data.get("username") or "").strip() if hasattr(request, "data") else ""
        return self.key_for(username) if username else None

    def _total_rate(self):
        from rest_framework.settings import api_settings

        return api_settings.DEFAULT_THROTTLE_RATES.get(self.total_scope)

    def _limits(self):
        """(seuil par identifiant + adresse, plafond par identifiant) ; un seuil absent vaut (None, None)."""
        return self.parse_rate(self.get_rate()), self.parse_rate(self._total_rate())

    def _longest(self):
        return max((duration for _, duration in self._limits() if duration), default=0)

    def _load(self, key, now):
        data = self.cache.get(key)
        if not isinstance(data, dict):
            return {}
        longest = self._longest()
        kept = {}
        for address, moments in data.items():
            recent = [moment for moment in moments if moment > now - longest]
            if recent:
                kept[address] = recent
        return kept

    def allow_request(self, request, view):
        # Lecture seule : la demande n'est pas comptée ici.
        key = self.get_cache_key(request, view)
        if key is None or not self._longest():
            return True
        self.now = self.timer()
        data = self._load(key, self.now)
        pair, total = self._limits()
        checks = [
            (data.get(self.get_ident(request), []), pair),
            ([moment for moments in data.values() for moment in moments], total),
        ]
        for moments, (num_requests, duration) in checks:
            if num_requests is None:
                continue
            history = sorted((moment for moment in moments if moment > self.now - duration), reverse=True)
            if len(history) >= num_requests:
                # Valeurs lues par wait() pour l'en-tête Retry-After et le message.
                self.history, self.num_requests, self.duration = history, num_requests, duration
                return False
        return True

    def record_failure(self, request):
        key = self.get_cache_key(request, None)
        if key is None or not self._longest():
            return
        now = self.timer()
        data = self._load(key, now)
        data.setdefault(self.get_ident(request), []).insert(0, now)
        self.cache.set(key, data, self._longest())

    def reset(self, request):
        key = self.get_cache_key(request, None)
        if key is None:
            return
        data = self._load(key, self.timer())
        if data.pop(self.get_ident(request), None) is None:
            return
        if data:
            self.cache.set(key, data, self._longest())
        else:
            self.cache.delete(key)

    @classmethod
    def unblock(cls, username):
        """Efface tous les échecs d'un identifiant, toutes adresses (commande unblock_login)."""
        cls.cache.delete(cls.key_for(username))


class FrenchThrottleMixin:
    def throttled(self, request, wait):
        raise TooManyAttempts(wait)


# L'application mobile s'identifie par cet en-tête (api_client.dart) ; le site ne l'envoie jamais.
MOBILE_APP_HEADER = "HTTP_X_AXIS_CLIENT"
MOBILE_APP_VALUE = "app-mobile"
ADMIN_IN_APP_MESSAGE = "Un compte administrateur ne se connecte pas dans l'application : utilisez le portail /admin du site."


class AdminNotAllowedInApp(PermissionDenied):
    default_detail = ADMIN_IN_APP_MESSAGE
    default_code = "admin_not_allowed_in_app"


def from_mobile_app(request):
    return request is not None and request.META.get(MOBILE_APP_HEADER, "").strip().lower() == MOBILE_APP_VALUE


def refuse_admin_in_app(request, user):
    """Seul le rôle ADMIN est refusé, et seulement depuis l'application ; les autres rôles ne changent pas."""
    if user is None or user.role != User.Role.ADMIN:
        return
    if from_mobile_app(request):
        logger.info("Connexion ADMIN refusée depuis l'application (compte %s).", user.pk)
        # Le code est dans le corps : l'application reconnaît ce refus et déconnecte avec ce message.
        raise AdminNotAllowedInApp({"detail": ADMIN_IN_APP_MESSAGE, "code": AdminNotAllowedInApp.default_code})
    # Mesure des anciennes versions de l'application (sans en-tête) : client HTTP de Dart.
    if request is not None and request.META.get("HTTP_USER_AGENT", "").startswith("Dart/"):
        logger.warning("Connexion ADMIN sans en-tête d'application mais client Dart (ancienne version ?) : compte %s.", user.pk)


class AxisTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    L'identifiant exact passe toujours en premier : les comptes existants (dont ceux de test du Play Store)
    se connectent comme avant. Sinon, un numéro béninois, quel que soit son format, retrouve l'unique compte qui le porte.
    """

    def validate(self, attrs):
        login = str(attrs.get(self.username_field) or "").strip()
        if login and not User.objects.filter(username=login).exists():
            phone = normalize_benin_phone(login)
            if phone:
                matches = accounts_with_phone(phone)
                if len(matches) == 1:
                    attrs[self.username_field] = matches[0].username
        data = super().validate(attrs)
        refuse_admin_in_app(self.context.get("request"), self.user)
        return data


class AxisTokenRefreshSerializer(TokenRefreshSerializer):
    """Renouvellement : même refus pour un ADMIN dans l'application, vérifié avant toute rotation du jeton."""

    def validate(self, attrs):
        try:
            user_id = RefreshToken(attrs["refresh"]).payload.get("user_id")
        except TokenError:
            user_id = None  # Jeton invalide : la réponse habituelle de simplejwt suit.
        if user_id is not None:
            refuse_admin_in_app(self.context.get("request"), User.objects.filter(pk=user_id).first())
        return super().validate(attrs)


class AxisTokenRefreshView(TokenRefreshView):
    serializer_class = AxisTokenRefreshSerializer


class AxisTokenObtainPairView(FrenchThrottleMixin, TokenObtainPairView):
    """Connexion (jetons JWT). Réponse inchangée, sauf au-delà des seuils : 429 et message clair."""

    serializer_class = AxisTokenObtainPairSerializer
    throttle_classes = [LoginAddressThrottle, LoginAccountThrottle]

    def post(self, request, *args, **kwargs):
        account = LoginAccountThrottle()
        try:
            response = super().post(request, *args, **kwargs)
        except (AuthenticationFailed, InvalidToken):
            # Identifiant ou mot de passe faux : seule cette tentative compte pour le blocage du compte.
            account.record_failure(request)
            raise
        if response.status_code == status.HTTP_200_OK:
            account.reset(request)
        return response


class RegisterView(FrenchThrottleMixin, APIView):
    permission_classes = [AllowAny]
    throttle_classes = [RegisterAddressThrottle]

    def post(self, request):
        """Inscription allégée : téléphone et mot de passe ; e-mail, prénom et nom facultatifs. Le numéro est l'identifiant."""
        phone = normalize_benin_phone(request.data.get("phone"))
        if phone is None:
            raise ValidationError({"phone": ["Numéro béninois attendu : 10 chiffres commençant par 01 (ex. : 01 97 00 00 00)."]})
        if phone_account_exists(phone):
            raise ValidationError({"phone": ["Un compte existe déjà avec ce numéro. Connectez-vous ou contactez l'agence."]})
        payload = {
            "username": phone,
            "phone": phone,
            "password": request.data.get("password") or "",
            "email": str(request.data.get("email") or "").strip().lower(),
            "first_name": str(request.data.get("first_name") or "").strip(),
            "last_name": str(request.data.get("last_name") or "").strip(),
            "role": User.Role.CLIENT,
        }
        if not payload["password"]:
            raise ValidationError({"password": ["Mot de passe requis."]})
        serializer = UserSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        user = serializer.save(role=User.Role.CLIENT)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


def phone_account_exists(phone, exclude=None):
    """Un compte porte déjà ce numéro (identifiant ou téléphone, quel que soit le format enregistré)."""
    return bool(accounts_with_phone(phone, exclude=exclude))


def accounts_with_phone(phone, exclude=None):
    """Comptes dont l'identifiant ou le téléphone, une fois normalisé, vaut ce numéro."""
    from django.db.models import F, Func, Value

    tail = phone[-8:]
    # Chiffres seuls : un ancien numéro enregistré « 01 97 00 00 00 » est retrouvé aussi.
    candidates = User.objects.annotate(
        username_digits=Func(F("username"), Value(r"\D"), Value(""), Value("g"), function="regexp_replace"),
        phone_digits=Func(F("phone"), Value(r"\D"), Value(""), Value("g"), function="regexp_replace"),
    ).filter(Q(username_digits__endswith=tail) | Q(phone_digits__endswith=tail))
    if exclude is not None:
        candidates = candidates.exclude(pk=exclude.pk)
    return [user for user in candidates if phone in (normalize_benin_phone(user.username), normalize_benin_phone(user.phone))]


class PasswordChangeThrottle(_LiveRateThrottle):
    """Essais du mot de passe actuel, par compte connecté."""

    scope = "password_change"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}


class PasswordChangeView(FrenchThrottleMixin, APIView):
    """Changement par le titulaire : les autres sessions sont fermées, celle-ci reçoit de nouveaux jetons."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [PasswordChangeThrottle]

    def post(self, request):
        user = request.user
        if not user.check_password(str(request.data.get("current_password") or "")):
            return Response(
                {"current_password": ["Mot de passe actuel incorrect."]}, status=status.HTTP_400_BAD_REQUEST
            )
        password = str(request.data.get("new_password") or "")
        try:
            validate_password(password, user)
        except DjangoValidationError as error:
            return Response({"new_password": error.messages}, status=status.HTTP_400_BAD_REQUEST)
        password_reset.change_password(user, password)
        refresh = RefreshToken.for_user(user)
        return Response({"detail": "Mot de passe modifié.", "access": str(refresh.access_token), "refresh": str(refresh)})


class EmailCodeThrottle(SimpleRateThrottle):
    """Envois de code de vérification par compte."""

    scope = "email_code"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}


class EmailCodeSendView(FrenchThrottleMixin, APIView):
    """Envoie un code à l'e-mail du compte. E-mail non configuré ou en échec : 503 et message clair, jamais 500."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [EmailCodeThrottle]

    def post(self, request):
        if request.user.email_verified:
            return Response({"detail": "Votre e-mail est déjà vérifié."})
        try:
            email_verification.send_code(request.user)
        except email_verification.EmailNotSent as error:
            return Response({"detail": str(error), "email_sent": False}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"detail": f"Code envoyé à {request.user.email}. Il est valable 30 minutes.", "email_sent": True})


class EmailVerifyView(FrenchThrottleMixin, APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [PasswordChangeThrottle]

    def post(self, request):
        if not email_verification.verify_code(request.user, request.data.get("code")):
            raise ValidationError({"code": [email_verification.WRONG_CODE_MESSAGE]})
        return Response({"detail": "E-mail vérifié.", "user": UserSerializer(request.user).data})


class PasswordResetRequestView(FrenchThrottleMixin, APIView):
    """Demande d'un lien par le client : réponse identique que le compte existe ou non."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PasswordResetAddressThrottle, PasswordResetEmailThrottle]

    def post(self, request):
        password_reset.request_link(request.data.get("email"))
        return Response({"detail": password_reset.REQUEST_MESSAGE})


class PasswordResetConfirmView(FrenchThrottleMixin, APIView):
    """Ancienne saisie du code (versions précédentes de l'application) : les codes ne sont plus envoyés."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PasswordResetConfirmThrottle]

    def post(self, request):
        return Response({"detail": password_reset.CODE_FLOW_MESSAGE}, status=status.HTTP_400_BAD_REQUEST)


class PasswordResetLinkView(FrenchThrottleMixin, APIView):
    """Page « nouveau mot de passe » du site : GET vérifie le lien, POST change le mot de passe et ferme les sessions."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PasswordResetConfirmThrottle]

    def get(self, request):
        if not password_reset.link_is_valid(request.query_params.get("token")):
            return Response({"detail": password_reset.INVALID_LINK_MESSAGE}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"valid": True})

    def post(self, request):
        password = str(request.data.get("password") or "")
        try:
            validate_password(password)
        except DjangoValidationError as error:
            return Response({"password": error.messages}, status=status.HTTP_400_BAD_REQUEST)
        if not password_reset.use_link(request.data.get("token"), password):
            return Response({"detail": password_reset.INVALID_LINK_MESSAGE}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "Mot de passe modifié. Connectez-vous avec le nouveau."})


class AcceptStaffInvitationView(FrenchThrottleMixin, APIView):
    """
    Activation de compte suite à une invitation d'un membre du personnel.
    GET  : vérifie la validité du token pour affichage dans le formulaire web.
    POST : valide le token, crée l'utilisateur avec is_active=True, is_staff=True,
           l'ajoute au groupe prévu, définit son mot de passe et marque l'invitation comme utilisée.
    """

    permission_classes = [AllowAny]
    throttle_classes = [RegisterAddressThrottle]

    def get(self, request):
        token_str = request.query_params.get("token") or request.data.get("token")
        if not token_str:
            return Response({"error": "Le jeton d'invitation est manquant."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            invitation = StaffInvitation.objects.select_related("group").get(token=token_str)
        except (StaffInvitation.DoesNotExist, ValueError, DjangoValidationError):
            return Response({"error": "Ce lien d'invitation est invalide ou inexistant."}, status=status.HTTP_404_NOT_FOUND)

        if invitation.is_used:
            return Response({"error": "Cette invitation a déjà été utilisée."}, status=status.HTTP_400_BAD_REQUEST)
        if invitation.expires_at <= timezone.now():
            return Response({"error": "Cette invitation a expiré. Veuillez contacter un administrateur."}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            "valid": True,
            "email": invitation.email,
            "first_name": invitation.first_name,
            "last_name": invitation.last_name,
            "group": invitation.group.name,
        })

    def post(self, request):
        token_str = request.data.get("token")
        password = request.data.get("password")

        if not token_str:
            return Response({"error": "Le jeton d'invitation est obligatoire."}, status=status.HTTP_400_BAD_REQUEST)
        if not password:
            return Response({"error": "Le mot de passe est obligatoire."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            invitation = StaffInvitation.objects.select_related("group").get(token=token_str)
        except (StaffInvitation.DoesNotExist, ValueError, DjangoValidationError):
            return Response({"error": "Ce lien d'invitation est invalide ou inexistant."}, status=status.HTTP_404_NOT_FOUND)

        if invitation.is_used:
            return Response({"error": "Cette invitation a déjà été utilisée."}, status=status.HTTP_400_BAD_REQUEST)
        if invitation.expires_at <= timezone.now():
            return Response({"error": "Cette invitation a expiré. Veuillez contacter un administrateur."}, status=status.HTTP_400_BAD_REQUEST)

        # Validation de robustesse du mot de passe
        try:
            validate_password(password)
        except DjangoValidationError as e:
            return Response({"error": " ".join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)

        # Correspondance groupe -> rôle métier User
        group_name = invitation.group.name
        role_mapping = {
            "Guichetier": User.Role.COUNTER,
            "Contrôleur": User.Role.CONTROLLER,
            "Superviseur": User.Role.ADMIN,
        }
        role = role_mapping.get(group_name, User.Role.COUNTER)

        username = invitation.email
        names = {key: value for key, value in (("first_name", invitation.first_name), ("last_name", invitation.last_name)) if value}
        # Si un utilisateur existe déjà avec cet email ou username
        # Un compte client ne devient jamais un compte du personnel : il garde son rôle, son mot de passe et ses
        # billets, mais cède l'adresse au nouveau compte (décision d'Eddy, 03/12/2026). Changement journalisé.
        same_address = Q(username__iexact=username) | Q(email__iexact=invitation.email)
        for client in User.objects.filter(same_address, role=User.Role.CLIENT):
            client.email = ""
            client.email_verified = False
            if client.username.lower() == username.lower():
                client.username = f"client-{client.pk}"
            client.save(update_fields=["email", "email_verified", "username"])
            AccountChange.objects.create(
                target=client, actor=invitation.invited_by, action=AccountChange.Action.UPDATED,
                detail="e-mail cédé à un compte du personnel",
            )
        user = User.objects.filter(same_address).exclude(role=User.Role.CLIENT).first()
        if user:
            user.email = invitation.email
            # L'invitation a été reçue à cette adresse : elle est vérifiée.
            user.email_verified = True
            # Fermeture de toutes les sessions ouvertes du compte existant.
            password_reset.change_password(user, password)
            user.role = role
            user.is_staff = True
            user.is_active = True
            for key, value in names.items():
                setattr(user, key, value)
            user.save()
        else:
            user = User.objects.create_user(
                username=username,
                email=invitation.email,
                email_verified=True,
                password=password,
                role=role,
                is_staff=True,
                is_active=True,
                **names,
            )

        # Ajout au groupe Django prévu
        user.groups.add(invitation.group)

        # Marquer l'invitation comme utilisée
        invitation.is_used = True
        invitation.save(update_fields=["is_used"])

        return Response({
            "success": True,
            "message": "Votre compte AXIS Transport a été activé avec succès.",
            "username": user.username,
            "email": user.email,
            "role": user.role,
            "role_display": user.get_role_display(),
            "group": invitation.group.name,
        }, status=status.HTTP_200_OK)


class PublicReadAdminWriteMixin:
    grant_tabs = ()  # onglets /admin qui ouvrent l'écriture à un agent (sinon admin seul)

    def get_permissions(self):
        if self.action in {"list", "retrieve"}:
            if self.request.query_params.get("all") == "true":
                return [admin_or(*self.grant_tabs)()]
            return [AllowAny()]
        return [admin_or(*self.grant_tabs)()]


class LocationViewSet(PublicReadAdminWriteMixin, viewsets.ModelViewSet):
    grant_tabs = ("villes",)  # onglet /admin qui donne le droit d'écrire
    """Villes : créées, renommées, désactivées par l'admin, journalisées ; jamais supprimées (billets et tarifs)."""

    queryset = Location.objects.prefetch_related("boarding_points")
    serializer_class = LocationSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def perform_create(self, serializer):
        place = serializer.save()
        log_line_change(self.request.user, f"Ville ajoutée : {place.name}")

    def perform_update(self, serializer):
        before = Location.objects.get(pk=serializer.instance.pk)
        place = serializer.save()
        changes = []
        if before.name != place.name:
            changes.append(f"nom {before.name} → {place.name}")
        if before.address != place.address:
            changes.append("adresse modifiée")
        if before.active != place.active:
            changes.append("réactivée" if place.active else "désactivée")
        if changes:
            log_line_change(self.request.user, f"Ville {place.name} : {', '.join(changes)}")

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == "list" and self.request.query_params.get("all") != "true":
            queryset = queryset.filter(active=True)
        return queryset


class BoardingPointViewSet(PublicReadAdminWriteMixin, viewsets.ModelViewSet):
    grant_tabs = ("points",)  # onglet /admin qui donne le droit d'écrire
    """
    Points d'embarquement et de débarquement par ville.
    Lecture publique des points actifs (?all=true réservé à l'ADMIN).
    Création, modification et activation/désactivation réservées à l'ADMIN.
    Suppression refusée si le point a déjà été utilisé sur une réservation ou un billet.
    """

    queryset = BoardingPoint.objects.select_related("location").order_by("location__name", "order", "name")
    serializer_class = BoardingPointSerializer
    pagination_class = None

    def get_queryset(self):
        queryset = super().get_queryset()
        location_id = self.request.query_params.get("location")
        if location_id:
            queryset = queryset.filter(location_id=location_id)
        if self.action == "list" and self.request.query_params.get("all") != "true":
            queryset = queryset.filter(active=True, location__active=True)
        return queryset

    def perform_destroy(self, instance):
        if (
            instance.bookings_as_boarding_point.exists()
            or instance.bookings_as_alighting_point.exists()
            or instance.tickets_as_boarding_point.exists()
            or instance.tickets_as_alighting_point.exists()
        ):
            raise ValidationError(
                {"detail": "Ce point d'embarquement a déjà servi sur un billet ou une réservation : désactivez-le au lieu de le supprimer."}
            )
        super().perform_destroy(instance)


class RouteViewSet(PublicReadAdminWriteMixin, viewsets.ModelViewSet):
    grant_tabs = ("villes",)  # onglet /admin qui donne le droit d'écrire
    queryset = Route.objects.select_related("origin", "destination")
    serializer_class = RouteSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == "list" and self.request.query_params.get("all") != "true":
            queryset = queryset.filter(active=True)
        return queryset


class VehicleViewSet(PublicReadAdminWriteMixin, viewsets.ModelViewSet):
    grant_tabs = ("flotte",)  # onglet /admin qui donne le droit d'écrire
    queryset = Vehicle.objects.select_related("base_location")
    serializer_class = VehicleSerializer

    def get_serializer_class(self):
        if self.action in {"list", "retrieve"} and not (
            self.request.user.is_authenticated and self.request.user.role == User.Role.ADMIN
        ):
            return PublicVehicleSerializer
        return VehicleSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        category = self.request.query_params.get("category")
        state_value = self.request.query_params.get("state")
        if category:
            queryset = queryset.filter(category=category)
        if state_value:
            queryset = queryset.filter(state=state_value)
        # Hors administration, les véhicules archivés ne sont jamais listés.
        if not (self.request.user.is_authenticated and self.request.user.role == User.Role.ADMIN):
            queryset = queryset.filter(archived=False)
        return queryset

    @action(detail=True, methods=["post"], permission_classes=[admin_or("flotte")], parser_classes=[MultiPartParser])
    def photo(self, request, pk=None):
        """Photo du véhicule (admin) : type réel vérifié, réduite à 1600 px, envoyée chez Cloudinary."""
        vehicle = self.get_object()
        upload = request.FILES.get("photo")
        if upload is None:
            raise ValidationError({"photo": "Choisissez une photo (JPG, PNG ou WebP, 5 Mo maximum)."})
        try:
            url, public_id = upload_photo(prepare_vehicle_photo(upload), folder=VEHICLE_FOLDER)
        except DjangoValidationError as exc:
            raise ValidationError({"photo": exc.messages})
        vehicle.photo_url, vehicle.photo_public_id = url, public_id
        vehicle.save(update_fields=["photo_url", "photo_public_id", "updated_at"])
        return Response(VehicleSerializer(vehicle, context={"request": request}).data)

    def destroy(self, request, *args, **kwargs):
        # Un véhicule lié à des départs ou des demandes de location ne s'efface pas : on l'archive.
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            raise ValidationError(
                {"detail": "Ce véhicule a un historique (départs ou locations) : archivez-le au lieu de le supprimer."}
            )

    @action(detail=True, methods=["post"], url_path="sync-future-seats")
    def sync_future_seats(self, request, pk=None):
        vehicle = self.get_object()
        if not vehicle.seat_labels:
            raise ValidationError("Configurez la capacité ou le plan de sièges avant la synchronisation.")
        trips = vehicle.trips.filter(departure_at__gte=timezone.now()).exclude(status=Trip.Status.CANCELLED)
        synced = 0
        for trip in trips:
            if not trip.tickets.exists():
                trip.seats.all().delete()
                generate_trip_seats(trip)
                synced += 1
        return Response({"synced_trips": synced})


class TripViewSet(PublicReadAdminWriteMixin, viewsets.ModelViewSet):
    grant_tabs = ("planning",)  # onglet /admin qui donne le droit d'écrire
    queryset = Trip.objects.select_related("route__origin", "route__destination", "vehicle").prefetch_related("seats")
    serializer_class = TripSerializer

    def get_permissions(self):
        if self.action in {"list", "retrieve"}:
            if self.request.query_params.get("all") == "true":
                return [IsOperationsStaff()]
            return [AllowAny()]
        return [admin_or("planning")()]

    def get_queryset(self):
        release_expired_holds()
        queryset = super().get_queryset()
        origin = self.request.query_params.get("origin")
        destination = self.request.query_params.get("destination")
        date_value = self.request.query_params.get("date")
        status_value = self.request.query_params.get("status")
        if origin or destination:
            from .services import find_trips_for_waypoint_direction
            queryset = find_trips_for_waypoint_direction(queryset, origin=origin, destination=destination)
        if date_value:
            try:
                selected_date = datetime.strptime(date_value, "%Y-%m-%d").date()
            except ValueError as exc:
                raise ValidationError({"date": "Format attendu : AAAA-MM-JJ."}) from exc
            queryset = queryset.filter(departure_at__date=selected_date)
        if status_value:
            queryset = queryset.filter(status=status_value)
        elif self.action == "list" and self.request.query_params.get("all") != "true":
            queryset = queryset.filter(
                status__in=[Trip.Status.SCHEDULED, Trip.Status.BOARDING], departure_at__gte=timezone.now()
            )
        return queryset

    def perform_create(self, serializer):
        trip = serializer.save()
        if trip.vehicle.seat_labels:
            generate_trip_seats(trip)

    @action(detail=False, methods=["get"], url_path="search")
    def search(self, request):
        """Recherche directionnelle de trajets (/trips/search/?origin=...&destination=...&date=...)."""
        return self.list(request)

    @action(detail=False, methods=["post"], url_path="generate")
    def generate(self, request):
        """
        Planning quotidien en sens alterné (administrateur) : parcours du premier jour, bus, date de début,
        nombre de jours, heure de départ. Voir services.generate_alternating_trips.
        """
        data = request.data
        route = Route.objects.filter(pk=data.get("route")).select_related("origin", "destination").first()
        if route is None:
            raise ValidationError({"route": "Choisissez le parcours du premier jour."})
        vehicle = Vehicle.objects.filter(pk=data.get("vehicle"), category=Vehicle.Category.BUS).first()
        if vehicle is None:
            raise ValidationError({"vehicle": "Choisissez un bus."})
        try:
            start_date = datetime.strptime(str(data.get("start_date") or ""), "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValidationError({"start_date": "Date de début invalide (format AAAA-MM-JJ)."}) from exc
        try:
            departure_time = datetime.strptime(str(data.get("departure_time") or ""), "%H:%M").time()
        except ValueError as exc:
            raise ValidationError({"departure_time": "Heure de départ invalide (format HH:MM)."}) from exc
        try:
            days = int(data.get("days"))
        except (TypeError, ValueError) as exc:
            raise ValidationError({"days": "Nombre de jours invalide."}) from exc
        try:
            created, skipped = generate_alternating_trips(
                route=route, vehicle=vehicle, start_date=start_date, days=days, departure_time=departure_time
            )
        except DjangoValidationError as exc:
            raise service_validation_error(exc)
        return Response(
            {"created": len(created), "trips": TripSerializer(created, many=True, context={"request": request}).data, "skipped": skipped},
            status=status.HTTP_201_CREATED,
        )

    def perform_update(self, serializer):
        # Car d'avant lu en base : l'instance peut déjà porter le nouveau car à ce stade.
        old_vehicle_id = Trip.objects.filter(pk=serializer.instance.pk).values_list("vehicle_id", flat=True).first()
        trip = serializer.save()
        if trip.vehicle_id != old_vehicle_id and trip.vehicle.seat_labels:
            if not trip.seats.filter(status__in=[Seat.Status.PAID, Seat.Status.HELD]).exists():
                trip.seats.all().delete()
                generate_trip_seats(trip)
        self.realignment = None
        # Sens alterné : sur demande, les jours suivants repartent de l'arrivée de ce départ.
        if str(self.request.data.get("realign_following", "")).lower() in {"true", "1"} and trip.status != Trip.Status.CANCELLED:
            self.realignment = realign_following_trips(
                vehicle=trip.vehicle, after=trip.departure_at, origin=trip.route.destination
            )

    def update(self, request, *args, **kwargs):
        response = super().update(request, *args, **kwargs)
        if getattr(self, "realignment", None) is not None:
            response.data["realignment"] = self._realignment_payload(*self.realignment)
        return response

    @staticmethod
    def _realignment_payload(changed, to_check):
        def describe(trip):
            return {"id": trip.id, "departure_at": trip.departure_at, "route": str(trip.route)}

        return {"changed": [describe(t) for t in changed], "to_check": [describe(t) for t in to_check]}

    @action(detail=True, methods=["post"], url_path="rest")
    def rest(self, request, pk=None):
        """Jour de repos du car : le départ est annulé et les jours suivants repartent d'où le car se trouve."""
        trip = self.get_object()
        if trip.status in {Trip.Status.IN_PROGRESS, Trip.Status.COMPLETED}:
            raise ValidationError({"status": "Ce départ a déjà roulé : il ne peut pas devenir un jour de repos."})
        trip.status = Trip.Status.CANCELLED
        trip.save(update_fields=["status", "updated_at"])
        changed, to_check = realign_after_rest(trip)
        data = TripSerializer(trip, context={"request": request}).data
        data["realignment"] = self._realignment_payload(changed, to_check)
        return Response(data)


class WeeklyScheduleViewSet(PublicReadAdminWriteMixin, viewsets.ModelViewSet):
    grant_tabs = ("planning",)  # onglet /admin qui donne le droit d'écrire
    queryset = WeeklySchedule.objects.select_related("route__origin", "route__destination", "vehicle").all()
    serializer_class = WeeklyScheduleSerializer
    pagination_class = None

    def get_permissions(self):
        if self.action in {"list", "retrieve"}:
            if self.request.query_params.get("all") == "true":
                return [IsOperationsStaff()]
            return [AllowAny()]
        if self.action == "tomorrow":
            return [IsOperationsStaff()]  # alerte lue aussi par le guichet et le contrôleur
        return [admin_or("planning")()]

    @action(detail=False, methods=["post"], url_path="generate-trips")
    def generate_trips(self, request):
        """Génère les trajets réels pour les prochaines semaines à partir du planning par défaut."""
        try:
            weeks = int(request.data.get("weeks", 4))
        except (TypeError, ValueError):
            weeks = 4
        created = generate_trips_from_schedule(weeks=weeks)
        return Response(
            {
                "created": len(created),
                "trips": TripSerializer(created, many=True, context={"request": request}).data,
            },
            status=status.HTTP_201_CREATED,
        )


    @action(detail=False, methods=["get"])
    def tomorrow(self, request):
        """Alerte de /admin : départs de demain (jour du Bénin), et si le planning prévoit un repos ce jour-là."""
        day = timezone.localdate() + timedelta(days=1)
        trips = Trip.objects.filter(departure_at__date=day).exclude(status=Trip.Status.CANCELLED)
        planned = WeeklySchedule.objects.filter(
            day_of_week=day.weekday(), is_active=True, route__isnull=False, departure_time__isnull=False
        ).exists()
        # Doublons : un même car avec plusieurs départs le même jour, sur les 4 semaines à venir.
        upcoming = (
            Trip.objects.filter(departure_at__gte=timezone.now(), departure_at__date__lte=day + timedelta(days=27))
            .exclude(status=Trip.Status.CANCELLED)
            .select_related("vehicle")
        )
        per_day = {}
        for trip in upcoming:
            key = (timezone.localdate(trip.departure_at), trip.vehicle_id)
            per_day.setdefault(key, []).append(trip)
        duplicates = [
            {"date": date.isoformat(), "vehicle": rows[0].vehicle.name, "count": len(rows)}
            for (date, _), rows in sorted(per_day.items(), key=lambda item: item[0][0])
            if len(rows) > 1
        ]
        return Response({
            "date": day.isoformat(),
            "departures": trips.count(),
            "without_seats": trips.filter(seats__isnull=True).count(),
            "planned": planned,
            "duplicates": duplicates,
        })


class SeatViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Seat.objects.select_related("trip")
    serializer_class = SeatSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        release_expired_holds()
        queryset = super().get_queryset()
        trip = self.request.query_params.get("trip")
        return queryset.filter(trip_id=trip) if trip else queryset.none()


class FareRuleViewSet(PublicReadAdminWriteMixin, viewsets.ModelViewSet):
    grant_tabs = ("tarifs",)  # onglet /admin qui donne le droit d'écrire
    queryset = FareRule.objects.select_related("route__origin", "route__destination")
    serializer_class = FareRuleSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        route = self.request.query_params.get("route")
        if route:
            queryset = queryset.filter(route_id=route)
        if self.action == "list" and self.request.query_params.get("all") != "true":
            queryset = queryset.filter(active=True)
        return queryset


class FeatureFlagViewSet(PublicReadAdminWriteMixin, viewsets.ModelViewSet):
    grant_tabs = ("tarifs",)  # onglet /admin qui donne le droit d'écrire
    queryset = FeatureFlag.objects.all()
    serializer_class = FeatureFlagSerializer

    def get_serializer_class(self):
        if self.action in {"list", "retrieve"} and not (
            self.request.user.is_authenticated and self.request.user.role == User.Role.ADMIN
        ):
            return PublicFeatureFlagSerializer
        return FeatureFlagSerializer


class SystemSettingViewSet(viewsets.ModelViewSet):
    queryset = SystemSetting.objects.all()
    serializer_class = SystemSettingSerializer
    permission_classes = [admin_or("tarifs", "billets")]


class SegmentFareViewSet(mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """
    Grille des prix par tronçon, administrateur uniquement : création, prix, retrait et rétablissement,
    tous journalisés. Jamais de suppression : un tarif retiré reste dans l'historique.
    """

    queryset = SegmentFare.objects.select_related("start__location", "end__location", "updated_by")
    serializer_class = SegmentFareSerializer
    permission_classes = [admin_or("troncons")]
    http_method_names = ["get", "post", "patch", "head", "options"]
    pagination_class = None

    def create(self, request, *args, **kwargs):
        try:
            fare = create_segment_fare(
                request.data.get("origin_id"), request.data.get("destination_id"), request.data.get("amount"),
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages})
        data = self.get_serializer(self.get_queryset().get(pk=fare.pk)).data
        return Response(data, status=status.HTTP_201_CREATED)

    def _toggle(self, active):
        fare, changed = set_segment_fare_active(self.get_object(), active, actor=self.request.user)
        data = self.get_serializer(self.get_queryset().get(pk=fare.pk)).data
        return Response({**data, "changed": changed})

    @action(detail=True, methods=["post"])
    def retire(self, request, pk=None):
        return self._toggle(False)

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        return self._toggle(True)

    @action(detail=False, methods=["get"], url_path="missing")
    def missing(self, request):
        """Tronçons sans tarif : un tarif vaut pour les deux sens, un seul sens suffit."""
        return Response(segment_catalog(SEGMENT_DIRECTION_FORWARD)["missing_fares"])

    def partial_update(self, request, *args, **kwargs):
        rules = {"same_day_amount", "online_forward", "online_backward"}
        if set(request.data.keys()) - {"amount"} - rules:
            raise ValidationError({"detail": "Seuls les prix et la réservation en ligne d'un tronçon peuvent être modifiés."})
        if rules & set(request.data.keys()):
            try:
                fare, changed = update_segment_fare_rules(self.get_object(), request.data, actor=request.user)
            except DjangoValidationError as exc:
                raise ValidationError({"detail": exc.messages})
            data = self.get_serializer(self.get_queryset().get(pk=fare.pk)).data
            return Response({**data, "changed": changed})
        if "amount" not in request.data:
            raise ValidationError({"amount": "Indiquez le nouveau prix."})
        try:
            fare, changed = update_segment_fare(self.get_object(), request.data["amount"], actor=request.user)
        except DjangoValidationError as exc:
            raise ValidationError({"amount": exc.messages})
        data = self.get_serializer(self.get_queryset().get(pk=fare.pk)).data
        return Response({**data, "changed": changed})

    def update(self, request, *args, **kwargs):
        if not kwargs.get("partial"):
            raise ValidationError({"detail": "Utilisez une modification partielle du prix."})
        return super().update(request, *args, **kwargs)


class LineView(APIView):
    """Ordre des arrêts de la ligne (sens aller) : lecture et enregistrement, administrateur, journalisé."""

    permission_classes = [admin_or("villes")]

    def get(self, request):
        return Response({**line_payload(), "log": _line_log()})

    def put(self, request):
        try:
            payload, changed = save_line(request.data.get("location_ids"), actor=request.user)
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages})
        return Response({**payload, "log": _line_log(), "changed": changed})


def _line_log():
    return [
        {"id": row.id, "created_at": row.created_at, "detail": row.detail,
         "actor_name": (row.actor.get_full_name() or row.actor.username) if row.actor else "—"}
        for row in LineChange.objects.select_related("actor")[:50]
    ]


class SegmentFareChangeViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Journal des modifications de prix de tronçon, en lecture seule, administrateur uniquement."""

    queryset = SegmentFareChange.objects.select_related("fare__start__location", "fare__end__location", "changed_by")
    serializer_class = SegmentFareChangeSerializer
    permission_classes = [admin_or("troncons")]


class BusPositionView(APIView):
    """Dernières arrivées confirmées par les contrôleurs : c'est la notification de l'agence."""

    permission_classes = [admin_or("dashboard")]

    def get(self, request):
        arrivals = TripStopArrival.objects.select_related("trip__route__origin", "trip__route__destination", "location", "confirmed_by")[:30]
        return Response(
            [
                {
                    "id": arrival.id,
                    "route": str(arrival.trip.route),
                    "departure_at": arrival.trip.departure_at,
                    "stop": arrival.location.name,
                    "final": arrival.location_id == arrival.trip.route.destination_id,
                    "confirmed_at": arrival.confirmed_at,
                    "confirmed_by": (arrival.confirmed_by.get_full_name() or arrival.confirmed_by.username) if arrival.confirmed_by else "",
                }
                for arrival in arrivals
            ]
        )


class AgencyProfileView(APIView):
    """Page « Agence et taxes » : informations de l'agence, administrateur uniquement, chaque modification journalisée."""

    permission_classes = [admin_or("agence")]

    def get(self, request):
        return Response(AgencyProfileSerializer(AgencyProfile.current()).data)

    @transaction.atomic
    def patch(self, request):
        profile = AgencyProfile.objects.select_for_update().get(pk=AgencyProfile.current().pk)
        before = {field: getattr(profile, field) for field in AgencyProfile.EDITABLE_FIELDS}
        serializer = AgencyProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        after = {**before, **serializer.validated_data}
        if after != before:
            serializer.save(updated_by=request.user)
            AgencySettingChange.objects.create(
                kind=AgencySettingChange.Kind.AGENCY,
                label="Informations de l'agence",
                old_value=before,
                new_value=after,
                changed_by=request.user,
            )
        return Response(AgencyProfileSerializer(profile).data)


class TaxViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Taxes des billets : administrateur uniquement, sans suppression (désactiver à la place), journalisées."""

    queryset = Tax.objects.all()
    serializer_class = TaxSerializer
    permission_classes = [admin_or("agence")]
    http_method_names = ["get", "post", "patch", "head", "options"]

    @staticmethod
    def _snapshot(tax):
        return {"name": tax.name, "rate": str(tax.rate), "active": tax.active, "included": tax.included}

    def perform_create(self, serializer):
        tax = serializer.save(updated_by=self.request.user)
        AgencySettingChange.objects.create(
            kind=AgencySettingChange.Kind.TAX,
            label=f"Taxe {tax.name}",
            old_value=None,
            new_value=self._snapshot(tax),
            changed_by=self.request.user,
        )

    def perform_update(self, serializer):
        before = self._snapshot(serializer.instance)
        tax = serializer.save(updated_by=self.request.user)
        after = self._snapshot(tax)
        if after != before:
            AgencySettingChange.objects.create(
                kind=AgencySettingChange.Kind.TAX,
                label=f"Taxe {tax.name}",
                old_value=before,
                new_value=after,
                changed_by=self.request.user,
            )


class AgencySettingChangeViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Journal de la page « Agence et taxes », en lecture seule, administrateur uniquement."""

    queryset = AgencySettingChange.objects.select_related("changed_by")
    serializer_class = AgencySettingChangeSerializer
    permission_classes = [admin_or("agence")]


class ManualTicketChangeViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Journal des statuts de billet forcés à la main, en lecture seule, administrateur uniquement."""

    queryset = (
        TicketStatusHistory.objects.filter(manual=True).select_related("ticket", "changed_by").order_by("-changed_at")
    )
    serializer_class = ManualTicketChangeSerializer
    permission_classes = [admin_or("billets")]


class PaymentIncidentViewSet(mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Incidents de paiement : liste et case « traité », réservés à l'administrateur. Ni création ni suppression."""

    queryset = PaymentIncident.objects.select_related("booking").all()
    serializer_class = PaymentIncidentSerializer
    permission_classes = [admin_or("paiements")]
    http_method_names = ["get", "patch", "head", "options"]


class UserViewSet(viewsets.ModelViewSet):
    """Équipe & rôles : personnel d'abord, puis clients ; recherche par nom ou identifiant ; journal des comptes."""

    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [IsAxisAdmin]
    http_method_names = ["get", "post", "patch", "head", "options"]

    @action(detail=True, methods=["get", "post"], url_path="grants")
    def grants(self, request, pk=None):
        """Droits d'un agent : onglets de /admin ouverts et actions retirées. Réservé à l'admin (Équipe & rôles)."""
        from . import grants

        user = self.get_object()
        if user.role not in {User.Role.COUNTER, User.Role.CONTROLLER}:
            raise ValidationError({"detail": "Les droits se règlent pour un guichetier ou un contrôleur."})
        if request.method == "POST":
            changes = request.data.get("changes")
            if not isinstance(changes, dict):
                raise ValidationError({"changes": "Liste des droits attendue."})
            grants.set_grants(user, changes, actor=request.user)
        return Response({
            **grants.summary(user),
            "all_tabs": [{"key": key, "label": label} for key, label in grants.TABS.items()],
            "all_actions": [{"key": key, "label": label} for key, label in grants.ACTIONS.items()],
            "history": [
                {"key": row.key, "allowed": row.allowed, "at": row.changed_at,
                 "by": (row.changed_by.get_full_name() or row.changed_by.username) if row.changed_by else ""}
                for row in user.grant_changes.select_related("changed_by")[:30]
            ],
        })

    def get_queryset(self):
        from django.db.models import Case, IntegerField, Value, When

        queryset = User.objects.annotate(
            staff_rank=Case(When(role=User.Role.CLIENT, then=Value(1)), default=Value(0), output_field=IntegerField())
        ).order_by("staff_rank", "-is_active", "role", "first_name", "last_name", "username")
        query = (self.request.query_params.get("search") or "").strip()
        if query:
            queryset = queryset.filter(
                Q(username__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query)
                | Q(email__icontains=query) | Q(phone__icontains=query)
            )
        return queryset

    def perform_create(self, serializer):
        user = serializer.save()
        if self.request.data.get("password"):
            # Mot de passe choisi par l'admin : provisoire, à changer à la première connexion.
            User.objects.filter(pk=user.pk).update(must_change_password=True)
        AccountChange.objects.create(target=user, actor=self.request.user, action=AccountChange.Action.CREATED, detail=user.get_role_display())

    def perform_update(self, serializer):
        user = serializer.instance
        old_role = user.role
        new_role = serializer.validated_data.get("role", old_role)
        if user.pk == self.request.user.pk and new_role != old_role:
            raise ValidationError({"role": "Vous ne pouvez pas changer votre propre rôle."})
        password_changed = "password" in serializer.validated_data
        contact_keys = ("first_name", "last_name", "phone", "email")
        before = {key: getattr(user, key) for key in contact_keys}
        user = serializer.save()
        if password_changed:
            PasswordAdminReset.objects.create(target=user, actor=self.request.user)
        changed = [key for key in contact_keys if before[key] != getattr(user, key)]
        if changed:
            labels = {"first_name": "prénom", "last_name": "nom", "phone": "téléphone", "email": "e-mail"}
            AccountChange.objects.create(
                target=user, actor=self.request.user, action=AccountChange.Action.UPDATED,
                detail=", ".join(labels[key] for key in changed),
            )
        if new_role != old_role:
            user.is_staff = user.role != User.Role.CLIENT
            user.save(update_fields=["is_staff"])
            # Nouveau rôle : les sessions ouvertes sont fermées, la prochaine connexion ouvre les bons écrans.
            password_reset.close_sessions(user)
            AccountChange.objects.create(
                target=user, actor=self.request.user, action=AccountChange.Action.ROLE,
                detail=f"{User.Role(old_role).label} → {user.get_role_display()}",
            )

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        """Le compte ne peut plus se connecter ; ses sessions sont fermées ; son historique est gardé."""
        user = self.get_object()
        if user.pk == request.user.pk:
            raise ValidationError({"detail": "Vous ne pouvez pas désactiver votre propre compte."})
        if user.is_active:
            user.is_active = False
            user.save(update_fields=["is_active"])
            password_reset.close_sessions(user)
            AccountChange.objects.create(target=user, actor=request.user, action=AccountChange.Action.DEACTIVATED)
        return Response(UserSerializer(user).data)

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        user = self.get_object()
        if not user.is_active:
            user.is_active = True
            user.save(update_fields=["is_active"])
            AccountChange.objects.create(target=user, actor=request.user, action=AccountChange.Action.ACTIVATED)
        return Response(UserSerializer(user).data)

    @action(detail=False, methods=["get"])
    def changes(self, request):
        rows = AccountChange.objects.select_related("target", "actor")[:200]
        return Response([
            {
                "id": row.id,
                "created_at": row.created_at,
                "action": row.action,
                "action_display": row.get_action_display(),
                "detail": row.detail,
                "target": row.target.username if row.target else "",
                "actor": row.actor.username if row.actor else "",
            }
            for row in rows
        ])

    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        """Personnel seulement : mot de passe provisoire, à changer à la première connexion ; journalisé, sessions fermées."""
        user = self.get_object()
        if user.role == User.Role.CLIENT:
            return Response(
                {"detail": "Pour un client, envoyez un lien de réinitialisation : il choisit lui-même son mot de passe."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        password = str(request.data.get("password") or "")
        try:
            validate_password(password, user)
        except DjangoValidationError as error:
            return Response({"password": error.messages}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            password_reset.change_password(user, password)
            User.objects.filter(pk=user.pk).update(must_change_password=True)
            PasswordAdminReset.objects.create(target=user, actor=request.user)
        return Response({"detail": f"Mot de passe provisoire de {user.username} enregistré : à changer à sa prochaine connexion."})

    @action(detail=True, methods=["post"], url_path="reset-link")
    def reset_link(self, request, pk=None):
        """Client : lien à usage unique ; le mot de passe n'est jamais vu par l'admin. Lien renvoyé si l'e-mail n'est pas parti."""
        user = self.get_object()
        if user.role != User.Role.CLIENT:
            return Response({"detail": "Le lien de réinitialisation est réservé aux comptes clients."}, status=status.HTTP_400_BAD_REQUEST)
        if not user.is_active:
            return Response({"detail": "Ce compte est désactivé : réactivez-le d'abord."}, status=status.HTTP_400_BAD_REQUEST)
        sent, url = password_reset.send_link(user, created_by=request.user)
        AccountChange.objects.create(
            target=user, actor=request.user, action=AccountChange.Action.UPDATED,
            detail="lien de réinitialisation du mot de passe " + ("envoyé par e-mail" if sent else "à transmettre (e-mail non envoyé)"),
        )
        if sent:
            return Response({"email_sent": True, "link": "", "detail": f"Lien envoyé à {user.email}."})
        if not url:
            return Response(
                {"email_sent": False, "link": "", "detail": "Lien impossible à créer : l'adresse du site (PUBLIC_WEB_URL) n'est pas configurée."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        reason = (
            "le client n'a pas d'e-mail" if not user.email
            else "son e-mail n'est pas vérifié" if not user.email_verified
            else "l'e-mail n'a pas pu être envoyé"
        )
        return Response({"email_sent": False, "link": url, "detail": f"Lien créé, mais {reason} : copiez-le et transmettez-le au client."})


def requested_day(request):
    """Jour demandé (?date=AAAA-MM-JJ) pour faire le point sur un jour passé ; aujourd'hui par défaut, jamais dans le futur."""
    raw = str(request.query_params.get("date") or "").strip()
    today = timezone.localdate()
    if not raw:
        return today
    try:
        day = datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError({"date": "Date invalide : choisissez un jour (AAAA-MM-JJ)."})
    if day > today:
        raise ValidationError({"date": "Choisissez aujourd'hui ou un jour passé."})
    return day


class CounterTicketSearchThrottle(SimpleRateThrottle):
    """Recherches de billet par agent du guichet."""

    scope = "counter_ticket_search"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}


def counter_ticket_matches(query, limit=20):
    """Billets d'une référence exacte ou d'un téléphone (fin du numéro, 6 chiffres au moins) ; None si la requête ne convient pas."""
    from django.db.models import F, Func, Value

    if not query:
        return None
    if re.fullmatch(r"(?i)AX-[A-Z0-9-]+", query):
        rows = Ticket.objects.filter(reference__iexact=query).select_related("trip", "seat", "booking")[:1]
        # Billet non payé : le guichet ne le retrouve pas (rien à envoyer ni à imprimer).
        return [ticket for ticket in rows if not ticket_is_unpaid(ticket)]
    phone = normalize_benin_phone(query)
    digits = phone[4:] if phone else re.sub(r"[\s.()-]", "", query)
    if not re.fullmatch(r"\d{6,}", digits):
        return None
    rows = (
        Ticket.objects.annotate(phone_digits=Func(F("passenger_phone"), Value(r"\D"), Value(""), Value("g"), function="regexp_replace"))
        .filter(phone_digits__endswith=digits)
        .exclude(status__in=[Ticket.Status.HELD, Ticket.Status.EXPIRED])
        .select_related("trip", "seat", "booking")
        .order_by("-created_at")[:limit]
    )
    return [ticket for ticket in rows if not ticket_is_unpaid(ticket)]


def mask_query(query):
    """Requête masquée pour le journal : seuls les 2 derniers caractères restent lisibles."""
    return "*" * max(0, len(query) - 2) + query[-2:]


class TicketViewSet(viewsets.ModelViewSet):
    queryset = Ticket.objects.select_related(
        "customer", "seat", "trip__route__origin", "trip__route__destination", "trip__vehicle"
    ).prefetch_related("status_history", "controls")
    serializer_class = TicketSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        release_expired_holds()
        queryset = super().get_queryset()
        if self.request.user.role == User.Role.CLIENT:
            queryset = queryset.filter(customer=self.request.user)
        trip = self.request.query_params.get("trip")
        if self.request.user.role == User.Role.CONTROLLER and not trip:
            return queryset.none()
        # Guichet : pas de liste de tous les billets (noms, téléphones) ; il cherche par référence ou téléphone
        # (counter-search) et vend par /staff/sales/. La consultation d'un billet précis reste possible.
        if self.request.user.role == User.Role.COUNTER and self.action == "list" and not trip:
            return queryset.none()
        if trip:
            queryset = queryset.filter(trip_id=trip)
        if self.request.user.role == User.Role.ADMIN and self.action == "list":
            bounds = _list_period(self.request)
            if bounds:
                queryset = queryset.filter(trip__departure_at__gte=bounds[0], trip__departure_at__lt=bounds[1])
            queryset = _status_filter(queryset, self.request, Ticket.Status)
        # Recherche de l'admin : référence, nom ou téléphone du passager.
        search = (self.request.query_params.get("q") or "").strip()
        if search and self.request.user.role == User.Role.ADMIN:
            queryset = queryset.filter(
                Q(reference__icontains=search)
                | Q(passenger_name__icontains=search)
                | Q(passenger_phone__icontains=search)
            )
        return queryset

    def get_throttles(self):
        if self.action == "counter_search":
            return [CounterTicketSearchThrottle()]
        return super().get_throttles()

    @action(detail=False, methods=["get"], url_path="counter-search")
    def counter_search(self, request):
        """
        Guichet : retrouver le billet d'un client par sa référence exacte ou son téléphone (complet ou ses 6 derniers
        chiffres au moins). Jamais de recherche par nom. Lecture seule : l'annulation reste à l'administrateur.
        """
        query = " ".join(str(request.query_params.get("q") or "").split())
        tickets = counter_ticket_matches(query)
        if tickets is None:
            raise ValidationError({"q": ["Saisissez la référence du billet (AX-…) ou le téléphone : au moins 6 chiffres."]})
        logger.info("Recherche de billet au guichet : agent %s, requête %s, %s résultat(s).", request.user.pk, mask_query(query), len(tickets))
        return Response(TicketSerializer(tickets, many=True, context={"request": request}).data)

    def get_permissions(self):
        # Les actions ayant leurs propres règles d'accès les gardent : cette méthode remplace
        # sinon celles déclarées sur l'action (défaut corrigé : scan et changement d'état ouverts à tout compte).
        if self.action == "validate_qr":
            return [IsControllerOrAdmin()]
        if self.action == "transition":
            return [admin_or("billets")()]
        if self.action == "counter_search":
            return [IsCounterOrAdmin()]
        # Vente et encaissement : client connecté (ses propres billets), guichet ou admin.
        if self.action in {"create", "pay"}:
            return [IsClientCounterOrAdmin()]
        if self.action in {"update", "partial_update", "destroy"}:
            return [admin_or("billets")()]
        return [IsAuthenticated()]

    def get_serializer_class(self):
        if self.action == "create":
            return TicketCreateSerializer
        if self.request.user.is_authenticated and self.request.user.role == User.Role.CONTROLLER:
            return ControllerTicketSerializer
        return TicketSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        
        if request.user.is_authenticated and request.user.role == User.Role.CLIENT:
            customer = request.user
            channel = Ticket.Channel.ONLINE
        elif request.user.is_authenticated and request.user.role in {User.Role.COUNTER, User.Role.ADMIN}:
            customer_id = request.data.get("customer")
            customer = User.objects.filter(pk=customer_id, role=User.Role.CLIENT).first() if customer_id else None
            channel = Ticket.Channel.COUNTER
        else:
            raise PermissionDenied("Ce rôle ne permet pas de vendre un billet.")
        try:
            b_point = data.get("boarding_point_id")
            if b_point is None:
                b_point = data.get("boarding_point")
            a_point = data.get("alighting_point_id")
            if a_point is None:
                a_point = data.get("alighting_point")
            terms = check_terms(request, data) if request.user.role == User.Role.CLIENT else ""
            ticket = reserve_ticket(
                trip=data["trip"],
                seat=data["seat"],
                customer=customer,
                passenger_name=data["passenger_name"],
                passenger_phone=data.get("passenger_phone", ""),
                channel=channel,
                origin=data.get("origin") or None,
                destination=data.get("destination") or None,
                boarding_point=b_point,
                alighting_point=a_point,
                # Un client achète en ligne : règles de vente en ligne ; le personnel vend tous les trajets.
                public_sale=request.user.role == User.Role.CLIENT,
                emergency_contact=check_emergency_contact(
                    data.get("emergency_contact"), request, staff=getattr(request.user, "is_axis_staff", False)
                ),
                expected_amount=data.get("expected_amount"),
            )
        except (DjangoValidationError, ImproperlyConfigured) as exc:
            raise service_validation_error(exc, staff=request.user.role in {User.Role.COUNTER, User.Role.ADMIN})
        record_terms(request, terms, ticket=ticket)
        return Response(TicketSerializer(ticket, context={"request": request}).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        ticket = self.get_object()
        payment_method = PaymentMethod.objects.filter(pk=request.data.get("payment_method")).first()
        if not payment_method:
            raise ValidationError({"payment_method": "Moyen de paiement introuvable."})
        actor = request.user if request.user.is_authenticated else None
        try:
            settlement = settle_ticket_payment(
                ticket,
                payment_method=payment_method,
                actor=actor,
                external_reference=request.data.get("external_reference", ""),
            )
        except DjangoValidationError as exc:
            raise service_validation_error(exc)
        if settlement.refund_due:
            return refund_due_response()
        return Response(
            {
                "ticket": TicketSerializer(settlement.target).data,
                "transaction": TransactionSerializer(settlement.transactions[0]).data,
            }
        )

    @action(detail=True, methods=["post"], permission_classes=[admin_or("billets")])
    def transition(self, request, pk=None):
        # Changement de statut forcé à la main : administrateur uniquement, inscrit au journal
        # (la vente passe par « pay » ou /staff/sales/, qui créent un paiement). Le motif est obligatoire.
        if not str(request.data.get("note", "")).strip():
            raise ValidationError({"note": "Indiquez le motif du changement."})
        try:
            ticket = transition_ticket(
                self.get_object(),
                request.data.get("status"),
                actor=request.user,
                note=request.data.get("note", ""),
                manual=True,
            )
        except DjangoValidationError as exc:
            raise service_validation_error(exc)
        return Response(TicketSerializer(ticket).data)

    @action(detail=False, methods=["post"], permission_classes=[IsControllerOrAdmin], url_path="validate-qr")
    def validate_qr(self, request):
        from . import grants as _grants

        _grants.require_action(request.user, "scanner")
        token_or_reference = request.data.get("qr_token") or request.data.get("reference")
        if request.data.get("reference") and not request.data.get("qr_token"):
            matched_ticket = Ticket.objects.filter(reference__iexact=str(request.data["reference"]).strip()).only("qr_token").first()
            if not matched_ticket:
                raise ValidationError({"reference": "Ticket introuvable."})
            token_or_reference = matched_ticket.qr_token
        expected_trip = None
        if request.data.get("trip"):
            expected_trip = Trip.objects.filter(pk=request.data["trip"]).first()
            if not expected_trip:
                raise ValidationError({"trip": "Voyage introuvable."})
        try:
            ticket, control = validate_ticket(
                qr_token=token_or_reference,
                controller=request.user,
                expected_trip=expected_trip,
                method=request.data.get("method", "QR"),
            )
        except DjangoValidationError as exc:
            state = getattr(exc, "report_state", None)
            if state:
                return Response({"detail": state["message"], "report": state}, status=status.HTTP_400_BAD_REQUEST)
            raise service_validation_error(exc)
        return Response({"ticket": self.get_serializer(ticket).data, "control_id": control.id})


class BookingViewSet(viewsets.ModelViewSet):
    queryset = Booking.objects.select_related(
        "customer",
        "trip__route__origin",
        "trip__route__destination",
        "trip__vehicle",
    ).prefetch_related(
        "passengers",
        "tickets__customer",
        "tickets__seat",
        "tickets__trip__route__origin",
        "tickets__trip__route__destination",
        "tickets__trip__vehicle",
        "tickets__status_history",
        "tickets__controls",
    )
    serializer_class = BookingSerializer

    def get_permissions(self):
        # Route interne : la réservation invitée n'existe que sur /api/v1/client/.
        if self.action in {"create", "pay"}:
            return [IsClientCounterOrAdmin()]
        if self.action in {"update", "partial_update", "destroy"}:
            return [admin_or("billets")()]
        return [IsAuthenticated()]

    def get_serializer_class(self):
        if self.action == "create":
            return BookingCreateSerializer
        return BookingSerializer

    def get_queryset(self):
        release_expired_holds()
        queryset = super().get_queryset()
        user = self.request.user
        if not user.is_authenticated:
            return queryset.none()
        if user.role == User.Role.CLIENT:
            queryset = queryset.filter(customer=user)
        elif not user.is_axis_staff:
            return queryset.none()
        status_param = self.request.query_params.get("status")
        if status_param:
            queryset = queryset.filter(status=status_param)
        return queryset

    def _guest_token(self):
        return self.request.headers.get("X-Booking-Token") or self.request.data.get("guest_token", "")

    def _assert_can_access(self, booking):
        user = self.request.user
        if user.is_authenticated and (booking.customer_id == user.id or user.is_axis_staff):
            return
        token = self._guest_token()
        if booking.guest_token_hash and token and hmac.compare_digest(
            booking.guest_token_hash,
            hash_guest_token(token),
        ):
            return
        raise PermissionDenied("Accès à la réservation refusé.")

    def get_object(self):
        booking = get_object_or_404(self.queryset, pk=self.kwargs["pk"])
        self._assert_can_access(booking)
        return booking

    def _serialized_booking(self, booking, request, **extra):
        payload = BookingSerializer(booking, context={"request": request}).data
        payload.update(extra)
        return payload

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = request.user
        customer = user if user.is_authenticated and user.role == User.Role.CLIENT else None
        try:
            b_point = data.get("boarding_point_id")
            if b_point is None:
                b_point = data.get("boarding_point")
            a_point = data.get("alighting_point_id")
            if a_point is None:
                a_point = data.get("alighting_point")
            if not (request.user.is_authenticated and request.user.is_axis_staff):
                from .booking_limits import check_online_booking_limits

                check_online_booking_limits(
                    customer=customer, contact_phone=data.get("contact_phone", ""), seats=len(data["passengers"])
                )
            staff_sale = request.user.is_authenticated and request.user.is_axis_staff
            terms = "" if staff_sale else check_terms(request, data)
            booking, guest_token = reserve_booking(
                trip=data["trip"],
                passengers=data["passengers"],
                customer=customer,
                contact_phone=data.get("contact_phone", ""),
                contact_email=data.get("contact_email", ""),
                origin=data.get("origin") or None,
                destination=data.get("destination") or None,
                boarding_point=b_point,
                alighting_point=a_point,
                # Un client achète en ligne : règles de vente en ligne ; le personnel vend tous les trajets.
                public_sale=not (request.user.is_authenticated and request.user.is_axis_staff),
                controller_sale=sells_front_seats(request.user),
                emergency_contact=check_emergency_contact(
                    data.get("emergency_contact"), request, staff=getattr(request.user, "is_axis_staff", False)
                ),
                expected_amount=data.get("expected_amount"),
            )
        except (DjangoValidationError, ImproperlyConfigured) as exc:
            raise service_validation_error(exc, staff=request.user.is_authenticated and request.user.role != User.Role.CLIENT)
        record_terms(request, terms, booking=booking)
        booking = self.queryset.get(pk=booking.pk)
        extra = {"guest_access_token": guest_token} if guest_token else {}
        return Response(
            self._serialized_booking(booking, request, **extra),
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        booking = self.get_object()
        payment_method = PaymentMethod.objects.filter(pk=request.data.get("payment_method"), active=True).first()
        if not payment_method:
            raise ValidationError({"payment_method": "Moyen de paiement introuvable ou inactif."})
        actor = request.user if request.user.is_authenticated else None
        try:
            settlement = settle_booking_payment(
                booking,
                payment_method=payment_method,
                actor=actor,
                external_reference=request.data.get("external_reference", ""),
            )
        except DjangoValidationError as exc:
            raise service_validation_error(exc)
        if settlement.refund_due:
            return refund_due_response()
        booking = self.queryset.get(pk=booking.pk)
        transactions = TransactionSerializer(
            settlement.transactions, many=True, context={"request": request}
        ).data
        return Response({"booking": self._serialized_booking(booking, request), "transactions": transactions})


STAFF_SALE_MAX_TICKETS = 8


def staff_sale_passengers(data, trip, buyer_name):
    """
    Billets d'une vente au guichet ou à bord : un billet (« seat » facultatif) ou plusieurs (« passengers » :
    siège facultatif et nom). Sans siège, le serveur en attribue un libre (jamais une place du contrôleur pour
    un autre vendeur). Un nom laissé vide prend celui de l'acheteur : plusieurs billets peuvent porter le même nom.
    """
    phone = str(data.get("passenger_phone") or "").strip()
    rows = data.get("passengers")
    if rows in (None, "", []):
        rows = [{"seat": data.get("seat"), "full_name": buyer_name}]
    if not isinstance(rows, list) or not 1 <= len(rows) <= STAFF_SALE_MAX_TICKETS:
        raise ValidationError({"passengers": f"De 1 à {STAFF_SALE_MAX_TICKETS} billets par vente."})
    seen, passengers = set(), []
    for row in rows:
        if not isinstance(row, dict):
            raise ValidationError({"passengers": "Billet mal décrit."})
        seat_id, seat = row.get("seat"), None
        if seat_id not in (None, ""):
            if not str(seat_id).isdigit():
                raise ValidationError({"seat": "Siège introuvable pour ce départ."})
            if str(seat_id) in seen:
                raise ValidationError({"seat": "Un même siège ne peut pas être vendu deux fois dans la vente."})
            seen.add(str(seat_id))
            seat = Seat.objects.filter(pk=seat_id, trip=trip).first()
            if not seat:
                raise ValidationError({"seat": "Siège introuvable pour ce départ."})
        name = " ".join(str(row.get("full_name") or "").split())[:160] or buyer_name
        passengers.append({"full_name": name, "phone": phone, "seat": seat})
    return passengers


def staff_boarding_point(location, typed, role_label):
    """
    Lieu d'embarquement ou de débarquement tapé par l'agent : celui de la liste s'il existe déjà (sans tenir
    compte des majuscules), sinon un nouveau lieu actif de la ville, proposé ensuite à tous. Un lieu désactivé
    dans /admin n'est jamais réactivé ici.
    """
    if location is None:
        raise ValidationError(f"Ville de {role_label} introuvable.")
    name = " ".join(str(typed or "").split())
    if not 2 <= len(name) <= 160:
        raise ValidationError(f"Lieu de {role_label} : de 2 à 160 caractères.")
    point = BoardingPoint.objects.filter(location=location, name__iexact=name).first()
    if point is None:
        last = BoardingPoint.objects.filter(location=location).order_by("-order").first()
        point, _ = BoardingPoint.objects.get_or_create(
            location=location, name=name, defaults={"order": (last.order + 1) if last else 1}
        )
    if not point.active:
        raise ValidationError(f"Le lieu « {point.name} » est désactivé dans l'administration : choisissez-en un autre.")
    return point


class ParcelSearchThrottle(SimpleRateThrottle):
    """Recherches de colis par agent du guichet."""

    scope = "parcel_search"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}


class ParcelViewSet(viewsets.ModelViewSet):
    queryset = Parcel.objects.select_related(
        "customer", "origin", "destination", "trip__route__origin", "trip__route__destination", "trip__vehicle"
    ).prefetch_related("status_history")
    serializer_class = ParcelSerializer
    permission_classes = [IsClientCounterOrAdmin]

    def get_permissions(self):
        # Le client ne crée jamais de colis : l'agence (guichet ou admin) l'enregistre.
        if self.action in {"create", "update", "partial_update", "destroy", "transition", "counter_step"}:
            return [IsCounterOrAdmin()]
        # Encaissement et ticket : personnel (agence ou embarquement) seulement, jamais le client.
        # Recherche : tout le personnel (décision d'Eddy, 18/12/2026) ; noter une étape reste au guichet et à l'admin.
        if self.action in {"pay", "verify", "parcel_receipt", "counter_search"}:
            return [IsOperationsStaff()]
        return [IsClientCounterOrAdmin()]

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.user.role == User.Role.CLIENT:
            queryset = queryset.filter(customer=self.request.user)
        tracking = self.request.query_params.get("tracking_number")
        if tracking:
            return queryset.filter(tracking_number=tracking)
        # Guichet : liste limitée aux colis encore à traiter (ni retirés ni annulés).
        if self.request.user.role == User.Role.COUNTER and self.action == "list":
            queryset = queryset.exclude(status__in=[Parcel.Status.PICKED_UP, Parcel.Status.CANCELLED])
        if self.request.user.role == User.Role.ADMIN and self.action == "list":
            bounds = _list_period(self.request)
            if bounds:
                # Colis du jour : départ du bus ce jour-là ; un colis sans départ affecté compte au jour de son enregistrement.
                queryset = queryset.filter(
                    Q(trip__departure_at__gte=bounds[0], trip__departure_at__lt=bounds[1])
                    | Q(trip__isnull=True, created_at__gte=bounds[0], created_at__lt=bounds[1])
                )
            queryset = _status_filter(queryset, self.request, Parcel.Status)
        return queryset

    def perform_create(self, serializer):
        from . import grants as _grants

        _grants.require_action(self.request.user, "colis_enregistrer")
        is_client = self.request.user.role == User.Role.CLIENT
        parcel = serializer.save(
            customer=self.request.user if is_client else None,
            channel=Ticket.Channel.ONLINE if is_client else Ticket.Channel.COUNTER,
        )
        ParcelStatusHistory.objects.create(
            parcel=parcel, to_status=Parcel.Status.REGISTERED, changed_by=self.request.user
        )

    @action(detail=True, methods=["post"], permission_classes=[IsOperationsStaff])
    def pay(self, request, pk=None):
        """Encaisse le colis : espèces (attestées par l'agent) ou Mobile Money (page de paiement ouverte)."""
        from . import parcel_payments

        parcel = self.get_object()
        method = PaymentMethod.objects.filter(pk=request.data.get("payment_method"), active=True).first()
        if not method:
            raise ValidationError({"payment_method": "Moyen de paiement introuvable ou inactif."})
        try:
            if method.code.upper() in ONLINE_PROVIDERS:
                checkout = parcel_payments.start_mobile_money(parcel, payment_method=method, actor=request.user)
                return Response({"checkout": checkout, "receipt": parcel_payments.receipt(parcel)})
            from . import grants as _grants

            _grants.require_action(request.user, "especes")
            parcel_payments.pay_in_cash(parcel, payment_method=method, actor=request.user)
        except DjangoValidationError as exc:
            raise service_validation_error(exc, staff=True)
        parcel.refresh_from_db()
        return Response({"checkout": None, "receipt": parcel_payments.receipt(parcel)})

    @action(detail=True, methods=["post"], permission_classes=[IsOperationsStaff])
    def verify(self, request, pk=None):
        from . import parcel_payments

        parcel = self.get_object()
        try:
            parcel_payments.verify_mobile_money(parcel, actor=request.user)
        except DjangoValidationError as exc:
            raise service_validation_error(exc, staff=True)
        return Response({"receipt": parcel_payments.receipt(parcel)})

    @action(detail=True, methods=["get"], url_path="receipt", permission_classes=[IsOperationsStaff])
    def parcel_receipt(self, request, pk=None):
        from . import parcel_payments

        return Response(parcel_payments.receipt(self.get_object()))

    def get_throttles(self):
        if self.action == "counter_search":
            return [ParcelSearchThrottle()]
        return super().get_throttles()

    @action(detail=False, methods=["get"], url_path="counter-search")
    def counter_search(self, request):
        """Guichet : retrouver un colis de n'importe quelle ville, même retiré, par code, téléphone ou nom."""
        from . import parcel_desk

        query = " ".join(str(request.query_params.get("q") or "").split())[:160]
        rows = parcel_desk.search(query)
        if rows is None:
            raise ValidationError({"q": ["Saisissez le code du colis (AX-COL-…), un téléphone (6 chiffres au moins) ou un nom (3 lettres au moins)."]})
        logger.info("Recherche de colis au guichet : agent %s, requête %s, %s résultat(s).", request.user.pk, mask_query(query), len(rows))
        return Response([parcel_desk.describe(row) for row in rows])

    @action(detail=True, methods=["post"], url_path="counter-step")
    def counter_step(self, request, pk=None):
        """Guichet : colis chargé, arrivé ou remis. Les règles sont dans `parcel_desk.advance`."""
        from . import parcel_desk

        try:
            parcel = parcel_desk.advance(
                self.get_object(), request.data.get("action"), actor=request.user,
                trip_id=request.data.get("trip"), identity=request.data.get("identity", ""),
            )
        except DjangoValidationError as exc:
            raise ValidationError({"detail": " ".join(exc.messages)})
        return Response(parcel_desk.describe(parcel))

    @action(detail=True, methods=["post"], permission_classes=[IsCounterOrAdmin])
    def price(self, request, pk=None):
        """Gros colis : l'agence fixe le prix ; l'ancien et le nouveau montant restent à l'historique."""
        parcel = self.get_object()
        amount = str(request.data.get("amount") or "")
        if not amount.isdigit() or int(amount) <= 0:
            raise ValidationError({"amount": "Saisissez un prix entier en FCFA, supérieur à zéro."})
        old = parcel.amount
        parcel.amount = int(amount)
        parcel.save(update_fields=["amount", "updated_at"])
        ParcelStatusHistory.objects.create(
            parcel=parcel, from_status=parcel.status, to_status=parcel.status, changed_by=request.user,
            note=f"Prix : {old} → {amount} FCFA",
        )
        return Response(ParcelSerializer(parcel).data)

    @action(detail=True, methods=["post"], permission_classes=[IsCounterOrAdmin])
    def transition(self, request, pk=None):
        parcel = self.get_object()
        if request.data.get("status") == Parcel.Status.CANCELLED:
            # Annulation : administrateur seulement, avec motif, inscrite à l'historique du colis.
            from . import grants

            if not grants.has_tab(request.user, "colis"):
                raise PermissionDenied("Seul un administrateur (ou un agent avec l’onglet Colis) peut annuler un colis.")
            if not str(request.data.get("note", "")).strip():
                raise ValidationError({"note": "Indiquez le motif de l'annulation."})
        elif not parcel_payments.is_paid(parcel):
            raise ValidationError({"detail": parcel_payments.UNPAID_MESSAGE})
        if "trip" in request.data:
            parcel.trip_id = request.data.get("trip")
            parcel.save(update_fields=["trip", "updated_at"])
        if "pickup_recipient_identity" in request.data:
            parcel.pickup_recipient_identity = request.data["pickup_recipient_identity"]
            parcel.save(update_fields=["pickup_recipient_identity", "updated_at"])
        try:
            parcel = transition_parcel(
                parcel, request.data.get("status"), actor=request.user, note=request.data.get("note", "")
            )
        except DjangoValidationError as exc:
            raise service_validation_error(exc)
        return Response(ParcelSerializer(parcel).data)


class RentalZoneViewSet(viewsets.ModelViewSet):
    """Zones de circulation : lues par tous (actives seulement), gérées par l'admin ; jamais supprimées si utilisées."""

    queryset = RentalZone.objects.all()
    serializer_class = RentalZoneSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in {"list", "retrieve"}:
            return [AllowAny()]
        return [admin_or("locations")()]

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if user.is_authenticated and user.role == User.Role.ADMIN and self.request.query_params.get("all") == "true":
            return queryset
        return queryset.filter(active=True)


class RentalBookingViewSet(viewsets.ModelViewSet):
    """Demandes de location : le client demande, l'admin gère (« manage », journalisé) ; jamais de suppression."""

    queryset = RentalBooking.objects.select_related("vehicle__base_location", "customer")
    serializer_class = RentalBookingSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "head", "options"]

    @action(detail=True, methods=["post"], permission_classes=[admin_or("locations")])
    def manage(self, request, pk=None):
        try:
            rental, changed = manage_rental(
                self.get_object(), actor=request.user, status=request.data.get("status") or None,
                total_amount=request.data.get("total_amount"), deposit_amount=request.data.get("deposit_amount"),
                note=str(request.data.get("note", "")),
            )
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages})
        return Response({**RentalBookingSerializer(rental, context={"request": request}).data, "changed": changed})

    @action(detail=False, methods=["get"], permission_classes=[admin_or("locations")])
    def changes(self, request):
        rows = RentalChange.objects.select_related("actor")[:100]
        return Response([
            {"id": row.id, "created_at": row.created_at, "detail": row.detail,
             "actor_name": (row.actor.get_full_name() or row.actor.username) if row.actor else "—"}
            for row in rows
        ])

    def get_permissions(self):
        if self.action == "create":
            return [IsClient()]
        if self.action in {"update", "partial_update", "destroy", "manage", "changes"}:
            # Avant : « manage » et « changes » retombaient sur « connecté » (un client gérait sa propre location).
            return [admin_or("locations")()]
        if self.action == "counter":
            return [IsCounterOrAdmin()]
        return [IsAuthenticated()]

    @action(detail=False, methods=["post"], permission_classes=[IsCounterOrAdmin])
    def counter(self, request):
        """
        Demande enregistrée au guichet pour un client présent : rattachée à son compte (retrouvé par téléphone),
        mêmes champs obligatoires que la demande en ligne ; journalisée avec l'agent. Ni véhicule ni prix modifiés.
        """
        phone = normalize_benin_phone(request.data.get("customer_phone"))
        if not phone:
            raise ValidationError({"customer_phone": "Numéro du client invalide : 10 chiffres commençant par 01."})
        matches = [user for user in accounts_with_phone(phone) if user.role == User.Role.CLIENT and user.is_active]
        if len(matches) != 1:
            raise ValidationError({"customer_phone": "Aucun compte client unique pour ce numéro : le client s'inscrit d'abord avec son téléphone."})
        data = {key: request.data.get(key) for key in (
            "vehicle", "starts_at", "ends_at", "with_driver", "renter_full_name", "cip_number", "licence_number", "zone",
        ) if key in request.data}
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        rental = serializer.save(customer=matches[0])
        RentalChange.objects.create(rental=rental, actor=request.user, detail="Demande enregistrée au guichet pour un client présent.")
        return Response(self.get_serializer(rental).data, status=status.HTTP_201_CREATED)

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.user.role == User.Role.CLIENT:
            return queryset.filter(customer=self.request.user)
        # Guichet : consultation des demandes encore ouvertes seulement ; numéros de pièces masqués (serializers.py).
        if self.request.user.role == User.Role.COUNTER:
            return queryset.filter(status__in=[RentalBooking.Status.REQUESTED, RentalBooking.Status.CONFIRMED, RentalBooking.Status.ACTIVE])
        if self.request.user.role == User.Role.ADMIN:
            if self.action == "list":
                bounds = _list_period(self.request)
                if bounds:
                    # Location du jour : en cours à un moment de la période.
                    queryset = queryset.filter(starts_at__lt=bounds[1], ends_at__gt=bounds[0])
                queryset = _status_filter(queryset, self.request, RentalBooking.Status)
            return queryset
        return queryset.none()

    def perform_create(self, serializer):
        serializer.save(customer=self.request.user)


class PaymentMethodViewSet(PublicReadAdminWriteMixin, viewsets.ModelViewSet):
    grant_tabs = ("tarifs",)  # onglet /admin qui donne le droit d'écrire
    """Moyens de paiement : libellé, état et frais modifiables par l'admin ; jamais supprimés ; chaque changement journalisé."""

    queryset = PaymentMethod.objects.all()
    serializer_class = PaymentMethodSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def perform_update(self, serializer):
        before = {key: getattr(serializer.instance, key) for key in ("label", "active", "fee_percentage")}
        method = serializer.save()
        changes = [f"{key} : {before[key]} → {getattr(method, key)}" for key in before if before[key] != getattr(method, key)]
        if changes:
            AccountChange.objects.create(
                actor=self.request.user, action=AccountChange.Action.PAYMENT, detail=f"{method.code} · {' ; '.join(changes)}"[:255]
            )

    def get_serializer_class(self):
        if self.action in {"list", "retrieve"} and not (
            self.request.user.is_authenticated and self.request.user.role == User.Role.ADMIN
        ):
            return PublicPaymentMethodSerializer
        return PaymentMethodSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == "list" and self.request.query_params.get("all") != "true":
            queryset = queryset.filter(active=True)
        return queryset


class TransactionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Transaction.objects.select_related("payment_method", "ticket", "parcel", "rental")
    serializer_class = TransactionSerializer
    permission_classes = [IsCounterOrAdmin]


def _report_period(request, *, default_start):
    """Bornes AAAA-MM-JJ de la requête ; par défaut du jour donné à aujourd'hui (heure du Bénin)."""
    start_raw = request.query_params.get("start")
    end_raw = request.query_params.get("end")
    try:
        start = datetime.fromisoformat(start_raw).date() if start_raw else default_start
        end = datetime.fromisoformat(end_raw).date() if end_raw else timezone.localdate()
    except ValueError as exc:
        raise ValidationError("Les dates doivent respecter le format AAAA-MM-JJ.") from exc
    if end < start:
        raise ValidationError("La date de fin doit être postérieure ou égale à la date de début.")
    return start, end


def _list_period(request):
    """Filtre « jour / période » des listes du personnel (?start=&end=, heure du Bénin) ; None = tous les jours."""
    if not request.query_params.get("start"):
        return None
    start, end = _report_period(request, default_start=timezone.localdate())
    if not request.query_params.get("end"):
        end = start
    return reporting.period_bounds(start, end)


def _status_filter(queryset, request, choices):
    status_value = (request.query_params.get("status") or "").strip()
    if not status_value:
        return queryset
    if status_value not in choices.values:
        raise ValidationError({"status": "Statut inconnu."})
    return queryset.filter(status=status_value)


class DashboardView(APIView):
    """
    Accueil administrateur. Sans paramètre : la période est aujourd'hui (heure du Bénin).
    Les définitions (billet vendu, scanné, encaissement brut, colis) sont dans `reporting.py`
    et partagées avec le bilan (onglet « Bilan global »), qui seul montre le cumul.
    """

    permission_classes = [admin_or("dashboard")]

    def get(self, request):
        today = timezone.localdate()
        start, end = _report_period(request, default_start=today)
        if not request.query_params.get("end"):
            end = start
        transactions = reporting.succeeded_transactions(start, end)
        channels = reporting.sold_tickets_by_channel(start, end)
        trips = Trip.objects.filter(departure_at__date__range=(start, end)).annotate(
            revenue=Sum("tickets__transactions__amount", filter=Q(tickets__transactions__status=Transaction.Status.SUCCEEDED)),
            sold=Count("tickets", filter=Q(tickets__status__in=reporting.SOLD_STATUSES), distinct=True),
            checked=Count("tickets", filter=Q(tickets__status__in=[Ticket.Status.CHECKED, Ticket.Status.COMPLETED]), distinct=True),
        )
        headline = reporting.headline(start, end)
        first, after = reporting.period_bounds(start, end)
        return Response(
            {
                "period": {"start": start, "end": end},
                "today": {"date": today, **reporting.headline(today, today)},
                "tickets": {
                    "sold": headline["tickets_sold"],
                    # Mêmes dates de référence que les cartes : vente datée par le paiement,
                    # annulation ou remboursement datés par le changement de statut.
                    "online": channels["online"],
                    "counter": channels["counter"],
                    "checked": headline["tickets_scanned"],
                    "refunded": headline["tickets_refunded"],
                    "cancelled_or_refunded": reporting.cancelled_or_refunded_tickets_count(start, end),
                },
                "parcels": list(
                    parcel_payments.only_paid(Parcel.objects.filter(created_at__date__range=(start, end)))
                    .values("status")
                    .annotate(count=Count("id"))
                    .order_by("status")
                ),
                "parcels_summary": headline["parcels"],
                # Colis du jour : départ du bus dans la période ; compteur à part pour ceux enregistrés.
                "parcels_day": {
                    "departing": parcel_payments.only_paid(Parcel.objects.filter(trip__departure_at__gte=first, trip__departure_at__lt=after))
                    .exclude(status=Parcel.Status.CANCELLED).count(),
                    "registered": parcel_payments.only_paid(Parcel.objects.filter(created_at__gte=first, created_at__lt=after)).count(),
                },
                # À traiter, quel que soit le jour : jamais masqué par le filtre de date.
                "to_handle": {
                    "parcels_awaiting_pickup": [
                        {"id": p.id, "tracking_number": parcel_payments.visible_number(p), "destination": p.destination.name, "status_display": p.get_status_display()}
                        for p in Parcel.objects.filter(status__in=[Parcel.Status.ARRIVED, Parcel.Status.READY_FOR_PICKUP])
                        .select_related("destination").order_by("updated_at")[:20]
                    ],
                    "parcels_awaiting_pickup_count": Parcel.objects.filter(
                        status__in=[Parcel.Status.ARRIVED, Parcel.Status.READY_FOR_PICKUP]
                    ).count(),
                    "rentals_active": [
                        {"id": r.id, "reference": r.reference, "vehicle": r.vehicle.name, "ends_at": r.ends_at}
                        for r in RentalBooking.objects.filter(status=RentalBooking.Status.ACTIVE).select_related("vehicle").order_by("ends_at")[:20]
                    ],
                    "rentals_active_count": RentalBooking.objects.filter(status=RentalBooking.Status.ACTIVE).count(),
                    "rentals_requested": [
                        {"id": r.id, "reference": r.reference, "vehicle": r.vehicle.name, "starts_at": r.starts_at}
                        for r in RentalBooking.objects.filter(status=RentalBooking.Status.REQUESTED).select_related("vehicle").order_by("starts_at")[:20]
                    ],
                    "rentals_requested_count": RentalBooking.objects.filter(status=RentalBooking.Status.REQUESTED).count(),
                },
                "revenue": {
                    "total": headline["gross_revenue"],
                    "by_payment_method": list(
                        transactions.values("payment_method__label").annotate(total=Sum("amount"))
                    ),
                },
                "trips": [
                    {
                        "id": trip.id,
                        "label": str(trip),
                        "sold": trip.sold,
                        "checked": trip.checked,
                        "capacity": trip.vehicle.capacity,
                        "revenue": trip.revenue or 0,
                    }
                    for trip in trips.select_related("route__origin", "route__destination", "vehicle")
                ],
            }
        )


class DashboardReportView(APIView):
    """Bilan global sur une période : mêmes définitions que l'accueil (`reporting.py`), administrateur seulement."""

    permission_classes = [admin_or("bilan")]

    def get(self, request):
        start, end = _report_period(request, default_start=reporting.default_report_start())
        return Response(
            {
                **reporting.report(start, end),
                "default_start": reporting.default_report_start(),
                # Premier jour connu : permet d'afficher le cumul global complet depuis le bilan.
                "all_time_start": reporting.all_time_start(),
            }
        )


class KKiaPayWebhookView(APIView):
    """KKiaPay n'est pas implémenté : le webhook refuse tout et n'émet jamais de billet."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        return Response(
            {"error": "Le paiement KKiaPay est désactivé."}, status=status.HTTP_503_SERVICE_UNAVAILABLE
        )


class FedaPayWebhookView(APIView):
    """
    Webhook FedaPay. La signature est obligatoire ; la transaction est ensuite revérifiée
    auprès de l'API FedaPay, et la réservation est déduite des données vérifiées, jamais de la requête.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        if not settings.FEDAPAY_WEBHOOK_SECRET:
            return Response({"error": "Webhook FedaPay non configuré."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        signature = request.headers.get("X-FEDAPAY-SIGNATURE", "")
        if not signature:
            return Response({"error": "Signature absente."}, status=status.HTTP_400_BAD_REQUEST)
        raw_body = request.body
        try:
            verify_fedapay_signature(
                raw_body,
                signature,
                settings.FEDAPAY_WEBHOOK_SECRET,
                tolerance=settings.FEDAPAY_WEBHOOK_TOLERANCE_SECONDS,
            )
        except DjangoValidationError:
            return Response({"error": "Signature invalide."}, status=status.HTTP_400_BAD_REQUEST)

        # À partir d'ici le message est authentique. Un refus définitif répond 200 (FedaPay désactive le webhook
        # après 10 essais sans réponse 2xx) et laisse une trace durable ; une erreur passagère répond 503
        # pour que FedaPay réessaie.
        try:
            event = json.loads(raw_body)
        except ValueError:
            return self._refused(reason="Corps du message illisible.")
        entity = event.get("entity") if isinstance(event, dict) else None
        if not isinstance(entity, dict) or entity.get("status") != "approved":
            return Response({"message": "Événement ignoré."}, status=status.HTTP_200_OK)
        event_name = event.get("name", "")
        transaction_id = entity.get("id")
        if not transaction_id:
            return self._refused(reason="Identifiant de transaction manquant.", event=event_name, entity=entity)

        try:
            settlement = settle_from_fedapay_webhook(transaction_id)
        except ProviderUnavailable as exc:
            return Response({"error": exc.messages}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except DatabaseError:
            return Response({"error": "Base de données indisponible."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except DjangoValidationError as exc:
            return self._refused(
                reason=" ".join(str(message) for message in exc.messages),
                event=event_name,
                entity=entity,
                proof=getattr(exc, "proof", None),
                booking=getattr(exc, "booking", None),
            )
        return Response(
            {
                "status": "REFUND_DUE" if settlement.refund_due else "SUCCESS",
                "booking_id": settlement.target.pk,
                "tickets_issued": len(settlement.tickets),
                "already_processed": not settlement.created,
            },
            status=status.HTTP_200_OK,
        )

    def _refused(self, *, reason, event="", entity=None, proof=None, booking=None):
        """Refus définitif d'un message authentique : enregistré pour l'administrateur, puis accusé de réception."""
        entity = entity or {}
        amount = proof.amount if proof else None
        if amount is None:
            try:
                amount = Decimal(str(entity.get("amount")))
            except (InvalidOperation, TypeError):
                amount = None
        currency = entity.get("currency")
        try:
            incident = record_payment_incident(
                source=PaymentIncident.Source.WEBHOOK,
                reason=reason,
                event=event,
                external_id=entity.get("id") or "",
                amount=amount,
                currency=proof.currency if proof else (currency.get("iso", "") if isinstance(currency, dict) else ""),
                verified=proof is not None,
                booking=booking,
            )
        except DatabaseError:
            # Sans trace durable, on ne prétend pas avoir traité : FedaPay réessaiera.
            return Response({"error": "Base de données indisponible."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"status": "REFUSED", "incident": incident.pk, "reason": reason}, status=status.HTTP_200_OK)


class StaffTicketViewSet(viewsets.GenericViewSet):
    """
    Gestion des billets par le staff (CONTROLLER ou ADMIN).
    Surface API : /api/v1/staff/
    """
    serializer_class = ControllerTicketSerializer
    permission_classes = [IsControllerOrAdmin]

    def get_queryset(self):
        # Le staff peut consulter tous les billets
        from .models import Ticket
        return Ticket.objects.select_related(
            "customer", "seat", "trip__route__origin",
            "trip__route__destination", "trip__vehicle"
        ).prefetch_related("status_history", "controls")

    @action(detail=False, methods=["post"])
    def validate(self, request):
        """
        Scanne et valide un billet via son QR code (qr_token).
        Accessible uniquement aux contrôleurs.
        """
        from . import grants as _grants

        _grants.require_action(request.user, "scanner")
        qr_token = request.data.get("qr_token")
        if not qr_token:
            return Response({"error": "Le paramètre 'qr_token' est requis."}, status=status.HTTP_400_BAD_REQUEST)

        # Le contrôleur peut optionnellement passer l'ID du trajet prévu pour vérifier que c'est le bon bus
        expected_trip_id = request.data.get("expected_trip_id")
        expected_trip = None
        if expected_trip_id:
            from .models import Trip
            try:
                expected_trip = Trip.objects.get(pk=expected_trip_id)
            except Trip.DoesNotExist:
                return Response({"error": "Le trajet attendu est introuvable."}, status=status.HTTP_400_BAD_REQUEST)

        from .services import validate_ticket
        from .models import TicketControl

        # Référence saisie ou collée à la main (« AX-… ») : l'application la propose, comme le site.
        method = TicketControl.Method.QR
        if str(qr_token).strip().upper().startswith("AX-"):
            method = TicketControl.Method.MANUAL
            qr_token = (
                Ticket.objects.filter(reference__iexact=str(qr_token).strip()).values_list("qr_token", flat=True).first()
            )
            if qr_token is None:
                return Response({"error": "Billet introuvable : vérifiez le code saisi."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            # actor = controller (request.user)
            ticket, control = validate_ticket(
                qr_token=qr_token,
                controller=request.user,
                expected_trip=expected_trip,
                method=method,
            )
        except DjangoValidationError as exc:
            # Retourne un 400 clair pour que l'app mobile lise l'erreur (Billet déjà scanné, etc.)
            payload = {"error": exc.messages if hasattr(exc, "messages") else str(exc)}
            # Billet raté : message seul et de quoi proposer le report.
            state = getattr(exc, "report_state", None)
            if state:
                payload = {"error": state["message"], "detail": state["message"], **state}
            return Response(payload, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            "status": "SUCCESS",
            "ticket": self.get_serializer(ticket).data,
            "control_id": control.pk,
            "message": "Billet validé avec succès."
        })

    @action(detail=False, methods=["post"], permission_classes=[IsCounterOrAdmin])
    def sell_counter(self, request):
        """
        Vente au guichet (COUNTER ou ADMIN) : le tarif vient de FareRule, l'encaissement
        passe par le même chemin que tout autre paiement et crée reçu + transaction.
        """
        passenger_name = str(request.data.get("passenger_name") or "").strip()
        if not request.data.get("trip_id") or not request.data.get("seat_id") or not passenger_name:
            raise ValidationError("trip_id, seat_id et passenger_name sont requis.")
        trip = Trip.objects.filter(pk=request.data.get("trip_id")).first()
        if not trip:
            raise ValidationError({"trip_id": "Trajet introuvable."})
        if trip.departure_at < timezone.now():
            raise ValidationError("Impossible de vendre un billet pour un trajet passé.")
        seat = Seat.objects.filter(pk=request.data.get("seat_id"), trip=trip).first()
        if not seat:
            raise ValidationError({"seat_id": "Siège introuvable pour ce trajet."})
        payment_method = PaymentMethod.objects.filter(pk=request.data.get("payment_method"), active=True).first()
        if not payment_method:
            raise ValidationError({"payment_method": "Moyen de paiement introuvable ou inactif."})

        origin = request.data.get("origin")
        destination = request.data.get("destination")
        boarding_point = request.data.get("boarding_point_id")
        if boarding_point is None:
            boarding_point = request.data.get("boarding_point")
        alighting_point = request.data.get("alighting_point_id")
        if alighting_point is None:
            alighting_point = request.data.get("alighting_point")

        try:
            with transaction.atomic():
                booking, _ = reserve_booking(
                    trip=trip,
                    passengers=[
                        {
                            "full_name": passenger_name,
                            "phone": str(request.data.get("passenger_phone") or ""),
                            "seat": seat,
                        }
                    ],
                    channel=Ticket.Channel.COUNTER,
                    origin=origin,
                    destination=destination,
                    boarding_point=boarding_point,
                    alighting_point=alighting_point,
                    sold_by=request.user,
                    emergency_contact=check_emergency_contact(request.data.get("emergency_contact"), request, staff=True),
                )
                settlement = settle_booking_payment(
                    booking,
                    payment_method=payment_method,
                    actor=request.user,
                    external_reference=request.data.get("external_reference", ""),
                )
        except (DjangoValidationError, ImproperlyConfigured) as exc:
            raise service_validation_error(exc, staff=True)
        ticket, payment = settlement.tickets[0], settlement.transactions[0]
        return Response(
            {
                "status": "SUCCESS",
                "ticket_reference": ticket.reference,
                "qr_token": str(ticket.qr_token),
                "amount": ticket.amount,
                "currency": ticket.currency,
                "transaction_reference": payment.reference,
            },
            status=status.HTTP_201_CREATED,
        )


_SALE_KEY_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class StaffSaleViewSet(viewsets.GenericViewSet):
    """
    Vente d'un billet par un agent (guichet, contrôleur, administrateur) depuis l'application staff.
    Surface API : /api/v1/staff/sales/

    Le serveur décide de tout : tarif lu en base, place tenue sous verrou, billet émis seulement après
    encaissement attesté (espèces) ou paiement vérifié auprès du prestataire (Mobile Money).
    Chaque vente porte une clé envoyée par l'application : un nouvel essai ne crée jamais de seconde réservation.
    """

    permission_classes = [IsOperationsStaff]
    queryset = Booking.objects.select_related("trip__route__origin", "trip__route__destination", "trip__vehicle")

    def _payload(self, booking, **extra):
        booking = Booking.objects.prefetch_related("passengers", "tickets__seat", "tickets__trip__route").get(pk=booking.pk)
        return {"booking": BookingSerializer(booking, context={"request": self.request}).data, **extra}

    def _own_sale(self, pk):
        """Une vente n'est accessible qu'à l'agent qui l'a faite (ou à un administrateur)."""
        booking = get_object_or_404(Booking, pk=pk, sold_by__isnull=False)
        if booking.sold_by_id != self.request.user.id and self.request.user.role != User.Role.ADMIN:
            raise PermissionDenied("Cette vente a été faite par un autre agent.")
        return booking

    def _payment_method(self, value):
        payment_method = PaymentMethod.objects.filter(pk=value, active=True).first()
        if not payment_method:
            raise ValidationError({"payment_method": "Moyen de paiement introuvable ou inactif."})
        return payment_method

    def _sellable_trips(self):
        release_expired_holds()
        trips = Trip.objects.select_related("route__origin", "route__destination", "vehicle").filter(
            route__active=True, status__in=[Trip.Status.SCHEDULED, Trip.Status.BOARDING]
        )
        today = timezone.localdate()
        # Contrôleur, guichet et admin (décision d'Eddy, 03/12/2026) : départs à venir, plus ceux du jour déjà partis (passagers des arrêts suivants,
        # décision transmise par Eddy). Un départ d'un jour passé, annulé ou terminé reste exclu.
        return trips.filter(Q(departure_at__gte=timezone.now()) | Q(departure_at__date=today))

    @action(detail=False, methods=["get"])
    def options(self, request):
        """Départs vendables par cet agent, avec places restantes et montant à encaisser par moyen de paiement."""
        methods = list(PaymentMethod.objects.filter(active=True).order_by("id"))
        methods = [
            method
            for method in methods
            if method.code.upper() != SIMULATION or (settings.DEBUG and settings.AXIS_PAYMENT_SIMULATION)
        ]
        trips = []
        rows = self._sellable_trips().order_by("departure_at")
        if request.user.role == User.Role.CONTROLLER and request.query_params.get("all") != "1":
            # Application publiée (une carte par trajet et par départ) : départs du jour et prochain jour de départ.
            # La nouvelle application (« all=1 ») choisit départ, arrivée puis date parmi tous les départs.
            today = timezone.localdate()
            upcoming = rows.filter(departure_at__date__gt=today).first()
            days = [today] + ([timezone.localdate(upcoming.departure_at)] if upcoming else [])
            rows = rows.filter(departure_at__date__in=days)
        for trip in rows:
            item = TripSerializer(trip, context={"request": request}).data
            try:
                fare = trip_fare(trip)
            except ImproperlyConfigured:
                # Aucun tarif en base : le départ est affiché mais non vendable, sans prix de repli.
                item["quotes"] = []
            else:
                target = SimpleNamespace(amount=fare.amount, currency=fare.currency)
                item["quotes"] = [
                    {**payment_quote(target, method), "online": method.code.upper() in ONLINE_PROVIDERS}
                    for method in methods
                ]
            # Départ du jour dont l'heure est passée : affiché « déjà parti » par le site et l'application.
            item["departed"] = trip.departure_at <= timezone.now()
            # Vente en route : tous les tronçons du départ dans le sens du bus ; sans tarif, pas de tronçon.
            item["arrivals"] = list(trip.stop_arrivals.values_list("location_id", flat=True))
            item["segments"] = []
            stops = trip.route.get_stops_sequence()
            for index, start in enumerate(stops):
                for end in stops[index + 1:]:
                    try:
                        fare = sale_fare(trip, start, end)
                    except SegmentFareMissing:
                        continue
                    target = SimpleNamespace(amount=fare.amount, currency=fare.currency)
                    item["segments"].append(
                        {
                            "origin_id": start.pk,
                            "origin": start.name,
                            "destination_id": end.pk,
                            "destination": end.name,
                            "quotes": [
                                {**payment_quote(target, method), "online": method.code.upper() in ONLINE_PROVIDERS}
                                for method in methods
                            ],
                        }
                    )
            trips.append(item)
        base = SystemSetting.objects.filter(key="parcel_base_price_fcfa").first()
        return Response({"trips": trips, "parcel_base_fcfa": base.value if base else None})

    @action(detail=False, methods=["get"], url_path="parcels")
    def parcels(self, request):
        """Colis enregistrés par cet agent, les plus récents d'abord ; avec ?date=AAAA-MM-JJ, ceux de ce jour-là."""
        history = ParcelStatusHistory.objects.filter(
            changed_by=self._point_agent(request), to_status=Parcel.Status.REGISTERED
        )
        if request.query_params.get("date"):
            history = history.filter(changed_at__date=requested_day(request))
        ids = history.values("parcel_id")
        # Colis non payé : listé pour reprendre l'encaissement, mais sans numéro ni photo (règle de l'agence).
        rows = (
            Parcel.objects.filter(pk__in=ids)
            .exclude(~Q(parcel_payments.paid_condition()) & Q(status=Parcel.Status.CANCELLED))
            .annotate(is_paid=parcel_payments.paid_condition())
            .select_related("origin", "destination").prefetch_related("photos")[:50]
        )
        return Response(
            [
                {
                    "id": parcel.pk,
                    "paid": parcel.is_paid,
                    "tracking_number": parcel.tracking_number if parcel.is_paid else "",
                    "route": f"{parcel.origin.name} → {parcel.destination.name}",
                    "description": parcel.description,
                    "status": parcel.get_status_display() if parcel.is_paid else "Paiement en attente",
                    "amount": parcel.amount,
                    "photos": [photo.url for photo in parcel.photos.all()] if parcel.is_paid else [],
                }
                for parcel in rows
            ]
        )

    def _parcel_trip(self, request, origin, destination):
        """
        Départ et destination du colis. Avec un départ (`trip`, app 1.0.2) : les deux arrêts sont sur son trajet,
        le départ avant la destination dans le sens du bus. Sans départ (app publiée) : deux villes actives distinctes.
        """
        if origin.pk == destination.pk:
            raise ValidationError({"destination": "Le départ et la destination du colis doivent être différents."})
        if not origin.active or not destination.active:
            raise ValidationError({"destination": "Cette ville n'est plus desservie : choisissez un autre arrêt."})
        trip_id = request.data.get("trip")
        if trip_id in (None, ""):
            return None
        trip = self._sellable_trips().filter(pk=trip_id).first() if str(trip_id).isdigit() else None
        if trip is None:
            raise ValidationError({"trip": "Ce départ n'est pas disponible pour cet agent."})
        sequence = [location.pk for location in trip.route.get_stops_sequence()]
        if origin.pk not in sequence or destination.pk not in sequence:
            raise ValidationError({"destination": f"Le trajet {trip.route.label} ne dessert pas ces deux arrêts."})
        if sequence.index(origin.pk) >= sequence.index(destination.pk):
            raise ValidationError({"destination": "Le départ du colis doit précéder sa destination sur le trajet du bus."})
        return trip

    @action(detail=False, methods=["post"], url_path="parcel")
    def parcel(self, request):
        """Colis enregistré par un agent : 1 à 3 photos, facultatives pour un excédent de bagage."""
        from . import grants as _grants

        _grants.require_action(request.user, "colis_enregistrer")
        photos = request.FILES.getlist("photos")
        kind = str(request.data.get("kind") or Parcel.Kind.SHIPMENT)
        if kind not in Parcel.Kind.values:
            raise ValidationError({"kind": "Type de colis inconnu."})
        data = {key: request.data.get(key) for key in (
            "sender_name", "sender_phone", "recipient_name", "recipient_phone", "origin", "destination", "description"
        )}
        excess = kind == Parcel.Kind.EXCESS_BAGGAGE
        # Photo facultative pour un excédent de bagage (décision d'Eddy, 19/12/2026), obligatoire pour un colis envoyé.
        if len(photos) > 3 or (not photos and not excess):
            raise ValidationError({"photos": "3 photos au plus." if excess else "Ajoutez 1 à 3 photos du colis."})
        if excess:
            # Excédent de bagage : le voyageur garde son bagage, il en est aussi le destinataire.
            data["recipient_name"], data["recipient_phone"] = data["sender_name"], data["sender_phone"]
            if request.data.get("amount") in (None, ""):
                raise ValidationError({"amount": "Saisissez le prix de l'excédent de bagage."})
        serializer = ParcelSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        # Prix fixé par la personne qui enregistre (hausse ou baisse) ; absent : prix de base de l'agence.
        typed_amount = request.data.get("amount")
        if typed_amount not in (None, ""):
            try:
                typed_amount = parse_fcfa_amount(typed_amount)
            except DjangoValidationError as exc:
                raise ValidationError({"amount": exc.messages})
        else:
            typed_amount = None
        trip = self._parcel_trip(request, serializer.validated_data["origin"], serializer.validated_data["destination"])
        # Envoi avant la transaction : une base ne doit pas rester verrouillée pendant un appel réseau.
        try:
            stored = [upload_parcel_photo(photo) for photo in photos]
        except DjangoValidationError as exc:
            raise service_validation_error(exc, staff=True)
        with transaction.atomic():
            # Prix de base réglé par l'admin ; sans réglage, l'agence le fixe ensuite.
            base = SystemSetting.objects.filter(key="parcel_base_price_fcfa").first()
            amount = typed_amount if typed_amount is not None else (base.value if base else None)
            parcel = serializer.save(channel=Ticket.Channel.COUNTER, amount=amount, trip=trip, kind=kind)
            ParcelPhoto.objects.bulk_create(
                ParcelPhoto(parcel=parcel, url=url, public_id=public_id) for url, public_id in stored
            )
            ParcelStatusHistory.objects.create(
                parcel=parcel, to_status=Parcel.Status.REGISTERED, changed_by=request.user
            )
        return Response(
            # « id » : l'application en a besoin pour encaisser le colis (/parcels/<id>/pay/).
            # Numéro et photos : envoyés seulement après paiement (reçu de /pay/ ou /verify/).
            {"id": parcel.pk, "tracking_number": "", "amount": parcel.amount, "photos": [], "paid": False},
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["post"])
    def arrival(self, request):
        """Le contrôleur confirme l'arrivée du bus à un arrêt : l'agence voit la position dans /admin."""
        trip = self._sellable_trips().filter(pk=request.data.get("trip")).first()
        if not trip:
            raise ValidationError({"trip": "Ce départ n'est pas en cours pour cet agent."})
        stop = request.data.get("stop")
        if not str(stop).isdigit():
            raise ValidationError({"stop": "Arrêt requis."})
        try:
            arrival = confirm_trip_arrival(trip, int(stop), actor=request.user)
        except DjangoValidationError as exc:
            raise service_validation_error(exc, staff=True)
        # Avertissement : un arrêt situé plus loin sur la ligne est déjà confirmé.
        sequence = [location.pk for location in trip.route.get_stops_sequence()]
        position = sequence.index(arrival.location_id)
        further = trip.stop_arrivals.filter(location_id__in=sequence[position + 1:]).select_related("location").first()
        warning = f"Attention : l'arrivée à {further.location.name}, plus loin sur la ligne, est déjà confirmée." if further else ""
        return Response({"stop": arrival.location.name, "confirmed_at": arrival.confirmed_at, "warning": warning})

    @action(detail=False, methods=["get"])
    def today(self, request):
        """
        Billets vendus aujourd'hui (ou le jour ?date=AAAA-MM-JJ), en lecture seule : l'agent voit ses propres ventes,
        l'administrateur toutes. Seuls les billets payés (ou déjà contrôlés) apparaissent.
        """
        day = requested_day(request)
        tickets = (
            Ticket.objects.filter(
                booking__sold_by__isnull=False,
                booking__created_at__date=day,
                status__in=[Ticket.Status.PAID, Ticket.Status.ISSUED, Ticket.Status.CHECKED, Ticket.Status.COMPLETED],
            )
            .select_related("seat", "trip", "origin", "destination", "trip__route__origin", "trip__route__destination", "booking__sold_by")
            .order_by("-booking__created_at", "-pk")
        )
        # L'agent : ses ventes. L'administrateur : toutes, ou celles d'un seul agent avec « ?agent=<id> ».
        if request.user.role != User.Role.ADMIN or request.query_params.get("agent"):
            tickets = tickets.filter(booking__sold_by=self._point_agent(request))
        tickets = tickets.prefetch_related(
            Prefetch(
                "transactions", to_attr="paid_with",
                queryset=Transaction.objects.filter(status=Transaction.Status.SUCCEEDED).select_related("payment_method"),
            )
        )
        rows = []
        for ticket in tickets[:300]:
            origin = ticket.origin or ticket.trip.route.origin
            destination = ticket.destination or ticket.trip.route.destination
            seller = ticket.booking.sold_by
            rows.append({
                "id": ticket.pk,
                "reference": ticket.reference,
                "route": f"{origin.name} → {destination.name}",
                "departure_at": ticket.trip.departure_at,
                "seat": ticket.seat.number,
                "passenger_name": ticket.passenger_name,
                "passenger_phone": ticket.passenger_phone,
                "whatsapp_number": ticket_whatsapp_number(ticket),
                "amount_fcfa": int(ticket.amount),
                "status": ticket.status,
                "status_display": ticket.get_status_display(),
                "payment": ", ".join(dict.fromkeys(row.payment_method.label for row in ticket.paid_with)),
                "sold_at": ticket.booking.created_at,
                "sold_by_name": (seller.get_full_name() or seller.username) if seller else "",
                "public_url": public_ticket_url(ticket),
                # Bouton « Annuler (erreur) » : indication seulement, le serveur redécide à l'annulation.
                "can_void": can_void(ticket, request.user),
            })
        return Response(rows)

    @action(detail=False, methods=["post"], url_path="void")
    def void(self, request):
        """Vente faite par erreur, payée en espèces : billet annulé, place libérée, espèces retirées (sale_void.py)."""
        from . import grants as _grants

        _grants.require_action(request.user, "annuler_vente")
        ticket_id = str(request.data.get("ticket", "")).strip()
        if not ticket_id.isdigit():
            raise ValidationError({"ticket": "Billet introuvable."})
        try:
            ticket = void_sale_ticket(int(ticket_id), actor=request.user, note=request.data.get("note", ""))
        except DjangoValidationError as exc:
            raise service_validation_error(exc)
        return Response({"id": ticket.pk, "reference": ticket.reference, "status": ticket.status, "status_display": ticket.get_status_display()})

    @staticmethod
    def _point_agent(request):
        """L'agent dont on regarde la journée : soi-même ; l'administrateur peut en choisir un (« ?agent=<id> »)."""
        agent = request.query_params.get("agent")
        if not agent or request.user.role != User.Role.ADMIN:
            return request.user
        found = User.objects.exclude(role=User.Role.CLIENT).filter(pk=agent).first() if str(agent).isdigit() else None
        if found is None:
            raise ValidationError({"agent": "Agent inconnu."})
        return found

    @staticmethod
    def _day_point(user, today):
        """Point d'un agent pour un jour (heure du Bénin) : mêmes chiffres pour lui et pour l'administrateur."""
        sold = Transaction.objects.filter(
            ticket__booking__sold_by=user, status=Transaction.Status.SUCCEEDED, created_at__date=today
        ).select_related("payment_method")
        mobile_money = sum(
            (payment.amount for payment in sold if payment.payment_method.code.upper() in ONLINE_PROVIDERS), Decimal("0")
        )
        # Mêmes espèces que la clôture de caisse, pour la journée.
        cash = cash_closing.cash_breakdown(user, *cash_closing.day_bounds(today))
        return {
            "scanned_tickets": TicketControl.objects.filter(
                controller=user, controlled_at__date=today, result=TicketControl.Result.ACCEPTED
            ).count(),
            "sold_tickets": sold.values("ticket").distinct().count(),
            # Colis distincts : la ligne « Payé » de l'historique ne compte pas une seconde fois.
            "parcels": parcel_payments.only_paid(ParcelStatusHistory.objects.filter(
                changed_by=user, changed_at__date=today, to_status=Parcel.Status.REGISTERED
            ), prefix="parcel__").values("parcel").distinct().count(),
            "cash_fcfa": cash["total_fcfa"],
            "ticket_cash_fcfa": cash["tickets_fcfa"],
            "report_cash_fcfa": cash["reports_fcfa"],
            "parcel_cash_fcfa": cash["parcels_fcfa"],
            "mobile_money_fcfa": int(mobile_money),
            "date": today.isoformat(),
        }

    @action(detail=False, methods=["get"])
    def summary(self, request):
        """Activité du jour de l'agent connecté (ou du jour ?date=AAAA-MM-JJ) : calculée ici, jamais dans l'application."""
        return Response(self._day_point(request.user, requested_day(request)))

    @action(detail=False, methods=["get"])
    def points(self, request):
        """Point de tous les agents pour un jour (?date=AAAA-MM-JJ), administrateur seulement."""
        if getattr(request.user, "role", None) != User.Role.ADMIN:
            raise PermissionDenied("Réservé à l'administrateur.")
        today = requested_day(request)
        rows = []
        staff = User.objects.exclude(role=User.Role.CLIENT).order_by("username")
        for user in staff:
            point = self._day_point(user, today)
            if any(point[key] for key in ("sold_tickets", "parcels", "cash_fcfa", "mobile_money_fcfa", "scanned_tickets")):
                name = (user.get_full_name() or "").strip()
                rows.append({"agent": user.pk, "agent_name": name or user.username, "role": user.role, **point})
        return Response({"date": today.isoformat(), "agents": rows})

    @action(detail=False, methods=["post"])
    def sell(self, request):
        """
        Vend un billet. Espèces : l'agent atteste avoir reçu l'argent, le billet est émis tout de suite.
        Mobile Money : la place est tenue, la transaction est créée chez le prestataire ; le billet n'est émis
        qu'après vérification (action « verify »).
        Rejouer la même demande avec la même clé reprend la vente en cours au lieu d'en créer une autre.
        """
        key = str(request.data.get("idempotency_key") or "").strip()
        if not _SALE_KEY_PATTERN.match(key):
            raise ValidationError({"idempotency_key": "Clé de vente absente ou invalide."})
        # Espace d'où part la vente (/guichet, /controleur, /admin) : FedaPay y renvoie l'agent. Liste fixe.
        space = str(request.data.get("espace") or "").strip() or None
        if space is not None and space not in STAFF_RETURN_SPACES:
            raise ValidationError({"espace": "Espace inconnu."})
        payment_method = self._payment_method(request.data.get("payment_method"))
        online = payment_method.code.upper() in ONLINE_PROVIDERS
        # Droits réglés par l'admin : vendre, et encaisser en espèces (sans réglage : comme le rôle).
        from . import grants as _grants

        _grants.require_action(request.user, "vendre")
        if not online:
            _grants.require_action(request.user, "especes")

        booking = Booking.objects.filter(sold_by=request.user, idempotency_key=key).first()
        created = booking is None
        try:
            with transaction.atomic():
                if booking is None:
                    passenger_name = str(request.data.get("passenger_name") or "").strip()
                    if not passenger_name:
                        raise ValidationError({"passenger_name": "Le nom du passager est requis."})
                    trip_id = request.data.get("trip")
                    if not str(trip_id).isdigit():
                        raise ValidationError("Le départ et le siège sont requis.")
                    trip = self._sellable_trips().filter(pk=trip_id).first()
                    if not trip:
                        raise ValidationError({"trip": "Ce départ n'est pas vendable par cet agent."})
                    passengers = staff_sale_passengers(request.data, trip, passenger_name)
                    origin = request.data.get("origin")
                    destination = request.data.get("destination")
                    boarding_point = request.data.get("boarding_point_id")
                    if boarding_point is None:
                        boarding_point = request.data.get("boarding_point")
                    alighting_point = request.data.get("alighting_point_id")
                    if alighting_point is None:
                        alighting_point = request.data.get("alighting_point")
                    # Lieu tapé par l'agent (absent de la liste) : ajouté à la ville, puis proposé aux ventes suivantes.
                    if boarding_point in (None, "") and request.data.get("boarding_point_name"):
                        boarding_point = staff_boarding_point(
                            resolve_location(origin) if origin else trip.route.origin, request.data["boarding_point_name"], "embarquement"
                        )
                    if alighting_point in (None, "") and request.data.get("alighting_point_name"):
                        alighting_point = staff_boarding_point(
                            resolve_location(destination) if destination else trip.route.destination,
                            request.data["alighting_point_name"], "débarquement",
                        )
                    booking, _ = reserve_booking(
                        trip=trip,
                        passengers=passengers,
                        contact_phone=str(request.data.get("passenger_phone") or "").strip(),
                        channel=Ticket.Channel.COUNTER,
                        sold_by=request.user,
                        idempotency_key=key,
                        # Tout agent vend après l'heure : seuls les départs du jour passent _sellable_trips.
                        allow_departed=True,
                        controller_sale=sells_front_seats(request.user),
                        # Agence : siège occupé seulement sur le tronçon vendu (place libérée en route revendable).
                        share_seats=True,
                        emergency_contact=check_emergency_contact(request.data.get("emergency_contact"), request, staff=True),
                        origin=origin,
                        destination=destination,
                        boarding_point=boarding_point,
                        alighting_point=alighting_point,
                    )
                    # Facture normalisée : seulement si le client a donné son IFU (facultatif).
                    from apps.invoicing import services as invoicing

                    invoicing.record_request(booking, request.data)
                # Espèces : réservation et émission dans la même transaction, donc jamais de billet à moitié créé.
                if not online and booking.status == Booking.Status.HELD:
                    settle_booking_payment(booking, payment_method=payment_method, actor=request.user)
        except IntegrityError:
            # Deux envois simultanés de la même clé : le second reprend la vente créée par le premier.
            booking = Booking.objects.filter(sold_by=request.user, idempotency_key=key).first()
            if booking is None:
                raise ValidationError("Vente impossible, réessayez.")
            created = False
        except (DjangoValidationError, ImproperlyConfigured) as exc:
            raise service_validation_error(exc, staff=True)

        booking.refresh_from_db()
        checkout = None
        if online and booking.status == Booking.Status.HELD:
            try:
                checkout = create_checkout(booking, payment_method=payment_method, space=space)
            except DjangoValidationError as exc:
                # La place reste tenue : l'application réessaie avec la même clé, sans seconde réservation.
                return Response(
                    self._payload(booking, checkout=None, created=created, payment_error=" ".join(exc.messages)),
                    status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
                )
        return Response(
            self._payload(booking, checkout=checkout, created=created),
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        """Mobile Money : demande au serveur de vérifier le paiement auprès du prestataire et d'émettre le billet."""
        booking = self._own_sale(pk)
        payment_method = self._payment_method(request.data.get("payment_method"))
        if payment_method.code.upper() not in ONLINE_PROVIDERS:
            raise ValidationError({"payment_method": "La vérification ne concerne que les paiements en ligne."})
        try:
            settlement = settle_booking_payment(
                booking,
                payment_method=payment_method,
                actor=request.user,
                external_reference=request.data.get("external_reference", ""),
                source=PaymentReceipt.Source.COUNTER,
            )
        except DjangoValidationError as exc:
            raise service_validation_error(exc)
        if settlement.refund_due:
            return refund_due_response()
        return Response(self._payload(booking))

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """Annule une vente non payée et libère la place."""
        booking = self._own_sale(pk)
        try:
            booking, cancelled = cancel_held_booking(booking, actor=request.user)
        except DjangoValidationError as exc:
            raise service_validation_error(exc)
        return Response(self._payload(booking, cancelled=cancelled))

    @action(detail=False, methods=["get"])
    def pending(self, request):
        """
        Ventes Mobile Money de l'agent encore en attente de paiement (onglet fermé, paiement abandonné) :
        la place est encore tenue. Avec la dernière transaction créée, pour « Vérifier » sans la retrouver.
        """
        release_expired_holds()
        bookings = (
            Booking.objects.filter(sold_by=request.user, status=Booking.Status.HELD)
            .prefetch_related("payment_attempts")
            .order_by("-created_at")[:20]
        )
        rows = []
        for booking in bookings:
            attempt = max(
                (item for item in booking.payment_attempts.all() if item.outcome == PaymentAttempt.Outcome.PENDING),
                key=lambda item: item.created_at,
                default=None,
            )
            if attempt is None:
                continue
            method = PaymentMethod.objects.filter(code__iexact=attempt.provider, active=True).first()
            if method is None:
                continue
            rows.append({**self._payload(booking), "transaction_id": attempt.external_id, "payment_method": method.pk})
        return Response(rows)

    def retrieve(self, request, pk=None):
        """État d'une vente (place tenue, payée, expirée)."""
        release_expired_holds()
        return Response(self._payload(self._own_sale(pk)))


class PublicTicketDetailView(APIView):
    """
    Vue publique non-authentifiée de consultation d'un billet via sa référence unique.
    GET /api/v1/client/tickets/public/<reference>/
    """
    permission_classes = [AllowAny]
    throttle_classes = [PublicTicketThrottle]

    def get(self, request, reference):
        ticket = get_object_or_404(
            Ticket.objects.select_related(
                "trip__route__origin",
                "trip__route__destination",
                "seat",
                "customer"
            ),
            reference__iexact=reference.strip()
        )
        # Billet jamais payé : même réponse qu'une référence inconnue.
        if ticket_is_unpaid(ticket):
            raise Http404
        serializer = PublicTicketDetailSerializer(ticket, context={"request": request})
        return Response(serializer.data)



class TicketLookupView(FrenchThrottleMixin, APIView):
    """
    « Retrouver mon billet » : référence + téléphone utilisé à l'achat (passager ou contact).
    Renvoie seulement la référence ; même refus que la référence existe ou non.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [TicketLookupAddressThrottle, TicketLookupReferenceThrottle]
    NOT_FOUND = "Aucun billet ne correspond à cette référence et à ce numéro."

    def post(self, request):
        from .booking_limits import normalize_phone

        reference = str(request.data.get("reference") or "").strip()
        phone = normalize_phone(request.data.get("phone"))
        ticket = Ticket.objects.select_related("booking").filter(reference__iexact=reference).first() if reference else None
        phones = set()
        if ticket is not None:
            phones = {normalize_phone(ticket.passenger_phone)}
            if ticket.booking_id:
                phones.add(normalize_phone(ticket.booking.contact_phone))
            phones.discard("")
        if not phone or phone not in phones:
            return Response({"detail": self.NOT_FOUND}, status=status.HTTP_404_NOT_FOUND)
        return Response({"reference": ticket.reference})


INVITATION_GROUPS = {User.Role.COUNTER: "Guichetier", User.Role.CONTROLLER: "Contrôleur", User.Role.ADMIN: "Superviseur"}
# Lien d'activation copiable seulement pour ces rôles ; un administrateur passe toujours par l'e-mail.
COPYABLE_INVITATION_ROLES = {User.Role.COUNTER, User.Role.CONTROLLER}


def _invitation_role(invitation):
    for role, name in INVITATION_GROUPS.items():
        if name == invitation.group.name:
            return role
    return User.Role.COUNTER


def _invitation_payload(invitation, *, email_sent=None, email_error=""):
    role = _invitation_role(invitation)
    if invitation.is_used:
        state, state_display = "USED", "Utilisée"
    elif invitation.expires_at <= timezone.now():
        state, state_display = "EXPIRED", "Expirée"
    else:
        state, state_display = "PENDING", "En attente"
    payload = {
        "id": invitation.id,
        "email": invitation.email,
        "first_name": invitation.first_name,
        "last_name": invitation.last_name,
        "role": role,
        "role_display": User.Role(role).label,
        "state": state,
        "state_display": state_display,
        "expires_at": invitation.expires_at,
        "created_at": invitation.created_at,
        "activation_url": invitation.activation_url() if role in COPYABLE_INVITATION_ROLES and state == "PENDING" else None,
    }
    if email_sent is not None:
        payload["email_sent"] = email_sent
        payload["email_error"] = email_error
    return payload


def _send_invitation(invitation):
    """Envoi de l'e-mail : un échec (SMTP absent) est renvoyé clairement, l'invitation reste valable."""
    try:
        invitation.send_invitation_email()
    except Exception:  # SMTP non configuré, refus du serveur d'e-mail, réseau…
        return False, "L’e-mail n’a pas pu être envoyé (messagerie non configurée ou indisponible)."
    return True, ""


class StaffInvitationViewSet(viewsets.GenericViewSet):
    """Invitations du personnel depuis /admin : création, liste et renvoi."""

    permission_classes = [IsAxisAdmin]
    queryset = StaffInvitation.objects.select_related("group")

    def list(self, request):
        return Response([_invitation_payload(item) for item in self.get_queryset()[:100]])

    def create(self, request):
        from datetime import timedelta

        from django.contrib.auth.models import Group
        from django.core.validators import validate_email

        email = str(request.data.get("email") or "").strip().lower()
        try:
            validate_email(email)
        except DjangoValidationError:
            raise ValidationError({"email": "Adresse e-mail invalide."})
        role = str(request.data.get("role") or "")
        if role not in INVITATION_GROUPS:
            raise ValidationError({"role": "Rôle attendu : guichetier, contrôleur ou administrateur."})
        if User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email), is_active=True).exclude(role=User.Role.CLIENT).exists():
            raise ValidationError({"email": "Un membre du personnel utilise déjà cette adresse."})
        group, _ = Group.objects.get_or_create(name=INVITATION_GROUPS[role])
        invitation = StaffInvitation.objects.create(
            email=email,
            first_name=str(request.data.get("first_name") or "").strip(),
            last_name=str(request.data.get("last_name") or "").strip(),
            group=group,
            invited_by=request.user,
            expires_at=timezone.now() + timedelta(hours=48),
        )
        sent, error = _send_invitation(invitation)
        AccountChange.objects.create(actor=request.user, action=AccountChange.Action.INVITED, detail=f"{email} ({User.Role(role).label})")
        return Response(_invitation_payload(invitation, email_sent=sent, email_error=error), status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def resend(self, request, pk=None):
        from datetime import timedelta

        invitation = self.get_object()
        if invitation.is_used:
            raise ValidationError({"detail": "Cette invitation a déjà été utilisée."})
        invitation.expires_at = timezone.now() + timedelta(hours=48)
        invitation.save(update_fields=["expires_at"])
        sent, error = _send_invitation(invitation)
        return Response(_invitation_payload(invitation, email_sent=sent, email_error=error))


class CashHandoverViewSet(viewsets.GenericViewSet):
    """
    Clôtures de caisse, gérées par l'administrateur qui reçoit les espèces.
    L'agent déclare son montant à l'admin ; le montant attendu n'apparaît qu'avec la clôture enregistrée.
    Ni modification ni suppression : une erreur se rattrape par une correction.
    """

    permission_classes = [admin_or("caisse")]
    queryset = CashHandover.objects.select_related("agent", "received_by", "corrects")

    @staticmethod
    def payload(row):
        name = lambda user: (user.get_full_name() or user.username) if user else ""
        return {
            "id": row.id, "agent": row.agent_id, "agent_name": name(row.agent), "period_start": row.period_start,
            "period_end": row.period_end, "expected_fcfa": row.expected_fcfa, "declared_fcfa": row.declared_fcfa,
            "difference_fcfa": row.difference_fcfa, "received_by_name": name(row.received_by),
            "corrects": row.corrects_id, "note": row.note, "created_at": row.created_at,            # Détail recalculé aujourd'hui ; le montant attendu enregistré, lui, ne change jamais.
            "breakdown": cash_closing.cash_breakdown(row.agent, row.period_start, row.period_end),
        }

    def list(self, request):
        rows = self.get_queryset()
        agent = request.query_params.get("agent")
        if agent:
            rows = rows.filter(agent_id=agent)
        return Response([self.payload(row) for row in rows[:200]])

    @action(detail=False, methods=["get"])
    def agents(self, request):
        """Agents à clôturer et début de leur période ; le montant attendu n'est pas donné avant la déclaration."""
        users = User.objects.filter(role__in=cash_closing.CLOSING_ROLES, is_active=True).order_by("username")
        return Response([
            {"id": user.pk, "name": user.get_full_name() or user.username, "role_display": user.get_role_display(),
             "period_start": cash_closing.period_start_for(user)}
            for user in users
        ])

    def create(self, request):
        agent = get_object_or_404(User, pk=request.data.get("agent"))
        try:
            row = cash_closing.close_cash(
                agent=agent, declared=request.data.get("declared_fcfa"), received_by=request.user, note=request.data.get("note", ""),
            )
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages})
        return Response(self.payload(row), status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def correct(self, request, pk=None):
        try:
            row = cash_closing.correct_cash(
                original=self.get_object(), declared=request.data.get("declared_fcfa"),
                received_by=request.user, note=request.data.get("note", ""),
            )
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages})
        return Response(self.payload(row), status=status.HTTP_201_CREATED)
