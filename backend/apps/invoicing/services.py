"""
Facture normalisée e-MECeF, une par billet, seulement si le client a donné son IFU.
Flux (spécification DGI v1.0) : demande de facture -> comparaison des totaux -> confirmation
(ou annulation si écart). La DGI indisponible n'empêche jamais la vente : la facture reste
« non normalisée » et la commande emecef_relancer la renvoie plus tard.
"""
import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction

from . import client, config
from .models import InvoiceRequest, NormalizedInvoice

logger = logging.getLogger("axis.invoicing")

ONLINE_CODES = {"FEDAPAY", "KKIAPAY"}
CASH_HINTS = ("ESPECE", "ESPÈCE", "CASH")
ONLINE_OPERATOR = "Vente en ligne"
# Erreur DGI 20 : « la facture n'existe pas ou elle est déjà finalisée / annulée ».
ALREADY_FINALIZED = "20"


def clean_ifu(value):
    """IFU du client : chiffres seulement, 13 (longueur de la spécification). Vide = pas de demande."""
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if not digits:
        return ""
    if len(digits) != 13:
        raise ValidationError("IFU invalide : il compte 13 chiffres. Laissez le champ vide si vous ne voulez pas de facture normalisée.")
    return digits


def record_request(booking, data):
    """À la vente : garde l'IFU (facultatif) du client. Rien n'est enregistré sans IFU."""
    ifu = clean_ifu(data.get("invoice_ifu"))
    if not ifu:
        return None
    name = " ".join(str(data.get("invoice_name") or "").split())[:200]
    request, _ = InvoiceRequest.objects.update_or_create(booking=booking, defaults={"ifu": ifu, "name": name})
    return request


def tickets_issued(tickets):
    """Après émission : prépare une facture par billet demandé, puis l'envoie une fois la vente enregistrée."""
    created = []
    for ticket in tickets:
        request = InvoiceRequest.objects.filter(booking_id=ticket.booking_id).first() if ticket.booking_id else None
        if request is None:
            continue
        invoice, made = NormalizedInvoice.objects.get_or_create(
            ticket=ticket, kind=NormalizedInvoice.Kind.SALE,
            defaults={"client_ifu": request.ifu, "client_name": request.name, "amount": int(ticket.amount)},
        )
        if made:
            created.append(invoice.pk)
    if created and config.active():
        transaction.on_commit(lambda: [send_safely(pk) for pk in created])
    return created


def send_safely(invoice_id):
    """Envoi sans jamais casser la vente : toute erreur est enregistrée sur la facture."""
    try:
        return normalize(invoice_id)
    except Exception:  # noqa: BLE001 - la vente est déjà faite ; l'erreur est gardée pour la relance
        logger.exception("Facture normalisée %s : erreur inattendue.", invoice_id)
        NormalizedInvoice.objects.filter(pk=invoice_id).exclude(status=NormalizedInvoice.Status.NORMALIZED).update(
            status=NormalizedInvoice.Status.ERROR, error_desc="Erreur inattendue du serveur Axis (voir le journal)."
        )
        return None


def payment_type(ticket):
    """Mode réel du paiement du billet, au format DGI (ESPECES par défaut selon la spécification)."""
    paid = ticket.transactions.filter(status="SUCCEEDED").select_related("payment_method").first()
    code = (paid.payment_method.code if paid else "").upper()
    if code in ONLINE_CODES:
        return "MOBILEMONEY"
    if any(hint in code for hint in CASH_HINTS) or not code:
        return "ESPECES"
    return "AUTRE"


def operator_name(ticket):
    seller = getattr(ticket.booking, "sold_by", None) if ticket.booking_id else None
    if seller is None:
        return ONLINE_OPERATOR
    return (seller.get_full_name() or seller.username)[:100]


def build_payload(invoice):
    ticket = invoice.ticket
    label = ticket.segment_label or "Transport"
    payload = {
        "ifu": settings.EMECEF_IFU,
        "type": invoice.kind,
        "items": [{"name": f"Billet {label}"[:100], "price": invoice.amount, "quantity": 1, "taxGroup": settings.EMECEF_TAX_GROUP}],
        "operator": {"name": operator_name(ticket)},
        "payment": [{"name": payment_type(ticket), "amount": invoice.amount}],
    }
    client_part = {"ifu": invoice.client_ifu}
    if invoice.client_name:
        client_part["name"] = invoice.client_name
    payload["client"] = client_part
    return payload


def _fail(invoice, status, code="", desc=""):
    invoice.status = status
    invoice.error_code = str(code or "")[:10]
    invoice.error_desc = str(desc or "")[:300]
    invoice.save(update_fields=["status", "error_code", "error_desc", "updated_at"])
    logger.warning("Facture normalisée %s : %s (%s).", invoice.pk, invoice.get_status_display(), invoice.error_code or "-")
    return invoice


