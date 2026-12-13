"""Facture normalisée e-MECeF : demandée par le client (IFU), une facture par billet."""
from django.db import models


class InvoiceRequest(models.Model):
    """IFU saisi à l'achat : sans cette demande, aucun billet de la réservation n'est normalisé."""

    booking = models.OneToOneField("core.Booking", on_delete=models.CASCADE, related_name="invoice_request")
    ifu = models.CharField("IFU du client", max_length=13)
    name = models.CharField("Nom ou raison sociale du client", max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Demande de facture normalisée · réservation {self.booking_id}"


class NormalizedInvoice(models.Model):
    class Kind(models.TextChoices):
        SALE = "FV", "Facture de vente"
        CREDIT = "FA", "Facture d'avoir"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Non normalisée (à envoyer)"
        SENT = "SENT", "En attente de confirmation"
        NORMALIZED = "NORMALIZED", "Normalisée"
        CANCELLED = "CANCELLED", "Annulée"
        ERROR = "ERROR", "Erreur"
        TO_CHECK = "TO_CHECK", "À vérifier"

    ticket = models.ForeignKey("core.Ticket", on_delete=models.PROTECT, related_name="normalized_invoices")
    kind = models.CharField(max_length=2, choices=Kind.choices, default=Kind.SALE)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    client_ifu = models.CharField(max_length=13, blank=True)
    client_name = models.CharField(max_length=200, blank=True)
    amount = models.PositiveIntegerField("Montant envoyé (FCFA)")
    uid = models.CharField(max_length=36, blank=True)
    dgi_total = models.IntegerField(null=True, blank=True)
    code_mecef = models.CharField("Code MECeF/DGI", max_length=40, blank=True)
    qr_code = models.CharField(max_length=120, blank=True)
    counters = models.CharField(max_length=40, blank=True)
    nim = models.CharField(max_length=20, blank=True)
    dgi_datetime = models.CharField("Date et heure DGI", max_length=19, blank=True)
    error_code = models.CharField(max_length=10, blank=True)
    error_desc = models.CharField(max_length=300, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            # Jamais deux factures de vente pour un même billet.
            models.UniqueConstraint(fields=["ticket", "kind"], name="invoicing_one_invoice_per_ticket_kind"),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} · billet {self.ticket_id} · {self.get_status_display()}"
