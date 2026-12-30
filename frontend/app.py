# frontend/app.py
import os, gzip, json, hashlib, sqlite3, requests, threading, secrets, string, math
from functools import wraps
from flask import (Flask, render_template, request,
                   redirect, session, jsonify)
from dotenv import load_dotenv
import logging
from token_api import cabecalhos, chave_sessao, conferir_subida, conferir_subida_identidade, modo_dev  # ADR 0004
from csrf import instalar as instalar_csrf

load_dotenv()
conferir_subida(logging.getLogger("crisis.frontend"))  # sem SECRET_KEY válida, só sobe no modo de desenvolvimento
conferir_subida_identidade()  # idem para a BRASIL_IDENTIDADE_KEY

app = Flask(__name__)
app.secret_key = chave_sessao()  # derivada da BRASIL_IDENTIDADE_KEY, não do SECRET_KEY que o bot também tem
app.config["SESSION_COOKIE_HTTPONLY"] = True  # o JS da página não lê o cookie de sessão
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"  # cookie de sessão não vai em POST de outro site (CSRF)
app.config["SESSION_COOKIE_SECURE"] = not modo_dev()  # fora do modo de desenvolvimento, só por HTTPS
instalar_csrf(app)  # token CSRF; CSRF_MODE=report (padrão) só registra no log, enforce bloqueia (BACKLOG item 3)

@app.context_processor
def _modo_dev():
    """Faixa "Modo de desenvolvimento" em toda página (templates/_modo_dev.html)."""
    return {"modo_dev": modo_dev()}

# HTML fica de fora: ele leva o token CSRF, e comprimir segredo junto com texto de quem pede permite adivinhá-lo (BREACH).
COMPRIMIR = {"text/javascript", "application/javascript", "text/css", "application/json", "image/svg+xml"}

@app.after_request
def _comprimir(r):
    if (r.status_code != 200 or r.mimetype not in COMPRIMIR or "Content-Encoding" in r.headers
            or "gzip" not in request.accept_encodings):
        return r
    r.direct_passthrough = False  # arquivo estático: lê o conteúdo em vez de mandar direto do disco
    corpo = r.get_data()
    if len(corpo) > 1000:
        r.set_data(gzip.compress(corpo, 6))
        r.headers["Content-Encoding"] = "gzip"
    r.vary.add("Accept-Encoding")
    return r

API       = os.environ.get("API_URL", "http://localhost:8000")
DB         = os.environ.get("DB_PATH", "data/crisis.db")

# ── Helpers ───────────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def get_events_from_db():
    """Read crises directly from SQLite — bypasses middleware entirely."""
    try:
        conn = sqlite3.connect(DB)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, title, country, lat, lon, severity, urgency, "
            "crisis_type, source "
            "FROM crises ORDER BY severity DESC LIMIT 500"
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception:
        return []

