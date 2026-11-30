"""Ligne de commande du Beat Digger (utilisée par le LaunchAgent macOS).

    python -m jos.modules.beats.cli dig [--force]
    python -m jos.modules.beats.cli download <url> [<url>...] [--wav]
    python -m jos.modules.beats.cli analyze <fichier ou dossier> [...]

Les jobs sont traités dans ce process (pas besoin que l'app soit ouverte). Si l'app tourne en
même temps, les deux se partagent la file sans doublon (réclamation atomique des jobs).
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from jos import config, db

from . import analysis, digger, service, worker, youtube
from .schema import SCHEMA


def _setup() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config.ensure_home()
    db.register_schema(SCHEMA)
    db.migrate()


def _report_jobs(ids: list[int] | None = None) -> int:
    failed = 0
    for job in worker.list_jobs(500):
        if ids is not None and job["id"] not in ids:
            continue
        if job["status"] == "error":
            failed += 1
        print(f"  [{job['status']:>9}] {job.get('title') or job['target']} — {job.get('message') or ''}")
    return failed


def cmd_dig(args: argparse.Namespace) -> int:
    try:
        sel = digger.run(force=args.force)
    except digger.DigError as exc:
        print(f"Digger : {exc}", file=sys.stderr)
        return 2
    print(f"Sélection du {sel['day']} : {sel.get('message') or ''}")
    processed = worker.drain()
    print(f"{processed} job(s) traité(s).")
    for it in digger.get_selection(sel["day"])["items"]:
        t = it.get("track") or {}
        bits = [f"{round(t['bpm'])} BPM" if t.get("bpm") else "", f"{t['key_en']} ({t['camelot']})" if t.get("key_en") else ""]
        print(f"  {it['rank']:>2}. [{round(it['score']):>3}] {it['title']} — {' · '.join(b for b in bits if b)}")
    return 0 if sel["status"] != "error" else 1


def cmd_download(args: argparse.Namespace) -> int:
    urls = youtube.split_urls(" ".join(args.urls))
    if not urls:
        print("Aucun lien YouTube reconnu.", file=sys.stderr)
        return 2
    fmt = "wav" if args.wav else None
    for u in urls:
        worker.enqueue_download(u, audio_format=fmt)
    worker.drain()
    return 1 if _report_jobs() else 0


def cmd_analyze(args: argparse.Namespace) -> int:
    settings = service.get_settings()
    errors = 0
    for raw in args.paths:
        path = Path(raw).expanduser()
        if path.is_dir():
            res = service.add_folder(str(path), watched=not args.copy)
            print(f"{res['folder']} : {res['added']} nouveau(x) fichier(s) sur {res['total']}")
            continue
        if not args.save:
            try:
                r = analysis.analyze_file(path, (settings["bpm_min"], settings["bpm_max"]), settings["analysis_seconds"],
                                          with_waveform=False)
            except analysis.AnalysisError as exc:
                print(f"{path.name} : {exc}", file=sys.stderr)
                errors += 1
                continue
            print(f"{path.name} : {r['bpm']} BPM (½/2× {r['bpm_alt']}, conf. {r['bpm_confidence']:.0%}) · "
                  f"{r['key_fr']} · {r['key_en']} · {r['camelot']} (conf. {r['key_confidence']:.0%}) · "
                  f"{r['loudness']} {r['loudness_unit']} · énergie {r['energy']}")
            continue
        track_id, _ = service.import_file(path, copy=args.copy)
        worker.enqueue_analyze(track_id, title=path.name)
    worker.drain()
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m jos.modules.beats.cli", description="Beat Digger")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("dig", help="Construit la sélection du jour (téléchargement + analyse)")
    p.add_argument("--force", action="store_true", help="Relance même si la sélection du jour existe (ajoute des prods)")
    p.set_defaults(fn=cmd_dig)
    p = sub.add_parser("download", help="Télécharge et analyse des vidéos / playlists YouTube")
    p.add_argument("urls", nargs="+")
    p.add_argument("--wav", action="store_true", help="WAV au lieu de MP3 320k")
    p.set_defaults(fn=cmd_download)
    p = sub.add_parser("analyze", help="Analyse des fichiers (affiche le résultat) ou un dossier (ajouté à la bibliothèque)")
    p.add_argument("paths", nargs="+")
    p.add_argument("--save", action="store_true", help="Ajoute aussi les fichiers à la bibliothèque")
    p.add_argument("--copy", action="store_true", help="Copie dans la bibliothèque au lieu de référencer")
    p.set_defaults(fn=cmd_analyze)
    args = parser.parse_args(argv)
    _setup()
    try:
        return args.fn(args)
    except service.BeatsError as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
