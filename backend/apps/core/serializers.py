from datetime import timedelta
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .password_reset import change_password
from .phone import whatsapp_number
from .models import (
    BoardingPoint,
    Booking,
    FareRule,
    FeatureFlag,
    Location,
    Parcel,
    ParcelStatusHistory,
    PaymentMethod,
    Passenger,
    RentalBooking,
    RentalZone,
    Route,
    Seat,
    SystemSetting,
    Ticket,
    TicketControl,
    TicketStatusHistory,
    Transaction,
    Trip,
    User,
    Vehicle,
    PaymentIncident,
    SegmentFare,
    SegmentFareChange,
    AgencyProfile,
    AgencySettingChange,
    PaymentReceipt,
    Tax,
    WeeklySchedule,
    RouteStop,
)
from .payments import ONLINE_PROVIDERS, payment_quote
from .sales_rules import controller_seat_ids, sells_front_seats, online_sale_info, ordinary_remaining, sale_fare
from .services import (
    resolve_location,
    SegmentFareMissing,
    boarding_lead_minutes,
    boarding_time,
    en_route_locations,
    rental_is_available,
    require_segment_fare,
    trip_fare,
)


def public_ticket_url(ticket):
    """Lien public du billet, ou chaîne vide tant que l'adresse du site n'est pas configurée."""
    base = (settings.PUBLIC_WEB_URL or "").rstrip("/")
    return f"{base}/t/{ticket.reference}" if base else ""


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)
    role_display = serializers.CharField(source="get_role_display", read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "phone", "role", "role_display", "is_active", "must_change_password", "email_verified", "photo_url", "password"]
        read_only_fields = ["is_active", "must_change_password", "email_verified", "photo_url"]

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        password = validated_data.pop("password", None)
        user = User(**validated_data)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.full_clean()
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        instance = super().update(instance, validated_data)
        if password:
            change_password(instance, password)
        return instance


# Liens de carte acceptés : https, Google Maps seulement (lien court ou adresse complète).
MAP_URL_MESSAGE = "Collez un lien Google Maps en https (maps.app.goo.gl, google.com/maps ou share.google)."


def clean_map_url(value):
    from urllib.parse import urlsplit

    value = (value or "").strip()
    if not value:
        return ""
    parts = urlsplit(value)
    host = (parts.hostname or "").lower()
    allowed = (
        host == "maps.app.goo.gl"
        or host == "share.google"
        or (host in {"google.com", "www.google.com"} and (parts.path == "/maps" or parts.path.startswith("/maps/")))
    )
    if parts.scheme != "https" or not allowed or parts.username or parts.password or parts.port:
        raise serializers.ValidationError(MAP_URL_MESSAGE)
    return value