def hash_pw(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

def _generate_link_code():
    chars = string.ascii_uppercase + string.digits
    raw = "".join(secrets.choice(chars) for _ in range(8))
    return raw[:4] + "-" + raw[4:]

def _ensure_link_code(db, user_id):
    try:
        row = db.execute("SELECT link_code FROM users WHERE id=?", (user_id,)).fetchone()
        if row and row["link_code"]:
            return row["link_code"]
        code = _generate_link_code()
        db.execute("UPDATE users SET link_code=? WHERE id=?", (code, user_id))
        db.commit()
        return code
    except Exception:
        return None

def api_get(path, params=None, timeout=60):
    try:
        r = requests.get(f"{API}{path}", headers=cabecalhos(), params=params, timeout=timeout)
        return r.json()
    except:
        return []

def api_post(path, data=None, timeout=60):
    try:
        r = requests.post(f"{API}{path}", headers=cabecalhos(), json=data, timeout=timeout)
        return r.json()
    except Exception as e:
        return {"error": str(e)}

def api_put(path, data=None):
    try:
        r = requests.put(f"{API}{path}", headers=cabecalhos(), json=data, timeout=10)
        return r.json()
    except Exception as e:
        return {"error": str(e)}

def api_delete(path):
    try:
        r = requests.delete(f"{API}{path}", headers=cabecalhos(), timeout=10)
        return r.json()
    except Exception as e:
        return {"error": str(e)}

def require_login(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect("/login")
        return f(*args, **kwargs)
    return wrapper

def _maybe_trigger_ingest():
    """Fire a background ingest if data is stale. Non-blocking."""
    try:
        status = api_get("/ingest/status") or {}
        if status.get("is_stale", True):
            threading.Thread(
                target=api_post, args=("/ingest",), daemon=True
            ).start()
            return True   # refreshing
    except Exception:
        pass
    return False  # fresh


def _build_map_context():
    """Shared context builder for all map views."""
    refreshing = _maybe_trigger_ingest()
    events = get_events_from_db()
    stats  = api_get("/stats") or {}
    paises = sorted(set(e["country"] for e in events if e.get("country")))
    return events, stats, paises, refreshing

def _get_enrolled_ids(user_id):
    """Return set of crisis_ids this user is enrolled in."""
    db = get_db()
    rows = db.execute(
        "SELECT crisis_id FROM crisis_associations WHERE user_id=?", (user_id,)
    ).fetchall()
    db.close()
    return [r["crisis_id"] for r in rows]

# ── Auth routes ───────────────────────────────────────────────────────
@app.route("/")
def landing():
    return render_template("landing.html")

@app.route("/app")
def index():
    if "user_id" not in session:
        return redirect("/login")
    role = session.get("role")
    if role == "volunteer":
        return redirect("/volunteer/map")
    elif role == "org":
        return redirect("/org/map")
    return redirect("/map")

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email   = request.form.get("email", "")
        pw_hash = hash_pw(request.form.get("password", ""))
        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE email=? AND password_hash=?",
            (email, pw_hash)
        ).fetchone()
        if user:
            session["user_id"]  = user["id"]
            session["role"]     = user["role"]
            session["name"]     = user["name"] or email
            parts = (user["name"] or email).split()
            session["initials"] = (
                parts[0][0] + (parts[-1][0] if len(parts) > 1 else parts[0][-1])
            ).upper()
            _ensure_link_code(db, user["id"])
            role = user["role"]
            if role == "volunteer":
                return redirect("/volunteer/map")
            elif role == "org":
                return redirect("/org/map")
            return redirect("/map")
        error = "Email ou senha incorretos"
    return render_template("login.html", error=error)

@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        role     = request.form.get("role", "volunteer")
        name     = request.form.get("name", "")
        email    = request.form.get("email", "")
        password = request.form.get("password", "")
        skill    = request.form.get("skill", "")
        org_name = request.form.get("org_name", "")
        try:
            radius = float(request.form.get("radius", 500))
        except ValueError:
            radius = 500.0
        if math.isnan(radius) or math.isinf(radius):  # rejeita nan/inf
            radius = 500.0
        try:
            db = get_db()
            link_code = _generate_link_code() if role == 'volunteer' else None
            db.execute(
                "INSERT INTO users "
                "(name, email, password_hash, role, skills, languages, "
                "lat, lon, radius_km, org_name, available, link_code) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (name, email, hash_pw(password), role,
                 json.dumps([skill] if skill else []), json.dumps(["pt-BR"]),
                 -23.55, -46.63, radius, org_name, 1, link_code)
            )
            db.commit()
            return redirect("/login")
        except Exception as ex:
            error = f"Erro ao cadastrar: {ex}"
    return render_template("register.html", error=error)

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

# ── Admin map ─────────────────────────────────────────────────────────
@app.route("/map")
@require_login
def map_view():
    role = session.get("role")
    if role == "volunteer":
        return redirect("/volunteer/map")
    if role == "org":
        return redirect("/org/map")
    events, stats, paises, refreshing = _build_map_context()
    return render_template("map.html", events=events, stats=stats,
                           paises=paises, map_mode="admin", enrolled_ids=[],
                           refreshing=refreshing)

# ── Volunteer routes ──────────────────────────────────────────────────
@app.route("/volunteer/map")
@require_login
def volunteer_map():
    if session.get("role") == "admin":
        return redirect("/map")
    if session.get("role") == "org":
        return redirect("/org/map")
    events, stats, paises, refreshing = _build_map_context()
    enrolled = _get_enrolled_ids(session["user_id"])
    return render_template("map.html", events=events, stats=stats,
                           paises=paises, map_mode="volunteer",
                           enrolled_ids=enrolled,
                           refreshing=refreshing)

