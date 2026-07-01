#!/usr/bin/env python3
"""
Script de destruction automatique des VM expirées.

Peut être lancé :
  - automatiquement par le scheduler intégré (toutes les 60s), OU
  - manuellement / par cron :  python scripts/destroy_expired.py

Garantit la règle clé du cahier des charges :
"Aucune VM sans échéance — destruction automatique à la date de fin."
"""
import sys
import os

# Permet d'importer le package app depuis le dossier scripts/.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import init_db
from app.provisioning import destroy_expired_vms

if __name__ == "__main__":
    init_db()
    destroyed = destroy_expired_vms()
    if destroyed:
        print(f"[cleanup] {len(destroyed)} VM(s) détruite(s) : {destroyed}")
    else:
        print("[cleanup] Aucune VM expirée. Rien à détruire.")