class BoardingPointSerializer(serializers.ModelSerializer):
    location_name = serializers.CharField(source="location.name", read_only=True)
    # Champ texte : un seul message (clean_map_url) au lieu du « URL valide » générique.
    map_url = serializers.CharField(required=False, allow_blank=True, max_length=500)
    is_used = serializers.SerializerMethodField()

    class Meta:
        model = BoardingPoint
        fields = [
            "id",
            "location",
            "location_name",
            "name",
            "active",
            "order",
            "map_url",
            "is_used",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "location_name", "is_used", "created_at", "updated_at"]

    def validate_name(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("Le nom du point d'embarquement est obligatoire.")
        return value

    def validate_map_url(self, value):
        return clean_map_url(value)

    def get_is_used(self, obj):
        return (
            obj.bookings_as_boarding_point.exists()
            or obj.bookings_as_alighting_point.exists()
            or obj.tickets_as_boarding_point.exists()
            or obj.tickets_as_alighting_point.exists()
        )


def _active_boarding_points_payload(location):
    if not location:
        return []
    return [
        {"id": pt.id, "name": pt.name, "order": pt.order, "active": pt.active, "map_url": pt.map_url}
        for pt in location.boarding_points.filter(active=True).order_by("order", "name", "id")
    ]


class LocationSerializer(serializers.ModelSerializer):
    boarding_points = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = ["id", "name", "address", "active", "boarding_points", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def get_boarding_points(self, obj):
        return _active_boarding_points_payload(obj)


class RouteStopSerializer(serializers.ModelSerializer):
    location_id = serializers.IntegerField(source="location.id", read_only=True)
    name = serializers.CharField(source="location.name", read_only=True)

    class Meta:
        model = RouteStop
        fields = ["id", "position", "location_id", "name", "offset_minutes"]


class RouteSerializer(serializers.ModelSerializer):
    origin_detail = LocationSerializer(source="origin", read_only=True)
    destination_detail = LocationSerializer(source="destination", read_only=True)
    label = serializers.CharField(source="__str__", read_only=True)
    stops = serializers.SerializerMethodField()

    class Meta:
        model = Route
        fields = [
            "id",
            "origin",
            "destination",
            "origin_detail",
            "destination_detail",
            "label",
            "stops",
            "active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def get_stops(self, obj):
        seq = obj.get_stops_sequence()
        en_route = [
            {**point, "name": f"{point['name']} (en cours de route)"}
            for loc in en_route_locations(obj) for point in _active_boarding_points_payload(loc)
        ]
        return [
            {
                "id": loc.id,
                "name": loc.name,
                "position": idx + 1,
                # Au départ du bus : aussi les points des villes traversées (montée en cours de route).
                "boarding_points": _active_boarding_points_payload(loc) + (en_route if idx == 0 else []),
            }
            for idx, loc in enumerate(seq)
        ]

    def validate(self, attrs):
        if attrs.get("origin", getattr(self.instance, "origin", None)) == attrs.get(
            "destination", getattr(self.instance, "destination", None)
        ):
            raise serializers.ValidationError("L'origine et la destination doivent être différentes.")
        return attrs


class VehicleSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    state_display = serializers.CharField(source="get_state_display", read_only=True)
    base_location_detail = LocationSerializer(source="base_location", read_only=True)

    class Meta:
        model = Vehicle
        fields = "__all__"
        # Photo : envoyée par l'action « photo » (vérifiée et réduite côté serveur), jamais saisie à la main.
        read_only_fields = ["created_at", "updated_at", "photo_url", "photo_public_id"]

    def validate(self, attrs):
        # Une valeur inconnue se laisse vide ; zéro ou un négatif fausserait les places ou le prix d'une location.
        errors = {
            key: message
            for key, message in (
                ("capacity", "La capacité doit être un nombre supérieur à 0."),
                ("rental_daily_rate", "Le tarif doit être supérieur à 0 (vide s'il est inconnu)."),
                ("rental_daily_rate_with_driver", "Le tarif doit être supérieur à 0 (vide s'il est inconnu)."),
            )
            if attrs.get(key) is not None and attrs[key] <= 0
        }
        if errors:
            raise serializers.ValidationError(errors)
        instance = self.instance or Vehicle()
        for key, value in attrs.items():
            setattr(instance, key, value)
        instance.full_clean(exclude=["registration_number"] if not instance.registration_number else None)
        return attrs


class PublicVehicleSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    state_display = serializers.CharField(source="get_state_display", read_only=True)
    transmission_display = serializers.CharField(source="get_transmission_display", read_only=True)
    fuel_display = serializers.CharField(source="get_fuel_display", read_only=True)
    # Faux pour un véhicule indisponible ou en maintenance : affiché « Indisponible », non demandable.
    rentable = serializers.BooleanField(read_only=True)
    base_location_detail = LocationSerializer(source="base_location", read_only=True)

    class Meta:
        model = Vehicle
        fields = [
            "id",
            "category",
            "category_display",
            "name",
            "capacity",
            "state",
            "state_display",
            "base_location",
            "base_location_detail",
            "description",
            "rental_daily_rate",
            "driver_available",
            "rental_daily_rate_with_driver",
            "driver_required",
            "brand",
            "model_name",
            "transmission",
            "transmission_display",
            "fuel",
            "fuel_display",
            "photo_url",
            "rentable",
        ]


class FareRuleSerializer(serializers.ModelSerializer):
    route_detail = RouteSerializer(source="route", read_only=True)
    rule_type_display = serializers.CharField(source="get_rule_type_display", read_only=True)

    class Meta:
        model = FareRule
        fields = "__all__"
        read_only_fields = ["created_at", "updated_at"]

    def validate(self, attrs):
        if attrs.get("amount") is not None and attrs["amount"] <= 0:
            raise serializers.ValidationError({"amount": "Le montant doit être supérieur à 0."})
        instance = self.instance or FareRule()
        for key, value in attrs.items():
            setattr(instance, key, value)
        instance.full_clean(exclude=["route"] if not instance.route_id else None)
        return attrs


class SeatSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Seat
        fields = [
            "id",
            "trip",
            "number",
            "row",
            "column",
            "allowed_passenger_types",
            "status",
            "status_display",
            "hold_expires_at",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Places de l'agence encore libres : signalées au personnel, occupées aux yeux des clients.
        request = self.context.get("request")
        if instance.status == Seat.Status.AVAILABLE:
            cache = self.context.setdefault("_controller_seats", {}) if isinstance(self.context, dict) else {}
            if instance.trip_id not in cache:
                cache[instance.trip_id] = controller_seat_ids(instance.trip)
            if instance.pk not in cache[instance.trip_id]:
                pass
            elif sells_front_seats(getattr(request, "user", None)):
                data["agency_reserved"] = True
            else:
                data["status"] = Seat.Status.PAID
                data["status_display"] = "Occupé"
        return data


def serialized_boarding_at(serializer, trip):
    """Heure d'embarquement d'un trajet ; le réglage n'est lu qu'une fois par réponse."""
    cache = serializer.context if isinstance(serializer.context, dict) else {}
    if "_boarding_lead_minutes" not in cache:
        cache["_boarding_lead_minutes"] = boarding_lead_minutes()
    return boarding_time(trip, cache["_boarding_lead_minutes"])


class TripSerializer(serializers.ModelSerializer):
    route_detail = RouteSerializer(source="route", read_only=True)
    vehicle_detail = PublicVehicleSerializer(source="vehicle", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    available_seats = serializers.SerializerMethodField()
    taken_seats = serializers.SerializerMethodField()
    current_fare = serializers.SerializerMethodField()
    online_sale = serializers.SerializerMethodField()
    boarding_at = serializers.SerializerMethodField()

    class Meta:
        model = Trip
        fields = [
            "id",
            "route",
            "route_detail",
            "vehicle",
            "vehicle_detail",
            "departure_at",
            "boarding_at",
            "arrival_at",
            "status",
            "status_display",
            "note",
            "available_seats",
            "taken_seats",
            "current_fare",
            "online_sale",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def get_taken_seats(self, obj):
        # Vendues ou retenues pour de vrai : une place de l'agence sans billet n'est pas une place prise.
        return sum(1 for seat in obj.seats.all() if seat.status != Seat.Status.AVAILABLE)

    def get_available_seats(self, obj):
        # Places ouvertes à tous : sans celles de l'agence, dans la limite du véhicule.
        return ordinary_remaining(obj)

    def get_online_sale(self, obj):
        """Achat en ligne possible ou non pour le trajet demandé, avec le message à afficher."""
        params = getattr(self.context.get("request"), "query_params", {}) if isinstance(self.context, dict) else {}
        origin = resolve_location(params.get("origin")) if params.get("origin") else obj.route.origin
        destination = resolve_location(params.get("destination")) if params.get("destination") else obj.route.destination
        if origin is None or destination is None or origin.pk == destination.pk:
            return None
        try:
            return online_sale_info(obj, origin, destination)
        except ImproperlyConfigured:
            return None

    def get_boarding_at(self, obj):
        boarding = serialized_boarding_at(self, obj)
        return serializers.DateTimeField().to_representation(boarding) if boarding else None

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Si arrival_at n'est pas renseigné explicitement, on calcule via RouteStop.offset_minutes
        if not data.get("arrival_at") and instance.route_id and instance.departure_at:
            request = self.context.get("request") if isinstance(self.context, dict) else None
            dest_param = request.query_params.get("destination") if request and hasattr(request, "query_params") else None
            target_stop = None
            if dest_param:
                from .services import resolve_location
                try:
                    dest_loc = resolve_location(dest_param)
                    if dest_loc:
                        target_stop = instance.route.stops.filter(location_id=dest_loc.pk).first()
                except Exception:
                    target_stop = None
            if not target_stop:
                target_stop = instance.route.stops.order_by("-position").first()
            if target_stop and target_stop.offset_minutes is not None:
                effective_arrival = instance.departure_at + timedelta(minutes=target_stop.offset_minutes)
                data["arrival_at"] = serializers.DateTimeField().to_representation(effective_arrival)
        return data

    def get_current_fare(self, obj):
        request = self.context.get("request")
        if request and hasattr(request, "query_params"):
            origin_param = request.query_params.get("origin")
            dest_param = request.query_params.get("destination")
            if origin_param and dest_param:
                origin_loc, dest_loc = resolve_location(origin_param), resolve_location(dest_param)
                fare = None
                try:
                    if origin_loc and dest_loc and origin_loc.pk != dest_loc.pk:
                        fare = sale_fare(obj, origin_loc, dest_loc)
                except SegmentFareMissing as exc:
                    raise exc.api_error()
                if fare is not None:
                    return {"id": fare.id, "name": fare.label, "amount": fare.amount, "currency": fare.currency}
        try:
            fare = trip_fare(obj)
        except ImproperlyConfigured:
            return None
        return {"id": fare.id, "name": fare.name, "amount": fare.amount, "currency": fare.currency}

    def validate(self, attrs):
        instance = self.instance or Trip()
        for key, value in attrs.items():
            setattr(instance, key, value)
        departure_at = attrs.get("departure_at") or getattr(instance, "departure_at", None)
        arrival_at = attrs.get("arrival_at") or getattr(instance, "arrival_at", None)
        if departure_at and arrival_at and arrival_at <= departure_at:
            raise serializers.ValidationError({"arrival_at": "L'arrivée doit être postérieure au départ."})
        if departure_at and arrival_at:
            dep_date = timezone.localtime(departure_at).date()
            arr_date = timezone.localtime(arrival_at).date()
            if dep_date != arr_date:
                raise serializers.ValidationError({"arrival_at": "Axis n'opère que des trajets de jour, sans trajet de nuit (même jour requis)."})
        instance.full_clean(exclude=[field for field in ("route", "vehicle") if not getattr(instance, f"{field}_id")])
        return attrs


class WeeklyScheduleSerializer(serializers.ModelSerializer):
    day_of_week_display = serializers.CharField(source="get_day_of_week_display", read_only=True)
    route_detail = RouteSerializer(source="route", read_only=True)
    vehicle_detail = PublicVehicleSerializer(source="vehicle", read_only=True)
    departure_time_display = serializers.SerializerMethodField()

    class Meta:
        model = WeeklySchedule
        fields = [
            "id",
            "day_of_week",
            "day_of_week_display",
            "route",
            "route_detail",
            "vehicle",
            "vehicle_detail",
            "departure_time",
            "departure_time_display",
            "is_active",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def get_departure_time_display(self, obj):
        return f"{obj.departure_time:%H:%M}" if obj.departure_time else None

    def validate(self, attrs):
        is_active = attrs.get("is_active", getattr(self.instance, "is_active", True))
        route = attrs.get("route", getattr(self.instance, "route", None))
        departure_time = attrs.get("departure_time", getattr(self.instance, "departure_time", None))
        if is_active and not route:
            raise serializers.ValidationError({"route": "Un trajet actif doit être associé à un parcours."})
        if is_active and not departure_time:
            raise serializers.ValidationError({"departure_time": "Un trajet actif doit avoir une heure de départ."})
        return attrs


class FeatureFlagSerializer(serializers.ModelSerializer):
    label = serializers.CharField(source="get_key_display", read_only=True)

    class Meta:
        model = FeatureFlag
        fields = ["id", "key", "label", "enabled", "configuration", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]


class PublicFeatureFlagSerializer(serializers.ModelSerializer):
    label = serializers.CharField(source="get_key_display", read_only=True)

    class Meta:
        model = FeatureFlag
        fields = ["id", "key", "label", "enabled"]


class SystemSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = SystemSetting
        fields = "__all__"
        read_only_fields = ["created_at", "updated_at"]


class TicketStatusHistorySerializer(serializers.ModelSerializer):
    changed_by_name = serializers.CharField(source="changed_by.get_full_name", read_only=True)
    to_status_display = serializers.CharField(source="get_to_status_display", read_only=True)

    class Meta:
        model = TicketStatusHistory
        fields = ["id", "from_status", "to_status", "to_status_display", "changed_by", "changed_by_name", "changed_at", "note"]


class TicketControlSerializer(serializers.ModelSerializer):
    controller_name = serializers.CharField(source="controller.get_full_name", read_only=True)
    result_display = serializers.CharField(source="get_result_display", read_only=True)

    class Meta:
        model = TicketControl
        fields = ["id", "ticket", "controller", "controller_name", "controlled_at", "method", "result", "result_display", "note"]


def public_agency_info():
    """Informations de l'agence imprimées sur le billet (vides = ligne masquée). Jamais les comptes bancaires."""
    profile = AgencyProfile.objects.filter(pk=1).first()
    return {field: (getattr(profile, field, "") or "").strip() for field in AgencyProfile.PUBLIC_FIELDS}


def _display_name(user):
    return (user.get_full_name() or user.username) if user else ""


# Valeurs du champ « mode » de FedaPay réellement observées, et leur libellé imprimé. Seule « momo_test »
# a été vue (sandbox). Toute autre valeur, ou son absence, s'imprime « Paiement en ligne » : rien n'est deviné.
# Ajouter ici chaque valeur réelle une fois constatée sur une transaction live.
FEDAPAY_MODE_LABELS = {"momo_test": "Mobile Money (test)"}


def online_payment_label(mode):
    return FEDAPAY_MODE_LABELS.get((mode or "").strip().lower(), "Paiement en ligne")


def full_phone(digits):
    """« 2290197022606 » → « 01 97 02 26 06 » : numéro complet, par paires (décision d'Eddy, 18/12/2026). Vide si absent."""
    digits = "".join(ch for ch in str(digits or "") if ch.isdigit())
    if digits.startswith("229") and len(digits) > 10:
        digits = digits[3:]
    if len(digits) < 6:
        return ""
    return " ".join(digits[k:k + 2] for k in range(0, len(digits), 2))


def masked_phone(digits):
    """« 2290197022606 » → « 01 97 •• •• 06 » : début et fin lisibles, milieu masqué. Vide si absent."""
    digits = "".join(ch for ch in str(digits or "") if ch.isdigit())
    if digits.startswith("229") and len(digits) > 10:
        digits = digits[3:]
    if len(digits) < 6:
        return ""
    pairs = [digits[k:k + 2] for k in range(0, len(digits), 2)]
    keep = 2 if len(pairs) >= 5 else 1
    return " ".join(pairs[:keep] + ["••"] * (len(pairs) - keep - 1) + pairs[-1:])


def _normalized_invoice_block(ticket):
    from apps.invoicing import services as invoicing

    return invoicing.print_block(ticket) if ticket.pk else None


def ticket_print_info(ticket):
    """
    Données imprimées sur le billet, toutes lues sur le serveur ; les apps et le site ne calculent rien.
    Chaîne vide = information absente (les mentions de l'agence sont masquées par l'affichage).
    """
    paid = ticket.status in {Ticket.Status.PAID, Ticket.Status.ISSUED, Ticket.Status.CHECKED, Ticket.Status.COMPLETED}
    booking = ticket.booking
    receipts = PaymentReceipt.objects.filter(refund_due=False)
    receipt = (
        receipts.filter(booking=booking).first() if booking else None
    ) or receipts.filter(ticket=ticket).first()
    seller = booking.sold_by if booking and booking.sold_by_id else None
    if seller is None and receipt and receipt.source == PaymentReceipt.Source.COUNTER:
        seller = receipt.recorded_by
    if seller is not None:
        sale = f"Vendeur : {_display_name(seller)}"
    elif ticket.channel == Ticket.Channel.ONLINE:
        sale = "Vente en ligne"
    else:
        sale = "Vente au guichet"
    payment_mode = ""
    if paid and receipt:
        if receipt.provider.upper() in ONLINE_PROVIDERS:
            payment_mode = online_payment_label(receipt.provider_mode)
        else:
            # Au guichet : le nom du moyen tel que configuré par l'administrateur (ex. « Espèces »).
            method = PaymentMethod.objects.filter(code__iexact=receipt.provider).first()
            payment_mode = method.label if method else ""
    agency = public_agency_info()
    origin = ticket.boarding_location
    destination = ticket.alighting_location
    dep_time, dep_label, is_offset = ticket.get_departure_time_and_label()
    # Décomposition HT / taxes : seulement si l'IFU de l'agence est renseigné et si le billet a ses taxes figées.
    show_taxes = bool(agency["ifu"]) and ticket.price_excl_tax is not None
    return {
        "title": "Billet de transport",
        "paid": paid,
        "sale": sale,
        "payment_mode": payment_mode,
        "boarding_place": (origin.address or "").strip() if origin else "",
        "origin": origin.name if origin else "",
        "destination": destination.name if destination else "",
        "boarding_point_name": (ticket.boarding_point_name or "").strip(),
        "alighting_point_name": (ticket.alighting_point_name or "").strip(),
        "boarding_display": ticket.boarding_display,
        "alighting_display": ticket.alighting_display,
        "segment_label": ticket.segment_label,
        "departure_label": dep_label,
        "departure_at": dep_time.isoformat() if dep_time else (ticket.trip.departure_at.isoformat() if ticket.trip else None),
        "is_offset": is_offset,
        "price_incl_tax": int(ticket.amount),
        "price_excl_tax": int(ticket.price_excl_tax) if show_taxes else None,
        "tax_lines": ticket.tax_lines if show_taxes else [],
        "agency": agency,
        # Téléphone du client, en entier (décision d'Eddy) : visible aussi sur le lien public du billet.
        "phone_display": full_phone(ticket_whatsapp_number(ticket)),
        # Facture normalisée DGI : seulement si elle est confirmée ; sinon rien (jamais de faux code).
        "normalized_invoice": _normalized_invoice_block(ticket),
        "conditions": "",
    }


def ticket_is_unpaid(ticket):
    """Billet jamais payé : réservé, expiré, ou annulé sans paiement réussi."""
    if ticket.status in {Ticket.Status.HELD, Ticket.Status.EXPIRED}:
        return True
    return ticket.status == Ticket.Status.CANCELLED and not ticket.transactions.filter(status="SUCCEEDED").exists()


# Champs qui permettent de présenter ou de retrouver un billet : jamais envoyés avant le paiement.
UNPAID_TICKET_HIDDEN = {"reference": "", "qr_token": "", "public_url": ""}


def hide_unpaid_ticket(ticket, data):
    if ticket_is_unpaid(ticket):
        for key, value in UNPAID_TICKET_HIDDEN.items():
            if key in data:
                data[key] = value
    return data


class TicketSerializer(serializers.ModelSerializer):
    trip_detail = TripSerializer(source="trip", read_only=True)
    seat_detail = SeatSerializer(source="seat", read_only=True)
    customer_detail = UserSerializer(source="customer", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    channel_display = serializers.CharField(source="get_channel_display", read_only=True)
    status_history = TicketStatusHistorySerializer(many=True, read_only=True)
    controls = TicketControlSerializer(many=True, read_only=True)
    public_url = serializers.SerializerMethodField()
    whatsapp_number = serializers.SerializerMethodField()
    print_info = serializers.SerializerMethodField()
    report_state = serializers.SerializerMethodField()
    # Changement de date gratuit avant le départ : restant et validité (None si non concerné).
    date_change = serializers.SerializerMethodField()
    origin_detail = LocationSerializer(source="boarding_location", read_only=True)
    destination_detail = LocationSerializer(source="alighting_location", read_only=True)
    origin_name = serializers.CharField(source="boarding_location.name", read_only=True)
    destination_name = serializers.CharField(source="alighting_location.name", read_only=True)
    boarding_display = serializers.CharField(read_only=True)
    alighting_display = serializers.CharField(read_only=True)
    segment_label = serializers.CharField(read_only=True)
    departure_label = serializers.SerializerMethodField()
    effective_departure_at = serializers.SerializerMethodField()
    seat_preference = serializers.BooleanField(read_only=True)
    seat_summary_label = serializers.CharField(read_only=True)

    class Meta:
        model = Ticket
        fields = [
            "id",
            "reference",
            "print_info",
            "booking",
            "public_url",
            "whatsapp_number",
            "trip",
            "trip_detail",
            "origin",
            "destination",
            "origin_name",
            "destination_name",
            "origin_detail",
            "destination_detail",
            "boarding_point",
            "alighting_point",
            "boarding_point_name",
            "alighting_point_name",
            "boarding_display",
            "alighting_display",
            "segment_label",
            "departure_label",
            "effective_departure_at",
            "seat",
            "seat_detail",
            "seat_preference",
            "seat_summary_label",
            "customer",
            "customer_detail",
            "passenger_name",
            "passenger_phone",
            "status",
            "status_display",
            "qr_token",
            "channel",
            "channel_display",
            "reservation_expires_at",
            "amount",
            "currency",
            "status_history",
            "controls",
            "report_state",
            "date_change",
            "created_at",
        ]

    def get_report_state(self, obj):
        from .ticket_reports import report_state

        return report_state(obj)

    def get_date_change(self, obj):
        from .ticket_reports import change_state

        return change_state(obj) if obj.pk else None

    def to_representation(self, instance):
        return hide_unpaid_ticket(instance, super().to_representation(instance))

    def get_public_url(self, obj):
        return public_ticket_url(obj)

    def get_whatsapp_number(self, obj):
        return ticket_whatsapp_number(obj)

    def get_print_info(self, obj):
        return ticket_print_info(obj)

    def get_departure_label(self, obj):
        _, label, _ = obj.get_departure_time_and_label()
        return label

    def get_effective_departure_at(self, obj):
        dep_time, _, _ = obj.get_departure_time_and_label()
        return dep_time.isoformat() if dep_time else None


class ControllerTicketSerializer(serializers.ModelSerializer):
    trip_detail = TripSerializer(source="trip", read_only=True)
    seat_detail = SeatSerializer(source="seat", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    origin_name = serializers.CharField(source="boarding_location.name", read_only=True)
    destination_name = serializers.CharField(source="alighting_location.name", read_only=True)
    segment_label = serializers.CharField(read_only=True)

    class Meta:
        model = Ticket
        fields = [
            "id",
            "reference",
            "trip",
            "trip_detail",
            "origin_name",
            "destination_name",
            "segment_label",
            "seat",
            "seat_detail",
            "passenger_name",
            "passenger_phone",
            "status",
            "status_display",
            "qr_token",
        ]
        read_only_fields = fields


class TicketCreateSerializer(serializers.Serializer):
    trip = serializers.PrimaryKeyRelatedField(queryset=Trip.objects.all())
    seat = serializers.PrimaryKeyRelatedField(queryset=Seat.objects.all())
    passenger_name = serializers.CharField(max_length=160)
    passenger_phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    channel = serializers.ChoiceField(choices=Ticket.Channel.choices, required=False)
    origin = serializers.CharField(max_length=120, required=False, allow_blank=True)
    destination = serializers.CharField(max_length=120, required=False, allow_blank=True)
    # Contrôlé par sales_rules.check_emergency_contact, pour renvoyer un code d'erreur stable.
    emergency_contact = serializers.CharField(max_length=32, required=False, allow_blank=True)
    terms_version = serializers.CharField(max_length=20, required=False, allow_blank=True)
    expected_amount = serializers.IntegerField(required=False, allow_null=True)
    boarding_point_id = serializers.IntegerField(required=False, allow_null=True)
    alighting_point_id = serializers.IntegerField(required=False, allow_null=True)
    boarding_point = serializers.IntegerField(required=False, allow_null=True)
    alighting_point = serializers.IntegerField(required=False, allow_null=True)


class BookingPassengerSerializer(serializers.ModelSerializer):
    passenger_type_display = serializers.CharField(source="get_passenger_type_display", read_only=True)

    class Meta:
        model = Passenger
        fields = ["id", "full_name", "phone", "passenger_type", "passenger_type_display"]


class BookingCreatePassengerSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=160)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    passenger_type = serializers.ChoiceField(choices=Passenger.Type.choices, default=Passenger.Type.ADULT)
    seat = serializers.PrimaryKeyRelatedField(
        queryset=Seat.objects.all(), required=False, allow_null=True, default=None
    )


class BookingCreateSerializer(serializers.Serializer):
    trip = serializers.PrimaryKeyRelatedField(queryset=Trip.objects.all())
    origin = serializers.CharField(max_length=120, required=False, allow_blank=True)
    destination = serializers.CharField(max_length=120, required=False, allow_blank=True)
    # Contrôlé par sales_rules.check_emergency_contact, pour renvoyer un code d'erreur stable.
    emergency_contact = serializers.CharField(max_length=32, required=False, allow_blank=True)
    terms_version = serializers.CharField(max_length=20, required=False, allow_blank=True)
    expected_amount = serializers.IntegerField(required=False, allow_null=True)
    boarding_point_id = serializers.IntegerField(required=False, allow_null=True)
    alighting_point_id = serializers.IntegerField(required=False, allow_null=True)
    boarding_point = serializers.IntegerField(required=False, allow_null=True)
    alighting_point = serializers.IntegerField(required=False, allow_null=True)
    contact_phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    contact_email = serializers.EmailField(required=False, allow_blank=True)
    passengers = BookingCreatePassengerSerializer(many=True, allow_empty=False, min_length=1, max_length=8)

    def validate(self, attrs):
        trip = attrs["trip"]
        passengers = attrs["passengers"]
        chosen_seats = [passenger["seat"] for passenger in passengers if passenger.get("seat") is not None]
        seat_ids = [seat.pk for seat in chosen_seats]
        if len(seat_ids) != len(set(seat_ids)):
            raise serializers.ValidationError({"passengers": "Chaque passager doit avoir un siège différent."})
        if any(seat.trip_id != trip.pk for seat in chosen_seats):
            raise serializers.ValidationError({"passengers": "Tous les sièges doivent appartenir au trajet."})
        return attrs


class BookingSerializer(serializers.ModelSerializer):
    trip_detail = TripSerializer(source="trip", read_only=True)
    customer_detail = UserSerializer(source="customer", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    client_status_display = serializers.CharField(read_only=True)
    passengers = BookingPassengerSerializer(many=True, read_only=True)
    tickets = TicketSerializer(many=True, read_only=True)
    payment_quotes = serializers.SerializerMethodField()
    origin_detail = LocationSerializer(source="boarding_location", read_only=True)
    destination_detail = LocationSerializer(source="alighting_location", read_only=True)
    origin_name = serializers.CharField(source="boarding_location.name", read_only=True)
    destination_name = serializers.CharField(source="alighting_location.name", read_only=True)
    boarding_display = serializers.CharField(read_only=True)
    alighting_display = serializers.CharField(read_only=True)
    segment_label = serializers.CharField(read_only=True)
    departure_label = serializers.SerializerMethodField()
    effective_departure_at = serializers.SerializerMethodField()

    class Meta:
        model = Booking
        fields = [
            "id",
            "reference",
            "trip",
            "trip_detail",
            "origin",
            "destination",
            "origin_name",
            "destination_name",
            "origin_detail",
            "destination_detail",
            "boarding_point",
            "alighting_point",
            "boarding_point_name",
            "alighting_point_name",
            "boarding_display",
            "alighting_display",
            "segment_label",
            "departure_label",
            "effective_departure_at",
            "customer",
            "customer_detail",
            "contact_phone",
            "contact_email",
            "status",
            "status_display",
            "client_status_display",
            "reservation_expires_at",
            "amount",
            "currency",
            "passengers",
            "tickets",
            "payment_quotes",
            "created_at",
        ]

    def get_departure_label(self, obj):
        _, label, _ = obj.get_departure_time_and_label()
        return label

    def get_effective_departure_at(self, obj):
        dep_time, _, _ = obj.get_departure_time_and_label()
        return dep_time.isoformat() if dep_time else None

    def get_payment_quotes(self, obj):
        """Montant à payer par moyen de paiement (frais inclus), calculé par le serveur."""
        if obj.status != Booking.Status.HELD:
            return []
        if not hasattr(self, "_active_payment_methods"):
            self._active_payment_methods = list(PaymentMethod.objects.filter(active=True))
        return [payment_quote(obj, method) for method in self._active_payment_methods]


class ParcelStatusHistorySerializer(serializers.ModelSerializer):
    changed_by_name = serializers.CharField(source="changed_by.get_full_name", read_only=True)
    to_status_display = serializers.CharField(source="get_to_status_display", read_only=True)

    class Meta:
        model = ParcelStatusHistory
        fields = ["id", "from_status", "to_status", "to_status_display", "changed_by", "changed_by_name", "changed_at", "note"]


class ParcelSerializer(serializers.ModelSerializer):
    origin_detail = LocationSerializer(source="origin", read_only=True)
    destination_detail = LocationSerializer(source="destination", read_only=True)
    trip_detail = TripSerializer(source="trip", read_only=True)
    customer_detail = UserSerializer(source="customer", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    status_history = ParcelStatusHistorySerializer(many=True, read_only=True)
    paid = serializers.SerializerMethodField()
    photo_urls = serializers.SerializerMethodField()

    class Meta:
        model = Parcel
        fields = "__all__"
        read_only_fields = [
            "tracking_number",
            "customer",
            "status",
            "amount",
            "currency",
            "created_at",
            "updated_at",
        ]

    def get_photo_urls(self, obj):
        return [photo.url for photo in obj.photos.all()]

    def get_paid(self, obj):
        return obj.transactions.filter(status="SUCCEEDED").exists()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Pas de numéro ni de photo tant que le colis n'est pas payé (règle de l'agence).
        if not data.get("paid"):
            data["tracking_number"] = ""
            data["photo_urls"] = []
        return data

    def validate(self, attrs):
        instance = self.instance or Parcel()
        for key, value in attrs.items():
            setattr(instance, key, value)
        excluded = [name for name in ("origin", "destination") if not getattr(instance, f"{name}_id")]
        instance.full_clean(exclude=excluded)
        return attrs


class RentalZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = RentalZone
        fields = ["id", "name", "active", "position"]


# Champs exigés pour toute nouvelle demande de location (mêmes libellés sur le site et dans l'application).
RENTAL_REQUIRED_FIELDS = {
    "renter_full_name": "Indiquez le nom et les prénoms.",
    "cip_number": "Indiquez le numéro du CIP.",
    "licence_number": "Indiquez le numéro du permis de conduire.",
}


class RentalBookingSerializer(serializers.ModelSerializer):
    vehicle_detail = PublicVehicleSerializer(source="vehicle", read_only=True)
    zone_name = serializers.CharField(source="zone.name", read_only=True, default="")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Numéros de pièces : complets pour l'admin et le client concerné ; masqués pour le guichet.
        request = self.context.get("request")
        if request is not None and getattr(request.user, "role", None) == User.Role.COUNTER:
            for key in ("cip_number", "licence_number"):
                value = data.get(key) or ""
                data[key] = f"•••{value[-3:]}" if value else ""
        return data
    customer_detail = UserSerializer(source="customer", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = RentalBooking
        fields = "__all__"
        read_only_fields = [
            "reference",
            "customer",
            "status",
            # Pièces jointes : aucun écran ne les envoie ; en lecture seule, plus d'envoi de fichier sans limite.
            "identity_document",
            "driving_licence",
            "deposit_amount",
            "total_amount",
            "currency",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        if self.instance is None:
            errors = {}
            for field, message in RENTAL_REQUIRED_FIELDS.items():
                attrs[field] = str(attrs.get(field) or "").strip()
                if not attrs[field]:
                    errors[field] = message
            zone = attrs.get("zone")
            if zone is None:
                errors["zone"] = "Choisissez la zone de circulation du véhicule."
            elif not zone.active:
                errors["zone"] = "Cette zone de circulation n'est plus proposée."
            if errors:
                raise serializers.ValidationError(errors)
        # Nouvelle demande : le début ne peut pas être déjà passé.
        if self.instance is None and attrs.get("starts_at") and attrs["starts_at"] <= timezone.now():
            raise serializers.ValidationError({"starts_at": "Le début de la location doit être dans le futur."})
        # Nouvelle demande ou changement de véhicule : seul un véhicule actif et non archivé se demande.
        vehicle = attrs.get("vehicle")
        if vehicle is not None and (self.instance is None or vehicle.pk != self.instance.vehicle_id):
            if vehicle.archived or vehicle.category != Vehicle.Category.RENTAL:
                raise serializers.ValidationError({"vehicle": "Ce véhicule n'est plus proposé à la location."})
            if vehicle.state != Vehicle.State.ACTIVE:
                raise serializers.ValidationError({"vehicle": "Ce véhicule est indisponible pour le moment."})
        target = vehicle or getattr(self.instance, "vehicle", None)
        with_driver = attrs.get("with_driver", getattr(self.instance, "with_driver", False))
        if target is not None and target.driver_required and not with_driver:
            raise serializers.ValidationError({"with_driver": "Ce véhicule se loue uniquement avec chauffeur."})
        instance = self.instance or RentalBooking()
        for key, value in attrs.items():
            setattr(instance, key, value)
        instance.full_clean(exclude=["customer"] if not instance.customer_id else None)
        if instance.vehicle_id and instance.starts_at and instance.ends_at and not rental_is_available(
            instance.vehicle, instance.starts_at, instance.ends_at, exclude_booking=self.instance
        ):
            raise serializers.ValidationError("Ce véhicule n'est pas disponible sur la période choisie.")
        return attrs


class PaymentMethodSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentMethod
        fields = "__all__"
        read_only_fields = ["created_at", "updated_at"]

    def validate_code(self, value):
        # Le code relie le moyen au prestataire (FEDAPAY…) : il ne change jamais après la création.
        if self.instance is not None and value != self.instance.code:
            raise serializers.ValidationError("Le code d'un moyen de paiement ne se modifie pas.")
        return value

    def validate_label(self, value):
        if not str(value or "").strip():
            raise serializers.ValidationError("Le libellé est obligatoire.")
        return str(value).strip()


class PublicPaymentMethodSerializer(serializers.ModelSerializer):
    # Vrai si le moyen se paie en ligne ; faux s'il n'est encaissable qu'au guichet.
    online = serializers.SerializerMethodField()

    class Meta:
        model = PaymentMethod
        fields = ["id", "code", "label", "fee_percentage", "active", "online"]

    def get_online(self, obj):
        return obj.code.upper() in ONLINE_PROVIDERS


class TransactionSerializer(serializers.ModelSerializer):
    payment_method_detail = PaymentMethodSerializer(source="payment_method", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Transaction
        # L'agent qui a encaissé ne sort jamais vers un client.
        exclude = ["collected_by"]
        read_only_fields = ["reference", "created_at", "updated_at"]


class PublicTicketDetailSerializer(serializers.ModelSerializer):
    passenger_name = serializers.CharField(read_only=True)
    seat_label = serializers.SerializerMethodField()
    origin = serializers.SerializerMethodField()
    destination = serializers.SerializerMethodField()
    boarding_point_name = serializers.CharField(read_only=True)
    alighting_point_name = serializers.CharField(read_only=True)
    boarding_map_url = serializers.SerializerMethodField()
    boarding_display = serializers.CharField(read_only=True)
    alighting_display = serializers.CharField(read_only=True)
    departure_at = serializers.SerializerMethodField()
    departure_label = serializers.SerializerMethodField()
    segment_label = serializers.CharField(read_only=True)
    boarding_at = serializers.SerializerMethodField()
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    formatted_amount = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()
    public_url = serializers.SerializerMethodField()
    print_info = serializers.SerializerMethodField()
    arrival_at = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = [
            "reference",
            "print_info",
            "arrival_at",
            "status",
            "status_display",
            "passenger_name",
            "seat_label",
            "origin",
            "destination",
            "boarding_point_name",
            "alighting_point_name",
            "boarding_map_url",
            "boarding_display",
            "alighting_display",
            "segment_label",
            "departure_label",
            "departure_at",
            "boarding_at",
            "amount",
            "currency",
            "formatted_amount",
            "qr_token",
            "company_name",
            "public_url",
            "created_at",
        ]
        read_only_fields = fields

    def to_representation(self, instance):
        return hide_unpaid_ticket(instance, super().to_representation(instance))

    def get_print_info(self, obj):
        return ticket_print_info(obj)

    def get_boarding_map_url(self, obj):
        point = getattr(obj, "boarding_point", None)
        return point.map_url if point is not None else ""

    def get_arrival_at(self, obj):
        return serializers.DateTimeField().to_representation(obj.trip.arrival_at) if obj.trip.arrival_at else None

    def get_seat_label(self, obj):
        return obj.seat.number if obj.seat else "N/A"

    def get_origin(self, obj):
        loc = obj.boarding_location
        return loc.name if loc else ""

    def get_destination(self, obj):
        loc = obj.alighting_location
        return loc.name if loc else ""

    def get_departure_at(self, obj):
        dep_time, _, _ = obj.get_departure_time_and_label()
        return dep_time.isoformat() if dep_time else (obj.trip.departure_at.isoformat() if obj.trip else None)

    def get_departure_label(self, obj):
        _, label, _ = obj.get_departure_time_and_label()
        return label

    def get_boarding_at(self, obj):
        # Montée en cours de route : l'heure est convenue avec l'agence, celle du départ serait fausse.
        boarding = serialized_boarding_at(self, obj.trip) if obj.trip and not obj.boards_en_route else None
        return boarding.isoformat() if boarding else None

    def get_formatted_amount(self, obj):
        return f"{obj.amount:,.0f} {obj.currency or 'FCFA'}".replace(",", " ")

    def get_company_name(self, obj):
        return "AXIS Transport"

    def get_public_url(self, obj):
        return public_ticket_url(obj)


class PaymentIncidentSerializer(serializers.ModelSerializer):
    """Incident de paiement, en lecture seule sauf la case « traité » et sa note."""

    source_display = serializers.CharField(source="get_source_display", read_only=True)
    booking_reference = serializers.CharField(source="booking.reference", read_only=True, default="")

    class Meta:
        model = PaymentIncident
        fields = [
            "id", "created_at", "source", "source_display", "provider", "event", "external_id",
            "amount", "currency", "amount_verified", "booking", "booking_reference", "reason",
            "handled", "handled_note",
        ]
        read_only_fields = [field for field in fields if field not in ("handled", "handled_note")]


class SegmentFareSerializer(serializers.ModelSerializer):
    """Prix d'un tronçon de la ligne, pour l'administrateur. Seul le prix se modifie."""

    start_name = serializers.CharField(source="start.location.name", read_only=True)
    end_name = serializers.CharField(source="end.location.name", read_only=True)
    start_position = serializers.IntegerField(source="start.position", read_only=True)
    end_position = serializers.IntegerField(source="end.position", read_only=True)
    label = serializers.CharField(read_only=True)
    updated_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SegmentFare
        fields = [
            "id", "start_name", "end_name", "start_position", "end_position", "label",
            "amount", "same_day_amount", "online_forward", "online_backward",
            "currency", "active", "updated_at", "updated_by_name",
        ]
        read_only_fields = [field for field in fields if field != "amount"]

    def get_updated_by_name(self, obj):
        user = obj.updated_by
        return (user.get_full_name() or user.username) if user else ""


class ManualTicketChangeSerializer(serializers.ModelSerializer):
    """Journal des statuts de billet forcés à la main, en lecture seule."""

    reference = serializers.CharField(source="ticket.reference", read_only=True)
    from_status_display = serializers.SerializerMethodField()
    to_status_display = serializers.CharField(source="get_to_status_display", read_only=True)
    changed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = TicketStatusHistory
        fields = [
            "id", "changed_at", "reference", "from_status", "from_status_display", "to_status", "to_status_display",
            "changed_by_name", "note",
        ]
        read_only_fields = fields

    def get_from_status_display(self, obj):
        return dict(Ticket.Status.choices).get(obj.from_status, obj.from_status)

    def get_changed_by_name(self, obj):
        user = obj.changed_by
        if user is None:
            return "—"
        return user.get_full_name() or user.username


class SegmentFareChangeSerializer(serializers.ModelSerializer):
    """Journal des prix de tronçon, en lecture seule."""

    label = serializers.CharField(source="fare.label", read_only=True)
    changed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SegmentFareChange
        fields = ["id", "created_at", "label", "old_amount", "new_amount", "note", "changed_by_name"]
        read_only_fields = fields

    def get_changed_by_name(self, obj):
        user = obj.changed_by
        if user is None:
            return "Chargement initial"
        return user.get_full_name() or user.username


class AgencyProfileSerializer(serializers.ModelSerializer):
    """Fiche de l'agence pour la page admin (comptes bancaires compris, jamais imprimés)."""

    updated_by_name = serializers.SerializerMethodField()

    class Meta:
        model = AgencyProfile
        fields = AgencyProfile.EDITABLE_FIELDS + ["updated_at", "updated_by_name"]
        read_only_fields = ["updated_at", "updated_by_name"]

    def validate(self, attrs):
        return {key: value.strip() for key, value in attrs.items()}

    def get_updated_by_name(self, obj):
        return _display_name(obj.updated_by)


class TaxSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tax
        fields = ["id", "name", "rate", "active", "included", "updated_at"]
        read_only_fields = ["id", "updated_at"]

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Le nom de la taxe est obligatoire.")
        return value

    def validate_rate(self, value):
        if value < 0 or value >= 100:
            raise serializers.ValidationError("Le taux doit être compris entre 0 et 100 (exclu).")
        return value


class AgencySettingChangeSerializer(serializers.ModelSerializer):
    changed_by_name = serializers.SerializerMethodField()
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = AgencySettingChange
        fields = ["id", "changed_at", "kind", "kind_display", "label", "old_value", "new_value", "changed_by_name"]
        read_only_fields = fields

    def get_changed_by_name(self, obj):
        return _display_name(obj.changed_by) or "—"


def ticket_whatsapp_number(ticket):
    """Numéro WhatsApp du billet : téléphone du passager, sinon celui du compte client qui l'a acheté."""
    customer = ticket.customer or getattr(ticket.booking, "customer", None)
    # Jamais le téléphone d'un agent : seul un compte client compte (une vente au guichet n'a pas de client).
    customer_phone = customer.phone if customer is not None and customer.role == User.Role.CLIENT else ""
    return whatsapp_number(ticket.passenger_phone, customer_phone)