@app.route("/volunteer/profile")
@require_login
def volunteer_profile():
    if session.get("role") not in ("volunteer", "admin"):
        return redirect("/org/dashboard")
    import random as _random
    db = get_db()
    # Ensure column exists for older DBs
    for sql in (
        "ALTER TABLE users ADD COLUMN link_code TEXT",  # SQLite can't ADD a UNIQUE column
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_link_code ON users(link_code)",
    ):
        try:
            db.execute(sql)
            db.commit()
        except Exception:
            pass
    user = db.execute("SELECT * FROM users WHERE id=?",
                      (session["user_id"],)).fetchone()
    if not user:
        db.close()
        return redirect("/logout")
    user = dict(user)
    user["skills_list"] = json.loads(user.get("skills") or "[]")
    link_code = user.get("link_code") or ""
    if not link_code:
        link_code = _generate_link_code()
        try:
            db.execute("UPDATE users SET link_code=? WHERE id=?", (link_code, user["id"]))
            db.commit()
        except Exception:
            pass  # show code even if DB save failed
    db.close()
    missions = api_get(f"/users/{session['user_id']}/missions") or []
    return render_template("volunteer_profile.html", user=user, missions=missions,
                           link_code=link_code)

@app.route("/volunteer/missions")
@require_login
def vol_missions():
    return redirect("/volunteer/profile")

@app.route("/volunteer/campaigns")
@require_login
def volunteer_campaigns():
    if session.get("role") not in ("volunteer", "admin"):
        return redirect("/org/dashboard")
    campaigns = api_get(f"/volunteer/{session['user_id']}/campaigns") or []
    pending = api_get(f"/volunteer/{session['user_id']}/campaigns/pending") or {"count": 0}
    return render_template("volunteer_campaigns.html",
                           campaigns=campaigns,
                           pending_count=pending.get("count", 0))

# ── ONG routes ────────────────────────────────────────────────────────
@app.route("/org/map")
@require_login
def org_map():
    if session.get("role") == "admin":
        return redirect("/map")
    if session.get("role") == "volunteer":
        return redirect("/volunteer/map")
    events, stats, paises, refreshing = _build_map_context()
    enrolled = _get_enrolled_ids(session["user_id"])
    return render_template("map.html", events=events, stats=stats,
                           paises=paises, map_mode="org",
                           enrolled_ids=enrolled,
                           refreshing=refreshing)

_SKILL_COLORS = {
    "Médico / Saúde":  "#3b82f6",
    "Logística":       "#f97316",
    "Busca e Resgate": "#22c55e",
    "Engenharia":      "#eab308",
    "Psicologia":      "#a855f7",
    "Tradutor":        "#ef4444",
}

def _normalize_skill(s):
    s = s.lower().strip()
    if any(x in s for x in ("médico", "medico", "saúde", "saude")):
        return "Médico / Saúde"
    if any(x in s for x in ("logística", "logistica")):
        return "Logística"
    if any(x in s for x in ("busca", "resgate", "sar")):
        return "Busca e Resgate"
    if "engenharia" in s:
        return "Engenharia"
    if "psicologia" in s:
        return "Psicologia"
    if "tradutor" in s or "translator" in s:
        return "Tradutor"
    return None

@app.route("/org/dashboard")
@require_login
def org_dashboard():
    if session.get("role") not in ("org", "admin"):
        return redirect("/volunteer/map")
    campaigns = api_get(f"/campaigns?org_id={session['user_id']}") or []
    stats = api_get("/stats") or {}

    # Fetch explicitly selected/confirmed volunteers per campaign
    seen_ids = set()
    selected_list = []
    for c in campaigns:
        vols = api_get(f"/campaigns/{c['id']}/volunteers") or []
        for v in vols:
            if v.get("status") in ("selected", "confirmed"):
                vid = v.get("volunteer_id")
                if vid not in seen_ids:
                    seen_ids.add(vid)
                    selected_list.append(v)

    selected_volunteers = len(seen_ids)
    total_near_crises = sum(c.get("volunteer_count", 0) or 0 for c in campaigns)
    available_volunteers = max(0, total_near_crises - selected_volunteers)
    active_campaigns = sum(1 for c in campaigns if c.get("status") == "active")
    crises_supported = len(set(c.get("crisis_id") for c in campaigns if c.get("crisis_id")))

    # Aggregate skills from selected volunteers
    skill_counts = {k: 0 for k in _SKILL_COLORS}
    for v in selected_list:
        raw = v.get("skills") or []
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                raw = [raw]
        for s in raw:
            label = _normalize_skill(str(s))
            if label:
                skill_counts[label] += 1

    skill_items = [
        {"label": k, "count": skill_counts[k], "color": _SKILL_COLORS[k]}
        for k in _SKILL_COLORS
    ]

    return render_template("org_dashboard.html",
                           campaigns=campaigns,
                           selected_volunteers=selected_volunteers,
                           available_volunteers=available_volunteers,
                           active_campaigns=active_campaigns,
                           crises_supported=crises_supported,
                           skill_items=skill_items,
                           stats=stats)

