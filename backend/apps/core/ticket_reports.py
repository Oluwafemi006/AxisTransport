"""
Report payant d'un billet raté. Règles d'argent et d'accès appliquées ici ; le site et l'application affichent.
Raté : jamais scanné et voyage fini (arrivée au terminus confirmée, ou date du voyage passée à minuit au Bénin).
"""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from . import payments
from .cash_lock import lock_for_collection
from .models import (
    ClientNotification, PaymentAttempt, PaymentIncident, PaymentMethod, Seat, Ticket, TicketControl, TicketDateChange, TicketReport,
    TicketStatusHistory, Trip, User,
)
from .sales_rules import SaleRefused, _setting, check_seats, is_travel_day, online_cutoff, sells_front_seats
from .services import configured_hold_duration, release_expired_holds, select_automatic_seats

MISSED_MESSAGE = "Voyage raté, report à faire"
EXPIRED_MESSAGE = "Billet expiré"
USED_MESSAGE = "Ce billet a déjà été reporté : aucun autre report n'est possible."
STAFF_CHANNELS = {User.Role.CONTROLLER: "CONTROLLER", User.Role.COUNTER: "COUNTER", User.Role.ADMIN: "ADMIN"}


def _number(key, default):
    try:
        value = int(_setting(key, default))
    except (TypeError, ValueError):
        return default
    return value if value >= 0 else default


def report_fee():
    return _number("report_fee_fcfa", 1000) or 1000


def max_reports():
    return _number("max_reports", 1)


def validity_days():
    return _number("ticket_report_days", 14)  # 14 jours : décision d'Eddy du 13/12/2026


def original_departure(ticket):
    """Date du voyage d'origine : la validité ne repart pas à zéro après un report ou un changement de date."""
    first = ticket.reports.filter(status=TicketReport.Status.DONE).order_by("done_at").first()
    change = ticket.date_changes.order_by("created_at").first()
    moments = [row.old_departure_at for row in (first, change) if row is not None]
    return min(moments) if moments else ticket.trip.departure_at


def valid_until(ticket):
    return timezone.localdate(original_departure(ticket)) + timedelta(days=validity_days())


def is_missed(ticket):
    if ticket.status != Ticket.Status.ISSUED or ticket.trip.status == Trip.Status.CANCELLED:
        return False
    if ticket.controls.filter(result=TicketControl.Result.ACCEPTED).exists():
        return False
    return ticket.trip.status == Trip.Status.COMPLETED or timezone.localdate(ticket.trip.departure_at) < timezone.localdate()


def report_state(ticket):
    """None si le voyage n'est pas raté ; sinon ce que l'écran doit afficher."""
    if not is_missed(ticket):
        return None
    until = valid_until(ticket)
    done = ticket.reports.filter(status=TicketReport.Status.DONE).count()
    if timezone.localdate() > until:
        code, message = "ticket_expired", EXPIRED_MESSAGE
    elif done >= max_reports():
        code, message = "report_limit", USED_MESSAGE
    else:
        code, message = "report_required", MISSED_MESSAGE
    return {
        "code": code, "message": message, "can_report": code == "report_required",
        "fee_fcfa": report_fee(), "valid_until": until.isoformat(),
    }


def _require_reportable(ticket):
    state = report_state(ticket)
    if state is None:
        raise SaleRefused("report_not_missed", "Ce billet n'est pas à reporter : son voyage n'est pas terminé, ou il a déjà servi.")
    if not state["can_report"]:
        raise SaleRefused(state["code"], state["message"])


def _trips_for(ticket):
    """Départs du même parcours, dans la limite de validité ; jamais le voyage raté."""
    return (
        Trip.objects.select_related("route", "vehicle")
        .filter(
            route_id=ticket.trip.route_id, status__in=[Trip.Status.SCHEDULED, Trip.Status.BOARDING],
            departure_at__date__gte=timezone.localdate(), departure_at__date__lte=valid_until(ticket),
        )
        .exclude(pk=ticket.trip_id).order_by("departure_at")
    )


