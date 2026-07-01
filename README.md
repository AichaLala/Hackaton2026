# Cloud Self-Service — Édition Express

**Hackathon Juillet 2026 · Geneva Institute of Technology × Satom IT & Learning Solutions**

Plateforme self-service de gestion de machines virtuelles pour étudiants et formateurs : un étudiant demande une VM avec une échéance obligatoire, un formateur valide, la VM est provisionnée automatiquement, puis **détruite automatiquement** à la date de fin. Aucune VM ne survit sans échéance.

> Tout fonctionne **en local, sans cloud, sans budget**. Le provisioning est simulé via Terraform/OpenTofu (provider `null`) : le workflow IaC est réel, seule l'allocation matérielle est simulée. Pour passer en production, on remplace le bloc Terraform `null` par un provider Proxmox/Azure — le reste ne change pas.

---

## Démarrage rapide (3 commandes)

```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --reload
# Ouvrir http://127.0.0.1:8000
```

La base de données (SQLite, fichier `cloud.db`) et les comptes de démo se créent automatiquement au premier lancement.

### Comptes de démo

| Rôle      | E-mail               | Mot de passe   |
|-----------|----------------------|----------------|
| Étudiant  | etudiant@git.ch      | student123     |
| Formateur | formateur@git.ch     | formateur123   |
| Admin     | admin@git.ch         | admin123       |

---

## Scénario de démo live (≈ 4 minutes) — à suivre devant le jury

1. **Connexion étudiant** (`etudiant@git.ch`). On arrive sur le **catalogue** (3 gabarits de VM).
2. **Demander une VM** : choisir « Medium — Data », nommer `vm-projet-data`, mettre une date de début aujourd'hui et **une date de fin dans ~2 minutes**. Valider. → la demande passe en `pending`.
3. **Connexion formateur** (`formateur@git.ch`) dans un autre onglet → console de **validation**. La demande est là.
4. **Approuver** → la VM est provisionnée immédiatement : une IP `10.x.x.x` (sous-réseau du groupe) et un accès SSH par clé apparaissent.
5. **Dashboard** : la VM compte comme **active (up)**, le coût simulé s'incrémente, le **journal d'audit** trace chaque action.
6. **Montrer la sécurité** : se reconnecter en étudiant et tenter d'ouvrir `/admin` → **403 refusé**. Montrer que le cookie de session est `httponly`.
7. **Destruction automatique** : attendre l'échéance (ou cliquer **« Forcer la destruction des VM expirées »** sur le dashboard). La VM passe en **destroyed**, le compteur « actives » tombe à 0. → **aucune VM ne survit à son échéance.**

---

## Couverture du cahier des charges (MUST)

| # | Exigence | Où c'est implémenté | Statut |
|---|----------|---------------------|--------|
| 1 | Portail de demande (catalogue + dates obligatoires) | `catalog.html`, route `POST /request` (refus si dates manquantes ou incohérentes) | ✅ |
| 2 | Workflow de validation (approuver / refuser) | `admin.html`, routes `/admin/approve` `/admin/reject` | ✅ |
| 3 | Provisioning automatisé d'au moins 1 VM | `provisioning.py` + `terraform/main.tf` (déclenché à l'approbation) | ✅ |
| 4 | Destruction automatique à échéance | `destroy_expired_vms()` + scheduler 60 s + script CLI `scripts/destroy_expired.py` | ✅ |
| 5 | Dashboard de statut | `dashboard.html` + `/api/stats` (rafraîchi toutes les 5 s) | ✅ |
| 6 | Accès sécurisé + isolation réseau | JWT en cookie `httponly`, rôles, mots de passe bcrypt ; sous-réseau `/24` par groupe dans Terraform | ✅ |

---

## Architecture en une phrase

Une application **FastAPI** sert à la fois l'API et les pages web (Jinja2), stocke tout dans **SQLite**, déclenche un **provisioning Terraform simulé** à l'approbation, et fait tourner un **scheduler APScheduler** qui détruit les VM expirées toutes les 60 secondes. Détails complets : [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## Structure du projet

```
cloud-selfservice/
├── app/
│   ├── main.py            # routes : login, catalogue, validation, dashboard, API
│   ├── database.py        # schéma SQLite + journal d'audit
│   ├── auth.py            # bcrypt + JWT + contrôle de rôle
│   ├── provisioning.py    # provisioning simulé + destruction auto
│   ├── templates/         # pages HTML (Jinja2)
│   └── static/style.css   # identité visuelle
├── terraform/
│   └── main.tf            # IaC : VM simulée + isolation réseau par groupe
├── scripts/
│   └── destroy_expired.py # destruction des VM expirées (cron/manuel)
├── docs/
│   └── ARCHITECTURE.md    # doc d'architecture pour le jury
├── requirements.txt
└── README.md
```

---

## Pourquoi ces choix (à dire au jury)

- **Simulation assumée et documentée** : pas de budget cloud, machines perso → on simule, mais le workflow IaC (Terraform) et le cycle de vie sont réels. C'est exactement ce qu'autorise le cahier des charges (« réelle ou simulée »).
- **Un seul service, un seul langage (Python)** : déployable en 2 commandes sur n'importe quelle machine de l'équipe. Pas de Docker, pas de Kubernetes à débugger en démo.
- **La destruction auto est doublée** : scheduler intégré *et* script CLI indépendant. Si le serveur tombe, un cron peut prendre le relais. La règle « aucune VM sans échéance » tient même en cas de panne.
- **Sécurité visible** : bcrypt, JWT `httponly`, rôles, journal d'audit. On peut *montrer* un refus 403 en direct.