@app.route("/org/campaigns/new", methods=["GET", "POST"])
@require_login
def org_campaign_new():
    if session.get("role") not in ("org", "admin"):
        return redirect("/volunteer/map")
    if request.method == "POST":
        skills_raw = request.form.getlist("skills_needed")
        data = {
            "org_id":           session["user_id"],
            "title":            request.form.get("title", ""),
            "description":      request.form.get("description", ""),
            "crisis_id":        request.form.get("crisis_id", ""),
            "skills_needed":    skills_raw,
            "target_volunteers": int(request.form.get("target_volunteers", 10)),
            "start_date":       request.form.get("start_date", ""),
            "end_date":         request.form.get("end_date", ""),
            "urgency":          request.form.get("urgency", "media"),
        }
        result = api_post("/campaigns", data)
        if result.get("status") == "created":
            return redirect("/org/dashboard")
    events = get_events_from_db()
    return render_template("org_campaign_new.html", events=events)

@app.route("/org/campaigns/<int:campaign_id>")
@require_login
def org_campaign_detail(campaign_id):
    if session.get("role") not in ("org", "admin"):
        return redirect("/volunteer/map")
    campaign = api_get(f"/campaigns/{campaign_id}")
    if not campaign or isinstance(campaign, list):
        return redirect("/org/dashboard")
    return render_template("org_campaign_detail.html", campaign=campaign)

@app.route("/org/missions/new", methods=["GET", "POST"])
@require_login
def org_new_mission():
    return redirect("/org/campaigns/new")

# ── API proxy endpoints ───────────────────────────────────────────────
@app.route("/api/events")
@require_login
def api_events():
    params = dict(request.args)
    return jsonify(api_get("/events", params) or [])

@app.route("/api/stats")
@require_login
def api_stats():
    return jsonify(api_get("/stats") or {})

@app.route("/api/ingest", methods=["POST"])
@require_login
def api_ingest():
    if session.get("role") != "admin":
        return jsonify({"error": "Sem permissão"}), 403
    return jsonify(api_post("/ingest"))

@app.route("/api/events/<crisis_id>/associations")
@require_login
def api_associations(crisis_id):
    user_id = session.get("user_id")
    db = get_db()
    try:
        vols = db.execute(
            "SELECT COUNT(*) FROM crisis_associations WHERE crisis_id=? AND role='volunteer'",
            (crisis_id,)
        ).fetchone()[0]
        orgs = db.execute(
            "SELECT COUNT(*) FROM crisis_associations WHERE crisis_id=? AND role='org'",
            (crisis_id,)
        ).fetchone()[0]
        enrolled = bool(db.execute(
            "SELECT 1 FROM crisis_associations WHERE crisis_id=? AND user_id=?",
            (crisis_id, user_id)
        ).fetchone())
        db.close()
        return jsonify({"volunteers": vols, "orgs": orgs, "user_enrolled": enrolled})
    except Exception:
        db.close()
        return jsonify({"volunteers": 0, "orgs": 0, "user_enrolled": False})

@app.route("/api/events/<crisis_id>/associate", methods=["POST"])
@require_login
def api_associate(crisis_id):
    role = session.get("role")
    if role not in ("volunteer", "org"):
        return jsonify({"error": "invalid role"}), 400
    user_id = session["user_id"]
    db = get_db()
    try:
        db.execute(
            "INSERT OR IGNORE INTO crisis_associations (crisis_id, user_id, role) VALUES (?,?,?)",
            (crisis_id, user_id, role)
        )
        db.commit()
        db.close()
        return jsonify({"ok": True})
    except Exception as e:
        db.close()
        return jsonify({"error": str(e)}), 500

@app.route("/api/events/<crisis_id>/disassociate", methods=["POST"])
@require_login
def api_disassociate(crisis_id):
    return jsonify(api_delete(f"/events/{crisis_id}/associate/{session['user_id']}"))

@app.route("/api/users/<int:user_id>", methods=["PUT"])
@require_login
def api_update_user(user_id):
    if session.get("user_id") != user_id:
        return jsonify({"error": "forbidden"}), 403
    return jsonify(api_put(f"/users/{user_id}", request.json))