def _trip_open_to(trip, user):
    """Le personnel place encore sur un départ du jour déjà parti (montée en route) ; le client, avant l'heure limite."""
    if user.role in STAFF_CHANNELS:
        return True
    now = timezone.now()
    if trip.departure_at <= now:
        return False
    return not (is_travel_day(trip) and timezone.localtime(now).time() >= online_cutoff())


def report_options(ticket, user):
    from .sales_rules import controller_seat_ids, ordinary_remaining

    _require_reportable(ticket)
    release_expired_holds()
    rows = []
    for trip in _trips_for(ticket):
        if not _trip_open_to(trip, user):
            continue
        seats = list(trip.seats.all())
        reserved = controller_seat_ids(trip, seats) if sells_front_seats(user) else set()
        rows.append({
            "trip": trip.pk, "departure_at": timezone.localtime(trip.departure_at),
            "available_seats": ordinary_remaining(trip, seats),
            # Places de l'agence (devant) : tout membre de l'agence peut les attribuer, jamais un client.
            "controller_seats": [
                {"id": s.pk, "number": s.number} for s in seats if s.pk in reserved and s.status == Seat.Status.AVAILABLE
            ],
        })
    methods = [
        {"id": m.pk, "label": m.label, "online": m.code.upper() in payments.ONLINE_PROVIDERS}
        for m in PaymentMethod.objects.filter(active=True).order_by("id")
        if m.code.upper() != payments.SIMULATION and (user.role in STAFF_CHANNELS or m.code.upper() in payments.ONLINE_PROVIDERS)
    ]
    return {"state": report_state(ticket), "trips": rows, "payment_methods": methods}


def release_report_holds(at=None):
    """Report non payé dans le délai : la place tenue redevient libre (appelé avec les réservations expirées)."""
    at = at or timezone.now()
    with transaction.atomic():
        for report in TicketReport.objects.select_for_update().filter(status=TicketReport.Status.PENDING, hold_expires_at__lte=at):
            report.status = TicketReport.Status.EXPIRED
            report.save(update_fields=["status", "updated_at"])
            Seat.objects.filter(pk=report.seat_id, status=Seat.Status.HELD).update(
                status=Seat.Status.AVAILABLE, hold_expires_at=None, updated_at=at
            )


def _pick_seat(ticket, trip, seat_id, *, controller):
    """Trip déjà verrouillé. Sans choix : place ordinaire attribuée, jamais une place d'imprévus."""
    seats = list(Seat.objects.select_for_update().filter(trip=trip))
    chosen = [int(seat_id)] if str(seat_id or "").isdigit() else []
    by_pk = {seat.pk: seat for seat in seats}
    if chosen and chosen[0] not in by_pk:
        raise ValidationError("Siège introuvable pour ce départ.")
    reserved = check_seats(trip, seats, chosen, 0 if chosen else 1, controller=controller)
    if chosen:
        seat = by_pk[chosen[0]]
        if seat.status != Seat.Status.AVAILABLE:
            raise ValidationError("Cette place vient d'être prise.")
        return seat
    free = [s for s in seats if s.status == Seat.Status.AVAILABLE and s.pk not in reserved]
    kind = ticket.passenger.passenger_type if ticket.passenger_id else "ADULT"
    return select_automatic_seats(free, [kind])[0]


