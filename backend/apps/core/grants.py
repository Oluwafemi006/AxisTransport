"""
Droits par agent, réglés par l'admin dans « Équipe & rôles » (décision d'Eddy du 13/12/2026).
Sans réglage, chaque agent garde exactement ce que son rôle permet : personne n'est bloqué par défaut.
« Équipe & rôles » reste réservé à l'admin : un agent ne peut jamais se donner de droits.
"""
from rest_framework.permissions import BasePermission

from .models import StaffGrant, StaffGrantChange, User

# Onglets de /admin qu'on peut ouvrir à un agent (fermés par défaut).
TABS = {
    "dashboard": "Tableau de bord",
    "bilan": "Bilan global",
    "planning": "Trajets & planning",
    "billets": "Billets",
    "points": "Points d’embarquement",
    "colis": "Colis",
    "locations": "Locations",
    "flotte": "Flotte",
    "tarifs": "Tarifs & règles",
    "villes": "Villes & ligne",
    "troncons": "Tarifs par tronçon",
    "agence": "Agence et taxes",
    "caisse": "Clôture de caisse",
    "paiements": "Incidents de paiement",
}
# Actions du quotidien qu'on peut retirer (ouvertes par défaut).
ACTIONS = {
    "vendre": "Vendre des billets",
    "especes": "Encaisser en espèces",
    "colis_enregistrer": "Enregistrer des colis",
    "scanner": "Scanner les billets",
    "reporter": "Faire un report",
    "annuler_vente": "Annuler une vente faite par erreur",
}
NO_RIGHT = "Votre compte n’a pas ce droit. Voyez l’administrateur."


def _stored(user):
    # Relu à chaque vérification : un droit donné ou retiré par l'admin s'applique tout de suite.
    return dict(StaffGrant.objects.filter(user=user).values_list("key", "allowed"))


def has_tab(user, tab):
    if not (user and user.is_authenticated):
        return False
    if user.role == User.Role.ADMIN:
        return True
    return user.role in {User.Role.COUNTER, User.Role.CONTROLLER} and tab in TABS and _stored(user).get(f"tab:{tab}", False)


def action_allowed(user, action):
    if not (user and user.is_authenticated) or user.role == User.Role.ADMIN:
        return True
    return _stored(user).get(f"action:{action}", True)


def summary(user):
    """Ce que l'agent peut faire : lu par le site et l'application (le serveur revérifie toujours)."""
    return {
        "tabs": [tab for tab in TABS if has_tab(user, tab)],
        "actions_off": [action for action in ACTIONS if not action_allowed(user, action)],
    }


def set_grants(user, changes, *, actor):
    """Applique les cases cochées par l'admin ; chaque changement réel est journalisé."""
    for key, allowed in changes.items():
        kind, _, name = key.partition(":")
        if (kind == "tab" and name in TABS) or (kind == "action" and name in ACTIONS):
            default = kind == "action"
            current = StaffGrant.objects.filter(user=user, key=key).values_list("allowed", flat=True).first()
            if (default if current is None else current) == bool(allowed):
                continue
            StaffGrant.objects.update_or_create(user=user, key=key, defaults={"allowed": bool(allowed), "updated_by": actor})
            StaffGrantChange.objects.create(user=user, key=key, allowed=bool(allowed), changed_by=actor)


def admin_or(*tabs):
    """Permission : l'admin, ou un agent à qui l'admin a ouvert l'un de ces onglets (sans onglet : admin seul)."""

    class AdminOrTab(BasePermission):
        message = NO_RIGHT

        def has_permission(self, request, view):
            user = request.user
            if user and user.is_authenticated and user.role == User.Role.ADMIN:
                return True
            return any(has_tab(user, tab) for tab in tabs)

    AdminOrTab.__name__ = "AdminOr_" + "_".join(tabs or ("admin",))
    return AdminOrTab


def require_action(user, action):
    """Refuse une action retirée par l'admin, avec un message clair (site et application)."""
    from rest_framework.exceptions import PermissionDenied

    if user and getattr(user, "is_authenticated", False) and user.is_axis_staff and not action_allowed(user, action):
        raise PermissionDenied(f"{NO_RIGHT} ({ACTIONS[action]}).")