@app.route("/api/volunteer/radius", methods=["POST"])
@require_login
def api_volunteer_radius():
    data = request.json or {}
    radius_km = data.get("radius_km")
    if not radius_km:
        return jsonify({"error": "radius_km required"}), 400
    result = api_put("/volunteer/radius", {"radius_km": float(radius_km), "user_id": session["user_id"]})
    if result.get("ok"):
        session["radius_km"] = float(radius_km)
    return jsonify(result)

@app.route("/api/users/<int:user_id>/missions")
@require_login
def api_user_missions(user_id):
    return jsonify(api_get(f"/users/{user_id}/missions") or [])

@app.route("/api/campaigns", methods=["GET"])
@require_login
def api_campaigns_list():
    params = dict(request.args)
    return jsonify(api_get("/campaigns", params) or [])

@app.route("/api/campaigns", methods=["POST"])
@require_login
def api_campaigns_create():
    data = request.json or {}
    data["org_id"] = session["user_id"]
    return jsonify(api_post("/campaigns", data))

@app.route("/api/campaigns/<int:campaign_id>/volunteers", methods=["GET"])
@require_login
def api_campaign_volunteers_list(campaign_id):
    return jsonify(api_get(f"/campaigns/{campaign_id}/volunteers") or [])

@app.route("/api/campaigns/<int:campaign_id>/volunteers", methods=["POST"])
@require_login
def api_campaign_volunteers_add(campaign_id):
    return jsonify(api_post(f"/campaigns/{campaign_id}/volunteers", request.json or {}))

@app.route("/api/campaigns/<int:campaign_id>/volunteers/<int:volunteer_id>", methods=["DELETE"])
@require_login
def api_campaign_volunteers_remove(campaign_id, volunteer_id):
    return jsonify(api_delete(f"/campaigns/{campaign_id}/volunteers/{volunteer_id}"))

@app.route("/api/campaigns/<int:campaign_id>", methods=["PUT"])
@require_login
def api_campaign_update(campaign_id):
    return jsonify(api_put(f"/campaigns/{campaign_id}", request.json or {}))

@app.route("/api/volunteers/available")
@require_login
def api_volunteers_available():
    return jsonify(api_get("/volunteers/available", dict(request.args)) or [])

@app.route("/api/volunteer/<int:user_id>/campaigns")
@require_login
def api_volunteer_campaigns(user_id):
    return jsonify(api_get(f"/volunteer/{user_id}/campaigns") or [])

@app.route("/api/volunteer/<int:user_id>/campaigns/pending")
@require_login
def api_volunteer_campaigns_pending(user_id):
    return jsonify(api_get(f"/volunteer/{user_id}/campaigns/pending") or {"count": 0})

@app.route("/api/campaign_volunteers/<int:cv_id>", methods=["PUT"])
@require_login
def api_campaign_volunteer_respond(cv_id):
    return jsonify(api_put(f"/campaign_volunteers/{cv_id}", request.json or {}))

@app.route("/api/chat", methods=["POST"])
@require_login
def api_chat():
    text         = request.json.get("text", "")
    context_type = request.json.get("context_type", "")
    # Prepend volunteer profile context for richer agent matching
    if session.get("role") == "volunteer":
        db = get_db()
        u = db.execute("SELECT * FROM users WHERE id=?",
                       (session["user_id"],)).fetchone()
        db.close()
        if u:
            skills = json.loads(u["skills"] or "[]")
            avail  = "disponível" if u["available"] else "indisponível"
            ctx = (f"[Contexto do voluntário: nome={u['name']}, "
                   f"habilidades={', '.join(skills) or 'não especificadas'}, "
                   f"disponibilidade={avail}. "
                   f"Ajude-o a encontrar crises humanitárias onde possa contribuir.] ")
            text = ctx + text
    result = api_post("/chat", {
        "text": text,
        "user_id": session.get("user_id"),
        "context_type": context_type,
    }, timeout=60)
    return jsonify(result)

app.register_blueprint(__import__("brasil").bp)  # Dash Brasil (ADR 0001)
# ── Run ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    # Dev server only, loopback by default. The container runs gunicorn (Dockerfile.frontend).
    app.run(host=os.environ.get("FLASK_HOST", "127.0.0.1"), port=5000,
            debug=os.environ.get("FLASK_DEBUG") == "1")  # nunca debug em produção
