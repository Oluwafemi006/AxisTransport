"""Client HTTP de l'API e-MCF (spécification DGI v1.0). Le jeton n'est jamais journalisé."""
import requests
from django.conf import settings

from . import config


class EmecefError(Exception):
    """Erreur de l'API ou du réseau, avec le code HTTP ou le code d'erreur DGI quand il existe."""

    def __init__(self, message, *, http_status=None, error_code=""):
        super().__init__(message)
        self.http_status = http_status
        self.error_code = str(error_code or "")


def _request(method, path, *, payload=None):
    if not config.can_call_api():
        raise EmecefError("Appel refusé : jeton absent ou adresse du serveur non admise.")
    url = f"{settings.EMECEF_BASE_URL}/{path.lstrip('/')}"
    headers = {
        "Authorization": f"Bearer {settings.EMECEF_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    try:
        response = requests.request(
            method, url, json=payload, headers=headers,
            timeout=(settings.EMECEF_CONNECT_TIMEOUT, settings.EMECEF_READ_TIMEOUT),
        )
    except requests.RequestException as exc:
        raise EmecefError(f"Serveur e-MCF injoignable ({exc.__class__.__name__}).") from exc
    if response.status_code == 401:
        raise EmecefError("Jeton refusé par l'e-MCF (401) : jeton invalide, expiré ou d'un autre serveur.", http_status=401)
    if response.status_code != 200:
        raise EmecefError(f"Réponse e-MCF inattendue : HTTP {response.status_code}.", http_status=response.status_code)
    try:
        return response.json()
    except ValueError as exc:
        raise EmecefError("Réponse e-MCF illisible (pas du JSON).", http_status=200) from exc


def invoice_status():
    """GET {API}/invoice/ : état de l'API, du jeton et des demandes en attente (spécification 1.1)."""
    return _request("GET", "invoice/")


def info_status():
    """GET {API}/info/status : liste des e-MCF du contribuable (spécification 2.1)."""
    return _request("GET", "info/status")


def create_invoice(payload):
    """POST {API}/invoice/ : données de la facture ; renvoie uid et totaux (spécification 1.2)."""
    return _request("POST", "invoice/", payload=payload)


def invoice_details(uid):
    """GET {API}/invoice/{uid} : facture encore en attente (spécification 1.4)."""
    return _request("GET", f"invoice/{uid}")


def finalize(uid, action):
    """PUT {API}/invoice/{uid}/{confirm|cancel} : éléments de sécurité (spécification 1.3, exemple en PUT)."""
    if action not in {"confirm", "cancel"}:
        raise ValueError("Action de finalisation inconnue.")
    return _request("PUT", f"invoice/{uid}/{action}")
