"""Clôture de caisse : période du service, montant attendu, enregistrement non modifiable."""
from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from .cash_lock import lock_for_closing
from .models import CashHandover, TicketReport, Transaction, User
from .payments import ONLINE_PROVIDERS

CLOSING_ROLES = {User.Role.COUNTER, User.Role.CONTROLLER}


def cash_transactions(agent):
    """
    Espèces reçues par cet agent : billets et colis, hors paiements en ligne. Les lignes d'avant l'enregistrement
    de l'agent (collected_by vide) reviennent au vendeur du billet.
    """
    rows = Transaction.objects.filter(status=Transaction.Status.SUCCEEDED).filter(
        Q(collected_by=agent) | Q(collected_by__isnull=True, ticket__booking__sold_by=agent)
    )
    for code in ONLINE_PROVIDERS:
        rows = rows.exclude(payment_method__code__iexact=code)
    return rows


def cash_reports(agent):
    """Frais de report encaissés en espèces par cet agent."""
    return TicketReport.objects.filter(actor=agent, cash=True, status=TicketReport.Status.DONE)


def period_start_for(agent):
    """Après la dernière clôture ; pour la première, au premier encaissement en espèces (sinon maintenant)."""
    last = CashHandover.objects.filter(agent=agent, corrects__isnull=True).order_by("-period_end").first()
    if last:
        return last.period_end
    firsts = [
        cash_transactions(agent).order_by("created_at").values_list("created_at", flat=True).first(),
        cash_reports(agent).order_by("done_at").values_list("done_at", flat=True).first(),
    ]
    return min((moment for moment in firsts if moment), default=timezone.now())


def cash_breakdown(agent, start, end):
    """Espèces reçues dans la période, par catégorie. Seule source de la clôture, du résumé de l'agent et du bilan."""
    rows = cash_transactions(agent).filter(created_at__gte=start, created_at__lt=end)
    total = lambda queryset: int(queryset.aggregate(total=Sum("amount"))["total"] or 0)  # noqa: E731
    parts = {
        "tickets_fcfa": total(rows.filter(ticket__isnull=False)),
        "reports_fcfa": total(cash_reports(agent).filter(done_at__gte=start, done_at__lt=end)),
        "parcels_fcfa": total(rows.filter(parcel__isnull=False)),
        # Location : aucun écran ne l'encaisse aujourd'hui ; comptée si elle l'était, jamais perdue.
        "other_fcfa": total(rows.filter(ticket__isnull=True, parcel__isnull=True)),
    }
    return {**parts, "total_fcfa": sum(parts.values())}


def day_bounds(day):
    start = timezone.make_aware(datetime.combine(day, time.min))
    return start, start + timedelta(days=1)


def expected_between(agent, start, end):
    return cash_breakdown(agent, start, end)["total_fcfa"]


def _declared(value):
    try:
        amount = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValidationError("Montant déclaré : un nombre entier de francs CFA.")
    if amount < 0:
        raise ValidationError("Montant déclaré : un nombre entier de francs CFA.")
    return amount


@transaction.atomic
def close_cash(*, agent, declared, received_by, note=""):
    if agent.role not in CLOSING_ROLES:
        raise ValidationError("La clôture concerne un agent du guichet ou un contrôleur.")
    lock_for_closing(agent)  # aucun encaissement en cours ne peut échapper à cette clôture et à la suivante
    User.objects.select_for_update().get(pk=agent.pk)  # deux clôtures simultanées du même agent : l'une attend
    declared = _declared(declared)
    start, end = period_start_for(agent), timezone.now()
    expected = expected_between(agent, start, end)
    try:
        with transaction.atomic():
            return CashHandover.objects.create(
                agent=agent, period_start=start, period_end=end, expected_fcfa=expected, declared_fcfa=declared,
                difference_fcfa=declared - expected, received_by=received_by, note=str(note or "")[:300],
            )
    except IntegrityError:
        raise ValidationError("Une clôture existe déjà pour cette période.")


@transaction.atomic
def correct_cash(*, original, declared, received_by, note):
    """Correction : nouvelle ligne sur la même période, l'originale reste telle quelle."""
    if original.corrects_id:
        original = original.corrects
    note = str(note or "").strip()
    if not note:
        raise ValidationError("Indiquez le motif de la correction.")
    declared = _declared(declared)
    return CashHandover.objects.create(
        agent=original.agent, period_start=original.period_start, period_end=original.period_end,
        expected_fcfa=original.expected_fcfa, declared_fcfa=declared, difference_fcfa=declared - original.expected_fcfa,
        received_by=received_by, corrects=original, note=note[:300],
    )