def start_report(ticket, *, user, trip_id, payment_method, channel, seat_id=None, payer_phone="", key="", space=None):
    """Espèces (personnel) : report fait tout de suite. Mobile Money : place tenue, report fait après paiement vérifié."""
    from .grants import require_action

    require_action(user, "reporter")  # droit retiré par l'admin : refus clair
    provider = payment_method.code.upper()
    online = provider in payments.ONLINE_PROVIDERS
    staff = user.role in STAFF_CHANNELS
    if staff and not online:
        require_action(user, "especes")
    if not payment_method.active:
        raise ValidationError("Ce moyen de paiement n'est pas actif.")
    if not online and not staff:
        raise ValidationError("Ce moyen de paiement ne peut être encaissé que par un agent.")
    if online and provider != payments.FEDAPAY:
        raise ValidationError("Ce moyen de paiement n'est pas disponible pour un report.")
    if online and not settings.FEDAPAY_SECRET_KEY:
        raise ValidationError("Le paiement Mobile Money n'est pas disponible pour le moment.")
    if online and staff:
        from .services import is_plausible_phone

        if not is_plausible_phone(payer_phone):
            raise ValidationError("Saisissez le numéro Mobile Money du client.")
    if key:
        known = TicketReport.objects.filter(actor=user, idempotency_key=key).first()
        if known:
            if known.ticket_id != ticket.pk:
                raise ValidationError("Cette demande concerne un autre billet.")
            return _with_checkout(known, space)
    release_expired_holds()
    try:
        with transaction.atomic():
            trip = Trip.objects.select_for_update().filter(pk=trip_id).first() if str(trip_id).isdigit() else None
            locked = Ticket.objects.select_for_update(of=("self",)).select_related("trip", "seat", "passenger").get(pk=ticket.pk)
            _require_reportable(locked)
            if trip is None or not _trips_for(locked).filter(pk=trip.pk).exists() or not _trip_open_to(trip, user):
                raise ValidationError("Ce départ n'est pas possible pour ce report.")
            if locked.reports.filter(status=TicketReport.Status.PENDING).exists():
                raise SaleRefused("report_pending", "Un report est déjà en attente de paiement pour ce billet.")
            seat = _pick_seat(locked, trip, seat_id, controller=sells_front_seats(user))
            expires = timezone.now() + configured_hold_duration()
            seat.status, seat.hold_expires_at = Seat.Status.HELD, expires
            seat.save(update_fields=["status", "hold_expires_at", "updated_at"])
            report = TicketReport.objects.create(
                ticket=locked, actor=user, channel=channel, payment_method=payment_method, cash=not online,
                amount=report_fee(), payer_phone=payer_phone, idempotency_key=key,
                old_trip=locked.trip, new_trip=trip, old_departure_at=locked.trip.departure_at,
                new_departure_at=trip.departure_at, old_seat=locked.seat.number, seat=seat, new_seat=seat.number,
                hold_expires_at=expires,
            )
            if not online:
                _apply(report, locked)
    except IntegrityError as exc:
        raise SaleRefused("report_pending", "Un report est déjà en cours pour ce billet.") from exc
    return _with_checkout(report, space)


def _with_checkout(report, space):
    """La transaction est créée une seule fois, hors verrou ; un nouvel essai reprend la même."""
    if report.status == TicketReport.Status.PENDING and not report.external_id:
        payload = {
            "description": f"Axis Transport, report {report.ticket.reference}",
            "amount": report.amount, "currency": {"iso": "XOF"},
            "custom_metadata": {"report_id": report.pk},
        }
        callback = payments.checkout_callback_url(space)
        if callback:
            payload["callback_url"] = callback
        data = payments._fedapay_create_transaction(payload)
        if not data.get("id") or not data.get("payment_url"):
            raise ValidationError("Le service Mobile Money n'a pas ouvert de page de paiement. Réessayez.")
        report.external_id, report.payment_url = str(data["id"]), data["payment_url"]
        report.save(update_fields=["external_id", "payment_url", "updated_at"])
        # Surveillée par le rattrapage, comme toute transaction créée.
        PaymentAttempt.objects.create(
            provider=payments.FEDAPAY, external_id=report.external_id, ticket=report.ticket,
            amount=report.amount, currency="XOF",
        )
    return report


