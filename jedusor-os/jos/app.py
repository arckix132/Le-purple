"""Point d'entrée : `python -m jos` ou `uvicorn jos.app:app`."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, config, db, ui
from .modules import discover

log = logging.getLogger("jos")
STATIC = Path(__file__).parent / "static"
MODULES = discover()


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.ensure_home()
    db.migrate()
    for meta in MODULES:
        if callable(meta.get("startup")):
            try:
                meta["startup"]()
            except Exception:
                log.exception("Démarrage du module %s en échec", meta["slug"])
    yield


app = FastAPI(title="Jédusor OS", version=__version__, lifespan=lifespan)

# L'extension Chrome appelle l'API locale depuis youtube.com / instagram.com : on n'autorise
# que les origines d'extension et localhost, jamais un site web quelconque.
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(chrome-extension://[a-p]{32}|http://(127\.0\.0\.1|localhost)(:\d+)?)$",
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

for meta in MODULES:
    if meta.get("schema"):
        db.register_schema(meta["schema"])
    ui.add_template_dir(meta["path"] / "templates")
    static_dir = meta["path"] / "static"
    if static_dir.is_dir():
        app.mount(f"/static/{meta['slug']}", StaticFiles(directory=static_dir), name=f"static-{meta['slug']}")
    app.include_router(meta["router"])
    ui.NAV.append({k: meta.get(k) for k in ("slug", "name", "group", "icon")})

# Monté après les dossiers /static/<slug> des modules : sinon ce montage générique les masquerait (404).
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _safe(fn, *args) -> list[dict[str, Any]]:
    try:
        return list(fn(*args) or [])
    except Exception:
        log.exception("Erreur dans %s", getattr(fn, "__qualname__", fn))
        return []


@app.get("/")
def home(request: Request):
    sections = []
    for meta in MODULES:
        if callable(meta.get("today")):
            cards = _safe(meta["today"])
            if cards:
                sections.append({"module": meta, "cards": cards})
    hour = __import__("datetime").datetime.now().hour
    greeting = "Bonne nuit" if hour < 5 else "Bonjour" if hour < 18 else "Bonsoir"
    return ui.render(request, "home.html", sections=sections, greeting=greeting, day=date.today(), active="home")


@app.get("/api/search")
def search(q: str = ""):
    q = q.strip()
    results: list[dict[str, Any]] = []
    for meta in MODULES:
        if q and q.lower() in meta["name"].lower():
            results.append({"title": meta["name"], "subtitle": "Ouvrir le module", "url": f"/{meta['slug']}",
                            "module": meta["name"]})
        if q and callable(meta.get("search")):
            for item in _safe(meta["search"], q)[:8]:
                results.append({**item, "module": meta["name"]})
    if not q:
        results = [{"title": m["name"], "subtitle": m.get("group", ""), "url": f"/{m['slug']}", "module": "Aller à"}
                   for m in MODULES]
    return results[:40]


@app.post("/api/capture")
async def capture(request: Request):
    """Point d'entrée unique de l'extension Chrome « Jédusor Clipper ».

    Corps : {"kind": "youtube" | "instagram" | "tiktok" | "text", "url": ..., "title": ..., "handle": ..., "text": ...}
    Chaque module peut déclarer MODULE["capture"] = {"youtube": fn(payload) -> dict, ...}.
    """
    payload = await request.json()
    kind = str(payload.get("kind") or "")
    handlers = [(m, m["capture"][kind]) for m in MODULES
                if isinstance(m.get("capture"), dict) and callable(m["capture"].get(kind))]
    if not handlers:
        return JSONResponse({"detail": f"Aucun module ne sait traiter « {kind} »."}, status_code=422)
    results = []
    for meta, fn in handlers:
        try:
            results.append({"module": meta["name"], **(fn(payload) or {})})
        except Exception as exc:  # un module en échec ne bloque pas les autres
            log.exception("Capture %s par %s en échec", kind, meta["slug"])
            results.append({"module": meta["name"], "ok": False, "message": str(exc)})
    return {"ok": any(r.get("ok", True) for r in results), "results": results}


@app.get("/api/capture/kinds")
def capture_kinds():
    return sorted({k for m in MODULES if isinstance(m.get("capture"), dict) for k in m["capture"]})


@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__, "home": str(config.HOME), "modules": [m["slug"] for m in MODULES]}


@app.get("/reglages")
def settings_page(request: Request):
    return ui.render(request, "settings.html", home=config.HOME, version=__version__, modules=MODULES,
                     settings=config.load_settings(), active="reglages")


@app.exception_handler(404)
async def not_found(request: Request, exc):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": getattr(exc, "detail", "Introuvable")}, status_code=404)
    return ui.render(request, "404.html", status_code=404)


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return RedirectResponse("/static/favicon.svg")
