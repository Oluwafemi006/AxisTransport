"""
Annulation d'une vente faite par erreur (aucun argent gardé), décidée par Eddy le 04/12/2026.

Vendeur (guichet, contrôleur) : son propre billet, payé en espèces, dans les AXIS_SALE_VOID_MINUTES minutes
après la vente. Administrateur : tout billet payé en espèces, sans délai.
Le billet est annulé (place libérée) et l'encaissement sort des espèces à remettre. Motif obligatoire, journalisé
dans l'historique du billet. Refusé si la caisse a déjà été clôturée après la vente : la clôture ne change jamais.
Un billet payé en Mobile Money ne s'annule pas ici : l'argent est chez le prestataire (« Annuler » de /admin).
Billet déjà annulé avec « Annuler » (place libérée, espèces encore comptées) : l'administrateur peut encore en
retirer l'encaissement ; l'historique du billet le note.
"""
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .cash_lock import lock_for_closing
from .models import Booking, CashHandover, Ticket, TicketStatusHistory, Transaction, User
from .services import is_cash, transition_ticket

VOIDABLE = (Ticket.Status.PAID, Ticket.Status.ISSUED)


def void_window_minutes():
    return max(0, int(settings.AXIS_SALE_VOID_MINUTES))


def can_void(ticket, user, at=None):
    """Indication pour l'écran (le bouton) ; la décision reste celle de void_sale_ticket."""
    if ticket.status not in VOIDABLE or not ticket.booking_id or not ticket.booking.sold_by_id:
        return False
    if user.role == User.Role.ADMIN:
        return True
    at = at or timezone.now()
    return ticket.booking.sold_by_id == user.pk and at - ticket.booking.created_at <= timedelta(minutes=void_window_minutes())


@transaction.atomic
def void_sale_ticket(ticket_id, *, actor, note):
    note = str(note or "").strip()[:200]  # l'historique du billet garde 255 caractères
    if not note:
        raise ValidationError("Indiquez le motif de l'annulation.")
    ticket = (
        Ticket.objects.select_for_update()
        .select_related("booking__sold_by")
        .filter(pk=ticket_id, booking__sold_by__isnull=False)
        .first()
    )
    if ticket is None:
        raise ValidationError("Billet introuvable parmi les ventes du personnel.")
    admin = actor.role == User.Role.ADMIN
    if not admin and ticket.booking.sold_by_id != actor.pk:
        raise PermissionDenied("Ce billet a été vendu par un autre agent : demandez à l'administrateur.")
    already_cancelled = admin and ticket.status == Ticket.Status.CANCELLED
    if ticket.status not in VOIDABLE and not already_cancelled:
        raise ValidationError(f"Ce billet ne peut plus être annulé (statut : {ticket.get_status_display().lower()}).")
    minutes = void_window_minutes()
    if not admin and timezone.now() - ticket.booking.created_at > timedelta(minutes=minutes):
        raise ValidationError(
            f"Une vente s'annule dans les {minutes} minutes qui suivent. Au-delà, demandez à l'administrateur."
        )
    payments = list(
        Transaction.objects.select_for_update()
        .select_related("payment_method")
        .filter(ticket=ticket, status=Transaction.Status.SUCCEEDED)
    )
    if already_cancelled and not payments:
        raise ValidationError("Ce billet est déjà annulé et aucun encaissement n'est plus compté pour lui.")
    if any(not is_cash(payment.payment_method) for payment in payments):
        raise ValidationError(
            "Billet payé en Mobile Money : il ne s'annule pas ici. L'administrateur l'annule depuis /admin « Billets »."
        )
    for payment in payments:
        agent = payment.collected_by or ticket.booking.sold_by
        lock_for_closing(agent)
        closed = CashHandover.objects.filter(agent=agent, corrects__isnull=True, period_end__gt=payment.created_at)
        if closed.exists():
            raise ValidationError(
                "La caisse a déjà été clôturée après cette vente : l'administrateur doit l'annuler et corriger la clôture."
            )
        payment.status = Transaction.Status.REFUNDED
        payment.save(update_fields=["status", "updated_at"])
    if already_cancelled:
        TicketStatusHistory.objects.create(
            ticket=ticket, from_status=ticket.status, to_status=ticket.status, changed_by=actor, manual=True,
            note=f"Encaissement retiré, vente par erreur : {note}",
        )
    else:
        ticket = transition_ticket(ticket, Ticket.Status.CANCELLED, actor=actor, note=f"Vente annulée par erreur : {note}", manual=True)
    booking = Booking.objects.select_for_update().get(pk=ticket.booking_id)
    still_active = booking.tickets.exclude(
        status__in=[Ticket.Status.CANCELLED, Ticket.Status.EXPIRED, Ticket.Status.REFUNDED]
    ).exists()
    if not still_active and booking.status != Booking.Status.CANCELLED:
        booking.status = Booking.Status.CANCELLED
        booking.save(update_fields=["status", "updated_at"])
    return ticket