def _apply(report, ticket):
    """Change le billet de départ et de place. Appelé sous verrou, une seule fois par report."""
    if report.cash:
        lock_for_collection(report.actor)
    old = ticket.trip
    ticket.trip, ticket.seat = report.new_trip, report.seat
    ticket.save(update_fields=["trip", "seat", "updated_at"])
    Seat.objects.filter(pk=report.seat_id).update(status=Seat.Status.PAID, hold_expires_at=None, updated_at=timezone.now())
    report.status, report.done_at, report.new_seat = TicketReport.Status.DONE, timezone.now(), report.seat.number
    report.save(update_fields=["status", "done_at", "seat", "new_seat", "updated_at"])
    TicketStatusHistory.objects.create(
        ticket=ticket, from_status=ticket.status, to_status=ticket.status, changed_by=report.actor,
        note=(
            f"Report ({report.amount} FCFA, {report.payment_method.label}) : "
            f"{timezone.localtime(old.departure_at):%d/%m/%Y} siège {report.old_seat} → "
            f"{timezone.localtime(report.new_departure_at):%d/%m/%Y} siège {report.new_seat}"
        )[:255],
    )


def _recover_seat(report, ticket):
    """Payé après expiration : la même place, sinon une autre place ordinaire du même départ."""
    trip = Trip.objects.select_for_update().get(pk=report.new_trip_id)
    if trip.status not in {Trip.Status.SCHEDULED, Trip.Status.BOARDING} or trip.departure_at <= timezone.now():
        return False
    controller = sells_front_seats(report.actor)
    for seat_id in (report.seat_id, None):
        try:
            report.seat = _pick_seat(ticket, trip, seat_id, controller=controller)
            return True
        except ValidationError:
            continue
    return False


def settle_report(proof):
    """
    Paiement vérifié auprès du prestataire (retour du client, webhook ou rattrapage). Idempotent :
    un second message pour le même report ne change rien.
    """
    pk = str(proof.metadata.get("report_id", ""))
    found = TicketReport.objects.filter(pk=pk).first() if pk.isdigit() else None
    if found is None or found.external_id != proof.external_id:
        raise ValidationError("Aucun report rattaché à cette transaction.")
    with transaction.atomic():
        Trip.objects.select_for_update().get(pk=found.new_trip_id)
        ticket = Ticket.objects.select_for_update(of=("self",)).select_related("trip", "seat", "passenger").get(pk=found.ticket_id)
        report = TicketReport.objects.select_for_update(of=("self",)).select_related("seat", "new_trip", "payment_method", "actor", "ticket").get(pk=found.pk)
        if report.status in {TicketReport.Status.DONE, TicketReport.Status.REFUND_DUE}:
            return _settlement(report, ticket, created=False)
        if proof.currency != "XOF" or proof.amount != Decimal(report.amount):
            raise ValidationError(f"Montant payé ({proof.amount}) différent du montant dû ({report.amount}).")
        # Le billet a pu être reporté, scanné, annulé ou expirer entre-temps : l'argent est gardé en trace, rien n'est appliqué.
        usable = ticket.trip_id == report.old_trip_id and is_missed(ticket)
        usable = usable and ticket.reports.filter(status=TicketReport.Status.DONE).count() < max_reports()
        if usable and report.status == TicketReport.Status.EXPIRED:
            usable = _recover_seat(report, ticket)
        elif not usable and report.status == TicketReport.Status.PENDING:
            Seat.objects.filter(pk=report.seat_id, status=Seat.Status.HELD).update(status=Seat.Status.AVAILABLE, hold_expires_at=None)
        if usable and report.new_trip.status in {Trip.Status.CANCELLED, Trip.Status.COMPLETED}:
            usable = False
            Seat.objects.filter(pk=report.seat_id, status=Seat.Status.HELD).update(status=Seat.Status.AVAILABLE, hold_expires_at=None)
        if usable:
            _apply(report, ticket)
        else:
            report.status = TicketReport.Status.REFUND_DUE
            report.save(update_fields=["status", "updated_at"])
            payments.record_payment_incident(
                source=PaymentIncident.Source.WEBHOOK, reason=f"Report payé mais impossible à appliquer (billet {ticket.reference}).",
                external_id=proof.external_id, amount=proof.amount, currency=proof.currency, verified=True, booking=ticket.booking,
            )
    return _settlement(report, ticket, created=True)


