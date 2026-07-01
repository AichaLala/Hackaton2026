"""
Application principale — Plateforme Cloud Self-Service (Édition Express).
Hackathon Juillet 2026 — GIT × Satom IT & Learning Solutions.

Un seul fichier d'entrée qui câble :
  - le portail (login, catalogue, demande de VM),
  - le workflow de validation (formateur approuve / refuse),
  - le provisioning simulé,
  - le dashboard de statut,
  - le scheduler qui détruit les VMs expirées automatiquement.

Lancer avec :  python -m uvicorn app.main:app --reload
"""
from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime
import os

from app.database import init_db, get_connection, log_action
from app import auth, provisioning

BASE_DIR = os.path.dirname(__file__)
app = FastAPI(title="Cloud Self-Service GIT")
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

# Scheduler en arrière-plan : toutes les 60 secondes, on détruit les VMs expirées.
# En démo on peut déclencher manuellement via /admin/run-cleanup pour aller vite.
scheduler = BackgroundScheduler()


@app.on_event("startup")
def startup():
    init_db()
    seed_data()
    scheduler.add_job(provisioning.destroy_expired_vms, "interval", seconds=60, id="cleanup")
    scheduler.start()
    log_action("system", "STARTUP", "Plateforme démarrée, scheduler actif")


@app.on_event("shutdown")
def shutdown():
    scheduler.shutdown(wait=False)


def seed_data():
    """Crée les comptes de démo et le catalogue de VM s'ils n'existent pas."""
    conn = get_connection()
    n = conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
    if n == 0:
        now = datetime.utcnow().isoformat(timespec="seconds")
        users = [
            ("etudiant@git.ch", "Étudiant Démo", "student123", "student", "groupe-A"),
            ("formateur@git.ch", "Formateur Morrad", "formateur123", "teacher", "staff"),
            ("admin@git.ch", "Admin Satom", "admin123", "admin", "staff"),
        ]
        for email, name, pwd, role, grp in users:
            conn.execute(
                "INSERT INTO users (email, full_name, password_hash, role, group_name, created_at) VALUES (?,?,?,?,?,?)",
                (email, name, auth.hash_password(pwd), role, grp, now),
            )
    n = conn.execute("SELECT COUNT(*) c FROM vm_templates").fetchone()["c"]
    if n == 0:
        templates_data = [
            ("Small — Dev", "Ubuntu 24.04", 1, 2, 20, 0.05),
            ("Medium — Data", "Ubuntu 24.04", 2, 8, 50, 0.18),
            ("Large — GPU sim", "Debian 12", 4, 16, 100, 0.45),
        ]
        for name, osys, cpu, ram, disk, cost in templates_data:
            conn.execute(
                "INSERT INTO vm_templates (name, os, cpu, ram_gb, disk_gb, cost_per_hour) VALUES (?,?,?,?,?,?)",
                (name, osys, cpu, ram, disk, cost),
            )
    conn.commit()
    conn.close()


# ----------------------------------------------------------------------------
# Authentification
# ----------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = auth.get_current_user(request)
    if not user:
        return RedirectResponse("/login")
    if user["role"] in ("teacher", "admin"):
        return RedirectResponse("/admin")
    return RedirectResponse("/catalog")


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, error: str = ""):
    return templates.TemplateResponse(request, "login.html", {"error": error})


@app.post("/login")
def login_submit(request: Request, email: str = Form(...), password: str = Form(...)):
    user = auth.authenticate(email, password)
    if not user:
        log_action(email, "LOGIN_FAIL", "identifiants invalides")
        return RedirectResponse("/login?error=Identifiants+invalides", status_code=303)
    token = auth.create_token(user)
    log_action(user["email"], "LOGIN_OK", f"role={user['role']}")
    resp = RedirectResponse("/", status_code=303)
    # httponly empêche le JS de lire le cookie -> protection contre le vol de session (XSS).
    resp.set_cookie("session", token, httponly=True, samesite="lax", max_age=8 * 3600)
    return resp


@app.get("/logout")
def logout(request: Request):
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie("session")
    return resp


# ----------------------------------------------------------------------------
# Portail étudiant : catalogue + demande
# ----------------------------------------------------------------------------
@app.get("/catalog", response_class=HTMLResponse)
def catalog(request: Request):
    user = auth.require_user(request)
    conn = get_connection()
    tmpls = [dict(r) for r in conn.execute("SELECT * FROM vm_templates").fetchall()]
    my_reqs = [dict(r) for r in conn.execute(
        """SELECT vr.*, t.name AS template_name FROM vm_requests vr
           JOIN vm_templates t ON t.id = vr.template_id
           WHERE vr.user_id = ? ORDER BY vr.created_at DESC""",
        (int(user["sub"]),),
    ).fetchall()]
    conn.close()
    return templates.TemplateResponse(request, "catalog.html", {
        "user": user, "templates": tmpls, "requests": my_reqs,
    })


