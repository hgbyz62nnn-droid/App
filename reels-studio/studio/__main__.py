"""CLI:  .venv\\Scripts\\python.exe -m studio <command> ...

  doctor                                 check tools, fonts, music library
  analyze    <project> [--dlog auto|on|off]
  transcribe <project> [--model large-v3] [--lang ar]
  gemini shots <project> [--skip c2,c5] [--model M]   optional: Gemini rates moments + flags rule problems
  gemini ref   <file|url> [--name N] [--model M]       optional: Gemini breaks down a reference reel's style
  plan       <project> --style NAME [--mode auto|talking|travel] [--duration S] [--title T] [--location L] [--music FILE]
  approve    <project>                   mark plan.json approved (only after the user said yes)
  render     <project> [--draft]         needs an approved plan
  qc         <project>                   duration / loudness / safe-zone report + review sheet
  music add  <file> --license L --source S --moods a,b [--title T]
  music list
  styles
"""
from __future__ import annotations

import argparse
import sys

from .common import MUSIC, STYLES, read_json, setup_logging, work_dir, write_json


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Arabic text in a Windows console
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="studio")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    sub.add_parser("styles")
    p = sub.add_parser("analyze"); p.add_argument("project"); p.add_argument("--dlog", default="auto", choices=["auto", "on", "off"])
    p = sub.add_parser("transcribe"); p.add_argument("project"); p.add_argument("--model", default="large-v3"); p.add_argument("--lang", default=None)
    g = sub.add_parser("gemini"); gs = g.add_subparsers(dest="gcmd", required=True)
    p = gs.add_parser("shots"); p.add_argument("project"); p.add_argument("--skip", default=""); p.add_argument("--model")
    p = gs.add_parser("ref"); p.add_argument("source"); p.add_argument("--name"); p.add_argument("--model")
    p = sub.add_parser("plan"); p.add_argument("project"); p.add_argument("--style", required=True)
    p.add_argument("--mode", default="auto", choices=["auto", "talking", "travel"]); p.add_argument("--duration", type=float)
    p.add_argument("--title"); p.add_argument("--location"); p.add_argument("--music")
    p = sub.add_parser("approve"); p.add_argument("project")
    p = sub.add_parser("render"); p.add_argument("project"); p.add_argument("--draft", action="store_true")
    p = sub.add_parser("qc"); p.add_argument("project")
    m = sub.add_parser("music"); ms = m.add_subparsers(dest="mcmd", required=True)
    a = ms.add_parser("add"); a.add_argument("file"); a.add_argument("--license", required=True)
    a.add_argument("--source", required=True); a.add_argument("--moods", default=""); a.add_argument("--title")
    ms.add_parser("list")
    args = ap.parse_args(argv)
    setup_logging(getattr(args, "project", None))

    if args.cmd == "doctor":
        from .doctor import doctor
        return doctor()
    if args.cmd == "styles":
        for p in sorted(STYLES.glob("*.json")):
            s = read_json(p); print(f"{p.stem:20} {s.get('label_ar', '')}  - {s.get('description', '')}")
        return 0
    if args.cmd == "analyze":
        from .analyze import analyze
        analyze(args.project, args.dlog)
    elif args.cmd == "transcribe":
        from .transcribe import transcribe
        transcribe(args.project, args.model, args.lang)
    elif args.cmd == "gemini":
        from . import gemini
        model = args.model or gemini.MODEL
        if args.gcmd == "shots":
            print(gemini.shots(args.project, model, [x.strip() for x in args.skip.split(",") if x.strip()]))
        else:
            print(gemini.ref(args.source, args.name, model))
    elif args.cmd == "plan":
        from .plan import make_plan
        make_plan(args.project, args.style, args.mode, args.duration, args.title, args.location, args.music)
        print(work_dir(args.project) / "plan.md")
    elif args.cmd == "approve":
        path = work_dir(args.project) / "plan.json"
        plan = read_json(path)
        if not plan:
            raise SystemExit("No plan.json yet.")
        plan["approved"] = True; write_json(path, plan); print("approved")
    elif args.cmd == "render":
        from .render import render
        print(render(args.project, draft=args.draft))
    elif args.cmd == "qc":
        from .qc import qc
        return qc(args.project)
    elif args.cmd == "music":
        from pathlib import Path
        from .audio import LIBRARY, add_track
        if args.mcmd == "add":
            moods = [x.strip() for x in args.moods.split(",") if x.strip()]
            print(add_track(Path(args.file), args.license, args.source, moods, args.title))
        else:
            for t in read_json(LIBRARY, []):
                ok = "OK " if (MUSIC / t["file"]).exists() else "MISSING"
                print(f"{ok} {t['file']:32} {t['bpm']:5.0f} BPM {t['duration']:6.1f}s  {','.join(t['moods'])}  [{t['license']}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