def _settlement(report, ticket, *, created):
    due = report.status == TicketReport.Status.REFUND_DUE
    return payments.Settlement(target=report, tickets=[] if due else [ticket], transactions=[], created=created, refund_due=due)


def verify_report(report):
    if report.status in {TicketReport.Status.DONE, TicketReport.Status.REFUND_DUE} or not report.external_id:
        return report
    settle_report(payments.verify_fedapay_transaction(report.external_id))
    report.refresh_from_db()
    return report


def report_payload(report):
    return {
        "id": report.pk, "status": report.status, "status_display": report.get_status_display(),
        "ticket": report.ticket_id, "reference": report.ticket.reference, "amount_fcfa": report.amount,
        "payment_url": report.payment_url if report.status == TicketReport.Status.PENDING else "",
        "new_departure_at": timezone.localtime(report.new_departure_at), "new_seat": report.new_seat,
    }


def sync_missed_notifications(user):
    """Crée une notification par voyage raté, une seule fois ; appelée quand le client ouvre son espace."""
    tickets = Ticket.objects.filter(customer=user, status=Ticket.Status.ISSUED, trip__departure_at__lte=timezone.now()).select_related("trip__route")
    for ticket in tickets:
        state = report_state(ticket)
        if state is None or not state["can_report"]:
            continue
        ClientNotification.objects.get_or_create(
            kind=ClientNotification.Kind.TICKET_MISSED, ticket=ticket, trip=ticket.trip,
            defaults={"user": user, "text": (
                f"Voyage raté : billet {ticket.reference} du {timezone.localtime(ticket.trip.departure_at):%d/%m/%Y}. "
                f"Vous pouvez le reporter ({state['fee_fcfa']} FCFA) jusqu'au {valid_until(ticket):%d/%m/%Y}."
            )},
        )


# Texte provisoire, repris des mots d'Eddy (18/12/2026) ; le texte définitif sera donné plus tard.
FIRST_TRIP_THANKS_TEXT = (
    "Merci d'être passé dans notre agence pour votre transport. "
    "Nous espérons que vous avez passé un très bon voyage."
)


def sync_thanks_notification(user):
    """
    Remerciement après le premier voyage, une seule fois par client : le billet a été scanné et la journée
    du voyage est finie (ou le contrôleur a terminé le voyage). Créé quand le client ouvre son espace.
    """
    if ClientNotification.objects.filter(user=user, kind=ClientNotification.Kind.FIRST_TRIP_THANKS).exists():
        return
    today = timezone.localdate()
    ticket = (
        Ticket.objects.filter(customer=user, status__in=[Ticket.Status.CHECKED, Ticket.Status.COMPLETED])
        .filter(Q(trip__departure_at__date__lt=today) | Q(trip__status=Trip.Status.COMPLETED))
        .select_related("trip")
        .order_by("trip__departure_at")
        .first()
    )
    if ticket is None:
        return
    ClientNotification.objects.get_or_create(
        kind=ClientNotification.Kind.FIRST_TRIP_THANKS, ticket=ticket, trip=ticket.trip,
        defaults={"user": user, "text": FIRST_TRIP_THANKS_TEXT},
    )


# ─── Changement de date gratuit, avant le départ (décision d'Eddy du 13/12/2026) ─────────────────────
# Le client (ou l'agence pour lui) change de date sans payer, 2 fois au plus, jusqu'à l'heure du départ,
# vers un départ du même parcours dans la validité du billet (14 jours depuis la date d'origine).
NOT_CHANGEABLE = "Ce billet ne peut plus changer de date : le départ est passé, il a servi, ou les changements gratuits sont épuisés."


