"""Routes du report : personnel (/staff/reports/) et client (/client/reports/, /client/notifications/)."""
from django.core.exceptions import ImproperlyConfigured
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from .models import ClientNotification, PaymentMethod, Ticket, TicketReport, User
from .payments import STAFF_RETURN_SPACES
from .permissions import IsClient, IsControllerOrAdmin, IsOperationsStaff
from .sales_rules import sale_channel
from .ticket_reports import (
    STAFF_CHANNELS, change_date, change_options, report_options, report_payload, start_report, sync_missed_notifications, sync_thanks_notification,
    verify_report,
)
from .views import service_validation_error


def change_options_left(ticket):
    from .ticket_reports import free_changes_max

    return free_changes_max() - ticket.date_changes.count()


class _ReportViewSet(viewsets.GenericViewSet):
    queryset = TicketReport.objects.select_related("ticket", "seat", "new_trip", "payment_method", "actor")

    def _tickets(self):
        raise NotImplementedError

    def _ticket(self, value):
        value = str(value or "").strip()
        wanted = Q(reference__iexact=value)
        if value.isdigit():
            wanted |= Q(pk=int(value))
        elif len(value) == 36:
            wanted |= Q(qr_token=value)
        try:
            return get_object_or_404(self._tickets(), wanted)
        except DjangoValidationError:
            raise ValidationError({"ticket": "Ticket introuvable."})

    @action(detail=False, methods=["get"])
    def options(self, request):
        try:
            return Response(report_options(self._ticket(request.query_params.get("ticket")), request.user))
        except (DjangoValidationError, ImproperlyConfigured) as exc:
            raise service_validation_error(exc)

    def _start(self, request, *, channel, space=None, **extra):
        method = PaymentMethod.objects.filter(pk=request.data.get("payment_method"), active=True).first()
        if method is None:
            raise ValidationError({"payment_method": "Moyen de paiement introuvable ou inactif."})
        try:
            report = start_report(
                self._ticket(request.data.get("ticket")), user=request.user, trip_id=request.data.get("trip"),
                payment_method=method, channel=channel, space=space,
                key=str(request.data.get("idempotency_key") or "")[:64], **extra,
            )
        except (DjangoValidationError, ImproperlyConfigured) as exc:
            raise service_validation_error(exc, staff=request.user.role in STAFF_CHANNELS)
        return Response(report_payload(report), status=201)

    # Changement de date gratuit avant le départ (2 au plus) : départs possibles, puis changement.
    @action(detail=False, methods=["get"], url_path="change-options")
    def change_options(self, request):
        try:
            return Response(change_options(self._ticket(request.query_params.get("ticket")), request.user))
        except (DjangoValidationError, ImproperlyConfigured) as exc:
            raise service_validation_error(exc)

    @action(detail=False, methods=["post"], url_path="change")
    def change(self, request):
        ticket = self._ticket(request.data.get("ticket"))
        channel = STAFF_CHANNELS.get(request.user.role) or sale_channel(request)[0].upper()
        try:
            moved = change_date(ticket, user=request.user, trip_id=request.data.get("trip"), seat_id=request.data.get("seat"), channel=channel)
        except (DjangoValidationError, ImproperlyConfigured) as exc:
            raise service_validation_error(exc, staff=request.user.role in STAFF_CHANNELS)
        return Response({
            "reference": moved.reference, "departure_at": timezone.localtime(moved.trip.departure_at),
            "seat": moved.seat.number, "remaining": max(0, (change_options_left(moved))),
        })

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        report = get_object_or_404(self.get_queryset(), pk=pk)
        try:
            return Response(report_payload(verify_report(report)))
        except DjangoValidationError as exc:
            raise service_validation_error(exc)


class StaffReportViewSet(_ReportViewSet):
    permission_classes = [IsControllerOrAdmin]

    def get_permissions(self):
        # Changement de date gratuit : tout le personnel (guichet compris), le report payant reste comme avant.
        if self.action in {"change_options", "change"}:
            return [IsOperationsStaff()]
        return super().get_permissions()

    def _tickets(self):
        return Ticket.objects.all()

    def list(self, request):
        rows = self.get_queryset()
        if request.user.role != User.Role.ADMIN:
            rows = rows.filter(actor=request.user)
        return Response([
            {
                **report_payload(row), "channel": row.channel, "cash": row.cash, "payment_method": row.payment_method.label,
                "actor": (row.actor.get_full_name() or row.actor.username) if row.actor else "",
                "old_departure_at": timezone.localtime(row.old_departure_at), "old_seat": row.old_seat,
                "created_at": timezone.localtime(row.created_at),
            }
            for row in rows[:200]
        ])

    def create(self, request):
        space = str(request.data.get("espace") or "").strip() or None
        if space is not None and space not in STAFF_RETURN_SPACES:
            raise ValidationError({"espace": "Espace inconnu."})
        return self._start(
            request, channel=STAFF_CHANNELS[request.user.role], space=space, seat_id=request.data.get("seat"),
            payer_phone=str(request.data.get("payer_phone") or "").strip()[:32],
        )


class ClientReportViewSet(_ReportViewSet):
    permission_classes = [IsClient]

    def get_queryset(self):
        return super().get_queryset().filter(ticket__customer=self.request.user)

    def _tickets(self):
        return Ticket.objects.filter(customer=self.request.user)

    def create(self, request):
        return self._start(request, channel=sale_channel(request)[0].upper())


class ClientNotificationViewSet(viewsets.GenericViewSet):
    permission_classes = [IsClient]

    def list(self, request):
        sync_missed_notifications(request.user)
        sync_thanks_notification(request.user)
        rows = ClientNotification.objects.filter(user=request.user)[:50]
        return Response([
            {"id": row.pk, "kind": row.kind, "ticket": row.ticket_id, "text": row.text,
             "created_at": timezone.localtime(row.created_at), "read": row.read_at is not None}
            for row in rows
        ])

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        row = get_object_or_404(ClientNotification, pk=pk, user=request.user)
        row.read_at = row.read_at or timezone.now()
        row.save(update_fields=["read_at"])
        return Response({"read": True})
