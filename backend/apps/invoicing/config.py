"""Réglages e-MECeF lus dans l'environnement ; aucune valeur réelle dans le code."""
from django.conf import settings

TAX_GROUPS = {"A", "B", "C", "D", "E", "F"}


def is_production_url(url):
    return url.rstrip("/") == settings.EMECEF_PRODUCTION_BASE_URL.rstrip("/")


def problems():
    """Raisons pour lesquelles la facturation ne peut pas tourner (liste vide = réglages complets)."""
    found = []
    if not settings.EMECEF_TOKEN:
        found.append("EMECEF_TOKEN est vide : ajoutez le jeton de l'e-MCF dans l'environnement.")
    if not settings.EMECEF_IFU:
        found.append("EMECEF_IFU est vide : indiquez l'IFU d'Axis.")
    if settings.EMECEF_TAX_GROUP not in TAX_GROUPS:
        found.append("EMECEF_TAX_GROUP absent ou invalide (A à F) : le groupe de taxation est fourni par le comptable.")
    if not settings.EMECEF_BASE_URL.startswith("https://"):
        found.append("EMECEF_BASE_URL doit commencer par https://.")
    if is_production_url(settings.EMECEF_BASE_URL) and not settings.EMECEF_ALLOW_PRODUCTION:
        found.append("EMECEF_BASE_URL vise le serveur de PRODUCTION : refusé tant que EMECEF_ALLOW_PRODUCTION n'est pas à true.")
    return found


def can_call_api():
    """Appel possible (jeton présent, adresse admise), même si la facturation n'est pas activée."""
    return bool(settings.EMECEF_TOKEN) and settings.EMECEF_BASE_URL.startswith("https://") and not (
        is_production_url(settings.EMECEF_BASE_URL) and not settings.EMECEF_ALLOW_PRODUCTION
    )


def active():
    """Facturation réellement en marche : activée ET réglages complets."""
    return settings.EMECEF_ENABLED and not problems()