def free_changes_max():
    return _number("max_free_date_changes", 2)


def change_state(ticket):
    """None si le billet n'est pas concerné ; sinon ce que l'écran affiche (restant, validité)."""
    if ticket.status != Ticket.Status.ISSUED or ticket.trip.status == Trip.Status.CANCELLED:
        return None
    if ticket.trip.departure_at <= timezone.now():
        return None
    if ticket.controls.filter(result=TicketControl.Result.ACCEPTED).exists():
        return None
    remaining = max(0, free_changes_max() - ticket.date_changes.count())
    return {"can_change": remaining > 0, "remaining": remaining, "valid_until": valid_until(ticket).isoformat()}


def _change_trips(ticket):
    return (
        Trip.objects.select_related("route", "vehicle")
        .filter(
            route_id=ticket.trip.route_id, status__in=[Trip.Status.SCHEDULED, Trip.Status.BOARDING],
            departure_at__gt=timezone.now(), departure_at__date__lte=valid_until(ticket),
        )
        .exclude(pk=ticket.trip_id).order_by("departure_at")
    )


def change_options(ticket, user):
    from .sales_rules import ordinary_remaining

    state = change_state(ticket)
    if not state or not state["can_change"]:
        raise SaleRefused("date_change_closed", NOT_CHANGEABLE)
    release_expired_holds()
    trips = [
        {"trip": trip.pk, "departure_at": timezone.localtime(trip.departure_at), "available_seats": ordinary_remaining(trip, list(trip.seats.all()))}
        for trip in _change_trips(ticket)
    ]
    return {"state": state, "trips": trips}


def change_date(ticket, *, user, trip_id, seat_id=None, channel=""):
    """Déplace le billet sur un autre départ, sans paiement. Sous verrou : jamais deux changements en même temps."""
    from .grants import require_action
    from .services import refresh_seat_status

    require_action(user, "reporter")
    with transaction.atomic():
        locked = Ticket.objects.select_for_update().select_related("trip", "seat").get(pk=ticket.pk)
        state = change_state(locked)
        if not state or not state["can_change"]:
            raise SaleRefused("date_change_closed", NOT_CHANGEABLE)
        trip = Trip.objects.select_for_update().filter(pk=trip_id).first() if str(trip_id or "").isdigit() else None
        if trip is None or not _change_trips(locked).filter(pk=trip.pk).exists():
            raise ValidationError("Choisissez un départ du même trajet, avant la fin de validité du billet.")
        seat = _pick_seat(locked, trip, seat_id, controller=sells_front_seats(user))
        old_trip, old_seat = locked.trip, locked.seat
        TicketDateChange.objects.create(
            ticket=locked, actor=user, channel=channel[:16], old_trip=old_trip, new_trip=trip,
            old_departure_at=old_trip.departure_at, new_departure_at=trip.departure_at,
            old_seat=old_seat.number, new_seat=seat.number,
        )
        locked.trip, locked.seat = trip, seat
        locked.save(update_fields=["trip", "seat", "updated_at"])
        Seat.objects.filter(pk=seat.pk).update(status=Seat.Status.PAID, hold_expires_at=None, updated_at=timezone.now())
        refresh_seat_status(old_seat)  # l'ancienne place redevient libre si plus personne ne l'occupe
        TicketStatusHistory.objects.create(
            ticket=locked, from_status=locked.status, to_status=locked.status, changed_by=user,
            note=(
                f"Changement de date gratuit : {timezone.localtime(old_trip.departure_at):%d/%m/%Y %H:%M} siège {old_seat.number} → "
                f"{timezone.localtime(trip.departure_at):%d/%m/%Y %H:%M} siège {seat.number}"
            )[:255],
        )
    return locked
