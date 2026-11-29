from django.db import migrations

ONLINE = {"FEDAPAY", "KKIAPAY", "SIMULATION"}


def backfill(apps, schema_editor):
    """Espèces déjà encaissées : billet, par le reçu du guichet ; colis, par la note d'encaissement de son historique."""
    Transaction = apps.get_model("core", "Transaction")
    PaymentReceipt = apps.get_model("core", "PaymentReceipt")
    History = apps.get_model("core", "ParcelStatusHistory")
    for row in Transaction.objects.filter(status="SUCCEEDED", collected_by__isnull=True).select_related("payment_method"):
        if row.payment_method.code.upper() in ONLINE:
            continue
        agent = None
        if row.ticket_id:
            receipt = PaymentReceipt.objects.filter(external_id=row.external_reference, source="COUNTER").first()
            agent = receipt.recorded_by_id if receipt and row.external_reference else None
        elif row.parcel_id:
            note = History.objects.filter(parcel_id=row.parcel_id, note__startswith="Payé en espèces").order_by("-changed_at").first()
            agent = note.changed_by_id if note else None
        if agent:
            row.collected_by_id = agent
            row.save(update_fields=["collected_by"])


class Migration(migrations.Migration):
    dependencies = [("core", "0039_transaction_collected_by")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