@app.post("/request")
def create_request(
    request: Request,
    template_id: int = Form(...),
    vm_name: str = Form(...),
    start_date: str = Form(...),
    end_date: str = Form(...),
):
    user = auth.require_user(request)
    # Validation : les deux dates sont obligatoires et la fin doit suivre le début.
    if not start_date or not end_date:
        raise HTTPException(400, "Les dates de début et de fin sont obligatoires")
    if end_date <= start_date:
        raise HTTPException(400, "La date de fin doit être après la date de début")

    now = datetime.utcnow().isoformat(timespec="seconds")
    conn = get_connection()
    conn.execute(
        """INSERT INTO vm_requests
           (user_id, template_id, vm_name, start_date, end_date, status, created_at)
           VALUES (?,?,?,?,?,'pending',?)""",
        (int(user["sub"]), template_id, vm_name, start_date, end_date, now),
    )
    conn.commit()
    conn.close()
    log_action(user["email"], "CREATE_REQUEST", f"vm={vm_name} fin={end_date}")
    return RedirectResponse("/catalog", status_code=303)


# ----------------------------------------------------------------------------
# Console formateur/admin : validation + dashboard
# ----------------------------------------------------------------------------
@app.get("/admin", response_class=HTMLResponse)
def admin_console(request: Request):
    user = auth.require_role(request, "teacher", "admin")
    conn = get_connection()
    rows = conn.execute(
        """SELECT vr.*, t.name AS template_name, t.cost_per_hour, u.full_name, u.group_name
           FROM vm_requests vr
           JOIN vm_templates t ON t.id = vr.template_id
           JOIN users u ON u.id = vr.user_id
           ORDER BY vr.created_at DESC"""
    ).fetchall()
    conn.close()
    reqs = [dict(r) for r in rows]
    return templates.TemplateResponse(request, "admin.html", {
        "user": user, "requests": reqs,
    })


@app.post("/admin/approve/{req_id}")
def approve(request: Request, req_id: int):
    user = auth.require_role(request, "teacher", "admin")
    conn = get_connection()
    conn.execute("UPDATE vm_requests SET status='approved' WHERE id=? AND status='pending'", (req_id,))
    conn.commit()
    conn.close()
    log_action(user["email"], "APPROVE", f"req#{req_id}")
    # Approbation -> provisioning immédiat (simulé).
    try:
        provisioning.provision_vm(req_id, actor=user["email"])
    except ValueError:
        pass
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/reject/{req_id}")
def reject(request: Request, req_id: int, reason: str = Form("")):
    user = auth.require_role(request, "teacher", "admin")
    conn = get_connection()
    conn.execute(
        "UPDATE vm_requests SET status='rejected', reject_reason=? WHERE id=? AND status='pending'",
        (reason or "non précisé", req_id),
    )
    conn.commit()
    conn.close()
    log_action(user["email"], "REJECT", f"req#{req_id} raison={reason}")
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/destroy/{req_id}")
def manual_destroy(request: Request, req_id: int):
    user = auth.require_role(request, "teacher", "admin")
    provisioning.destroy_vm(req_id, actor=user["email"], reason="destruction manuelle")
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/run-cleanup")
def run_cleanup(request: Request):
    """Déclenche la destruction des VMs expirées immédiatement (utile en démo)."""
    user = auth.require_role(request, "teacher", "admin")
    destroyed = provisioning.destroy_expired_vms()
    log_action(user["email"], "RUN_CLEANUP", f"{len(destroyed)} VM(s) détruite(s)")
    return RedirectResponse("/dashboard", status_code=303)


# ----------------------------------------------------------------------------
# Dashboard de statut + coûts
# ----------------------------------------------------------------------------
@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    user = auth.require_user(request)
    return templates.TemplateResponse(request, "dashboard.html", {"user": user})


@app.get("/api/stats")
def api_stats(request: Request):
    """Renvoie les chiffres du dashboard en JSON (consommé par le front)."""
    auth.require_user(request)
    conn = get_connection()
    rows = conn.execute(
        """SELECT vr.*, t.name AS template_name, t.cost_per_hour, u.full_name, u.group_name
           FROM vm_requests vr
           JOIN vm_templates t ON t.id = vr.template_id
           JOIN users u ON u.id = vr.user_id"""
    ).fetchall()
    conn.close()

    reqs = [dict(r) for r in rows]
    up = [r for r in reqs if r["vm_state"] == "up"]
    destroyed = [r for r in reqs if r["vm_state"] == "destroyed"]
    pending = [r for r in reqs if r["status"] == "pending"]

    # Estimation simple du coût : heures écoulées depuis provisioning × coût horaire.
    def estimate_cost(r):
        if not r["provisioned_at"]:
            return 0.0
        start = datetime.fromisoformat(r["provisioned_at"])
        end = datetime.fromisoformat(r["destroyed_at"]) if r["destroyed_at"] else datetime.utcnow()
        hours = max(0, (end - start).total_seconds() / 3600)
        return round(hours * r["cost_per_hour"], 2)

    total_cost = round(sum(estimate_cost(r) for r in reqs), 2)

    return JSONResponse({
        "counts": {
            "up": len(up), "destroyed": len(destroyed),
            "pending": len(pending), "total": len(reqs),
        },
        "total_cost_chf": total_cost,
        "vms": [
            {
                "id": r["id"], "name": r["vm_name"], "template": r["template_name"],
                "owner": r["full_name"], "group": r["group_name"],
                "state": r["vm_state"] or "—", "status": r["status"],
                "ip": r["ip_address"] or "—", "end_date": r["end_date"],
                "cost": estimate_cost(r),
            }
            for r in reqs
        ],
    })


@app.get("/api/audit")
def api_audit(request: Request):
    """Journal d'audit récent (réservé teacher/admin)."""
    auth.require_role(request, "teacher", "admin")
    conn = get_connection()
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 50").fetchall()
    conn.close()
    return JSONResponse([dict(r) for r in rows])
