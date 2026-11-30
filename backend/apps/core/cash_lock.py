"""Verrou entre les encaissements d'espèces et la clôture d'un même agent (PostgreSQL, rendu en fin de transaction)."""
from django.db import connection

CASH_LOCK = 4026  # espace de numéros réservé à ce verrou


def lock_for_collection(agent):
    """
    À prendre avant de dater l'encaissement. Partagé : deux ventes ne s'attendent jamais. Une clôture attend la fin
    des encaissements commencés ; un encaissement qui arrive pendant la clôture est daté après elle.
    """
    if agent is not None:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock_shared(%s, %s)", [CASH_LOCK, agent.pk])


def lock_for_closing(agent):
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [CASH_LOCK, agent.pk])
