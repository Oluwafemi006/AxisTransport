from django.conf import settings
from django.core.management.base import BaseCommand

from apps.invoicing import client, config


class Command(BaseCommand):
    help = "Vérifie les réglages e-MECeF ; avec --appeler, interroge l'état du serveur e-MCF (aucune facture créée)."

    def add_arguments(self, parser):
        parser.add_argument("--appeler", action="store_true", help="Interroger le serveur e-MCF (lecture seule).")

    def handle(self, *args, **options):
        server = "PRODUCTION" if config.is_production_url(settings.EMECEF_BASE_URL) else "TEST"
        self.stdout.write(f"Serveur visé : {server} ({settings.EMECEF_BASE_URL})")
        self.stdout.write(f"Facturation activée (EMECEF_ENABLED) : {'oui' if settings.EMECEF_ENABLED else 'non'}")
        self.stdout.write(f"Jeton : {'présent' if settings.EMECEF_TOKEN else 'absent'}")  # jamais sa valeur
        self.stdout.write(f"IFU : {'présent' if settings.EMECEF_IFU else 'absent'}")
        self.stdout.write(f"Groupe de taxation : {settings.EMECEF_TAX_GROUP or 'absent'}")
        for problem in config.problems():
            self.stdout.write(self.style.WARNING(f"- {problem}"))
        if not config.problems():
            self.stdout.write(self.style.SUCCESS("Réglages complets."))
        if not options["appeler"]:
            return
        try:
            status = client.invoice_status()
        except client.EmecefError as exc:
            self.stdout.write(self.style.ERROR(f"Échec : {exc}"))
            return
        nim = status.get("nim") or status.get("nime") or ""  # la spécification écrit les deux
        self.stdout.write(self.style.SUCCESS("Serveur e-MCF joignable, jeton accepté."))
        self.stdout.write(f"API opérationnelle : {status.get('status')} · version {status.get('version', '')}")
        self.stdout.write(f"NIM : {nim or 'inconnu'} · jeton valable jusqu'au : {status.get('tokenValid', 'inconnu')}")
        ifu = str(status.get("ifu") or "")
        if settings.EMECEF_IFU and ifu and ifu != settings.EMECEF_IFU:
            self.stdout.write(self.style.WARNING("L'IFU du jeton diffère de EMECEF_IFU : vérifiez les deux."))
        self.stdout.write(f"Demandes en attente : {status.get('pendingRequestsCount', 0)}")