def _store_security(invoice, elements):
    invoice.code_mecef = str(elements.get("codeMECeFDGI") or "")[:40]
    invoice.qr_code = str(elements.get("qrCode") or "")[:120]
    invoice.counters = str(elements.get("counters") or "")[:40]
    invoice.nim = str(elements.get("nim") or "")[:20]
    invoice.dgi_datetime = str(elements.get("dateTime") or "")[:19]
    invoice.status = NormalizedInvoice.Status.NORMALIZED
    invoice.error_code = invoice.error_desc = ""
    invoice.save()
    logger.info("Facture normalisée %s : confirmée par la DGI.", invoice.pk)  # jamais le code MECeF ici
    return invoice


def _confirm(invoice):
    elements = client.finalize(invoice.uid, "confirm")
    if elements.get("errorCode"):
        if str(elements.get("errorCode")) == ALREADY_FINALIZED:
            # Peut-être déjà confirmée (réponse perdue) : l'API ne permet pas de relire une facture finalisée.
            return _fail(invoice, NormalizedInvoice.Status.TO_CHECK, elements.get("errorCode"), elements.get("errorDesc"))
        return _fail(invoice, NormalizedInvoice.Status.ERROR, elements.get("errorCode"), elements.get("errorDesc"))
    if not elements.get("codeMECeFDGI"):
        return _fail(invoice, NormalizedInvoice.Status.TO_CHECK, "", "Confirmation sans code MECeF : à vérifier.")
    return _store_security(invoice, elements)


def normalize(invoice_id):
    """Envoie une facture à l'e-MCF. Verrou sur la ligne : jamais deux certifications du même billet."""
    with transaction.atomic():
        invoice = NormalizedInvoice.objects.select_for_update(of=("self",)).select_related("ticket__booking__sold_by").get(pk=invoice_id)
        if invoice.status in {NormalizedInvoice.Status.NORMALIZED, NormalizedInvoice.Status.CANCELLED, NormalizedInvoice.Status.TO_CHECK}:
            return invoice
        if config.problems():
            return _fail(invoice, NormalizedInvoice.Status.PENDING, "", " ".join(config.problems()))
        invoice.attempts += 1
        invoice.save(update_fields=["attempts", "updated_at"])
        try:
            if invoice.uid:
                # Nouvel essai après coupure : d'abord l'état de la demande déjà envoyée.
                details = client.invoice_details(invoice.uid)
                if details.get("errorCode"):
                    code = str(details.get("errorCode"))
                    status = NormalizedInvoice.Status.TO_CHECK if code == ALREADY_FINALIZED else NormalizedInvoice.Status.ERROR
                    return _fail(invoice, status, code, details.get("errorDesc"))
                return _confirm(invoice)
            answer = client.create_invoice(build_payload(invoice))
            if answer.get("errorCode") or not answer.get("uid"):
                return _fail(invoice, NormalizedInvoice.Status.ERROR, answer.get("errorCode"), answer.get("errorDesc") or "Réponse sans uid.")
            invoice.uid = str(answer["uid"])[:36]
            invoice.dgi_total = answer.get("total")
            invoice.status = NormalizedInvoice.Status.SENT
            invoice.save(update_fields=["uid", "dgi_total", "status", "updated_at"])
            # Contrôle demandé par la DGI : ses totaux contre notre propre calcul.
            if invoice.dgi_total != invoice.amount:
                client.finalize(invoice.uid, "cancel")
                return _fail(
                    invoice, NormalizedInvoice.Status.CANCELLED, "",
                    f"Total DGI {invoice.dgi_total} différent du montant Axis {invoice.amount} : demande annulée.",
                )
            return _confirm(invoice)
        except client.EmecefError as exc:
            # Réseau ou serveur indisponible : la facture reste à relancer (uid gardé s'il existe).
            status = NormalizedInvoice.Status.SENT if invoice.uid else NormalizedInvoice.Status.PENDING
            return _fail(invoice, status, exc.error_code or (exc.http_status or ""), str(exc))


def print_block(ticket):
    """Mentions de la facture normalisée sur le billet : seulement si la DGI l'a confirmée, jamais de faux code."""
    invoice = ticket.normalized_invoices.filter(kind=NormalizedInvoice.Kind.SALE, status=NormalizedInvoice.Status.NORMALIZED).first()
    if invoice is None:
        return None
    return {
        "code_mecef": invoice.code_mecef,
        "nim": invoice.nim,
        "counters": invoice.counters,
        "date_time": invoice.dgi_datetime,
        "qr_code": invoice.qr_code,
        "client_ifu": invoice.client_ifu,
        "client_name": invoice.client_name,
    }
