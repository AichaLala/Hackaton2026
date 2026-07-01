"""
Couche base de données — SQLite.
On utilise SQLite parce que c'est un simple fichier : zéro serveur à installer,
parfait pour une démo sur machine perso. La base se crée toute seule au démarrage.
"""
import sqlite3
import os
from datetime import datetime

# La base est un fichier unique posé à la racine du projet.
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cloud.db")


def get_connection():
    """Ouvre une connexion. row_factory permet d'accéder aux colonnes par leur nom."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Crée les tables si elles n'existent pas. Appelé une fois au démarrage."""
    conn = get_connection()
    cur = conn.cursor()

    # Table des utilisateurs : étudiants, formateurs, admins.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'student',   -- student | teacher | admin
            group_name TEXT NOT NULL DEFAULT 'default',
            created_at TEXT NOT NULL
        )
    """)

    # Catalogue : les templates de VM proposés (taille, OS, coût horaire simulé).
    cur.execute("""
        CREATE TABLE IF NOT EXISTS vm_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            os TEXT NOT NULL,
            cpu INTEGER NOT NULL,
            ram_gb INTEGER NOT NULL,
            disk_gb INTEGER NOT NULL,
            cost_per_hour REAL NOT NULL          -- coût simulé en CHF/heure
        )
    """)

    # Demandes de VM. C'est le coeur du workflow.
    # status : pending -> approved/rejected -> provisioned -> destroyed
    cur.execute("""
        CREATE TABLE IF NOT EXISTS vm_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            template_id INTEGER NOT NULL,
            vm_name TEXT NOT NULL,
            start_date TEXT NOT NULL,            -- date de début (obligatoire)
            end_date TEXT NOT NULL,              -- date de fin = échéance (obligatoire)
            status TEXT NOT NULL DEFAULT 'pending',
            reject_reason TEXT,
            -- champs remplis au provisioning (simulé) :
            ip_address TEXT,
            ssh_user TEXT,
            ssh_key_fingerprint TEXT,
            vm_state TEXT,                       -- up | down | destroyed
            provisioned_at TEXT,
            destroyed_at TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (template_id) REFERENCES vm_templates(id)
        )
    """)

    # Journal d'audit : qui a fait quoi et quand. Utile pour la démo "sécurité".
    cur.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            detail TEXT
        )
    """)

    conn.commit()
    conn.close()


def log_action(actor: str, action: str, detail: str = ""):
    """Écrit une ligne dans le journal d'audit."""
    conn = get_connection()
    conn.execute(
        "INSERT INTO audit_log (timestamp, actor, action, detail) VALUES (?, ?, ?, ?)",
        (datetime.utcnow().isoformat(timespec="seconds"), actor, action, detail),
    )
    conn.commit()
    conn.close()
