from django.core.management.base import BaseCommand

from apps.invoicing import config, services
from apps.invoicing.models import NormalizedInvoice


class Command(BaseCommand):
    help = "Renvoie à l'e-MCF les factures normalisées pas encore confirmées (DGI indisponible au moment de la vente)."

    def add_arguments(self, parser):
        parser.add_argument("--limite", type=int, default=10, help="Nombre maximal de factures (la DGI en garde 10 en attente).")

    def handle(self, *args, **options):
        if not config.active():
            self.stdout.write(self.style.WARNING("Facturation coupée ou réglages incomplets : rien n'est envoyé."))
            for problem in config.problems():
                self.stdout.write(f"- {problem}")
            return
        waiting = NormalizedInvoice.objects.filter(
            # Une erreur renvoyée par la DGI (IFU refusé…) n'est pas relancée en boucle : elle se vérifie.
            status__in=[NormalizedInvoice.Status.PENDING, NormalizedInvoice.Status.SENT]
        ).order_by("created_at").values_list("pk", flat=True)[: options["limite"]]
        for pk in waiting:
            invoice = services.send_safely(pk)
            label = invoice.get_status_display() if invoice else "erreur"
            self.stdout.write(f"Facture {pk} : {label}")
