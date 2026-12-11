from django.apps import AppConfig


class InvoicingConfig(AppConfig):
    """Facturation normalisée e-MECeF (DGI Bénin), isolée du reste : toute modification après
    approbation de la DGI impose une nouvelle auto-déclaration."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.invoicing"
    verbose_name = "Facturation normalisée"
