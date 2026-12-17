"""Pont entre la interfície (HTML) i el motor de còpia."""
from __future__ import annotations

import json
import re
import os
import platform
import subprocess
import threading
import time
from pathlib import Path

import core


def _config_dir() -> Path:
    if platform.system() == "Darwin":
        d = Path.home() / "Library" / "Application Support" / "Desfilming Backup"
    elif platform.system() == "Windows":
        d = Path(os.environ.get("APPDATA", Path.home())) / "Desfilming Backup"
    else:
        d = Path.home() / ".config" / "desfilming-backup"
    d.mkdir(parents=True, exist_ok=True)
    return d


class Api:
    def __init__(self):
        self._window = None
        self._cfg_path = _config_dir() / "config.json"
        self._cfg = {"destinations": [], "template": core.DEFAULT_TEMPLATE,
                     "last": {}, "cards": {}, "accent": "system"}
        try:
            self._cfg.update(json.loads(self._cfg_path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self._job: core.OffloadJob | None = None
        self._thread: threading.Thread | None = None
        self._log: list[str] = []
        self._error: str | None = None
        self._last_card: dict | None = None
        self._last_info: dict | None = None
        self._summary_cache: dict = {}

    # ------------------------------------------------------------ helpers
    def _save(self):
        try:
            self._cfg_path.write_text(json.dumps(self._cfg, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
        except OSError:
            pass

    def _info(self, d: dict) -> core.JobInfo:
        return core.JobInfo(**{k: str(d.get(k, "") or "").strip()
                               for k in core.JobInfo.__dataclass_fields__})

    def _dest_dirs(self, info: core.JobInfo):
        sub = core.build_subpath(self._cfg["template"], info)
        return sub, [Path(d) / sub for d in self._cfg["destinations"]]

    def _pick(self, title: str):
        import webview
        if not self._window:
            return None
        r = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if not r:
            return None
        return r[0] if isinstance(r, (list, tuple)) else r

    # ------------------------------------------------------------ init/state
    def init(self):
        return {"platform": platform.system(), "version": core.APP_VERSION,
                "template": self._cfg["template"], "default_template": core.DEFAULT_TEMPLATE,
                "last": self._cfg.get("last", {}), "accent": self._cfg.get("accent", "system"),
                "system_accent": self._system_accent()}

    def _system_accent(self) -> str:
        """Color d'accent del sistema (macOS); a Windows, el blau per defecte."""
        if platform.system() == "Darwin":
            try:
                r = subprocess.run(["defaults", "read", "-g", "AppleAccentColor"],
                                   capture_output=True, text=True, timeout=2)
                v = r.stdout.strip()
                return {"-1": "#8E8E93", "0": "#FF453A", "1": "#FF9F0A", "2": "#FFD60A",
                        "3": "#30D158", "4": "#0A84FF", "5": "#BF5AF2", "6": "#FF375F"}.get(v, "#0A84FF")
            except Exception:
                return "#0A84FF"
        if platform.system() == "Windows":
            try:
                import winreg
                k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\DWM")
                v, _ = winreg.QueryValueEx(k, "AccentColor")   # ABGR
                r_, g, b = v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF
                return f"#{r_:02X}{g:02X}{b:02X}"
            except Exception:
                return "#0A84FF"
        return "#0A84FF"

    def set_accent(self, value: str):
        v = (value or "system").strip()
        if v != "system" and not re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
            return {"error": "Color no vàlid."}
        self._cfg["accent"] = v
        self._save()
        return {"ok": True, "accent": v}

    def volumes(self):
        vols = core.list_volumes()
        dests = []
        for d in self._cfg["destinations"]:
            p = Path(d)
            fs = core.free_space(p) if p.exists() else None
            dests.append({"path": d, "name": p.name or d,
                          "volume": (Path(core.volume_of(p) or "").name or p.name or d),
                          "connected": p.exists(), "free": fs})
        dest_vols = {core.volume_of(Path(d)) for d in self._cfg["destinations"]}
        others = [v for v in vols if v["kind"] != "card" and v["path"] not in dest_vols]
        cards = [v for v in vols if v["kind"] == "card"]
        return {"cards": cards, "destinations": dests, "others": others}

    # ------------------------------------------------------------ card
    def pick_card(self):
        return self._pick("Tria la targeta o carpeta d'origen")

    def scan_card(self, path: str):
        p = Path(path)
        if not p.is_dir():
            return {"error": "No es troba la carpeta."}
        s = core.card_summary(p)
        self._summary_cache[path] = s
        known = self._cfg["cards"].get(s["fingerprint"])
        last = self._cfg.get("last", {})
        info = {
            "client": last.get("client", ""), "projecte": last.get("projecte", ""),
            "data": s["date"], "dia": last.get("dia", ""),
            "camera": s["camera"] or last.get("camera", ""),
            "targeta": core.sanitize(s["name"]), "operador": last.get("operador", ""),
            "notes": "",
        }
        if known:
            info.update(known)
        s["info"] = info
        s["known"] = bool(known)
        s["status"] = self.card_status(path, info)
        return s

    def card_status(self, path: str, info: dict | None):
        """Estat de la targeta respecte de cada destí (només per mida, és ràpid)."""
        dests = self._cfg["destinations"]
        if not dests:
            return {"state": "no_dests", "per_dest": []}
        if info is None:
            return {"state": "unknown", "per_dest": [
                {"path": d, "state": "pendent" if Path(d).exists() else "desconnectat"}
                for d in dests]}
        sub, dirs = self._dest_dirs(self._info(info))
        live = [dd for d, dd in zip(dests, dirs) if Path(d).exists()]
        res = core.check_missing(Path(path), live) if live else {"per_dest": {}, "total": 0}
        per = []
        for d, dd in zip(dests, dirs):
            if not Path(d).exists():
                per.append({"path": d, "state": "desconnectat"})
                continue
            r = res["per_dest"].get(str(dd))
            if r is None:
                r = {"falten": res.get("total", 0), "falten_bytes": 0, "diferents": 0}
            if r["falten"] == 0 and r["diferents"] == 0:
                per.append({"path": d, "state": "complet"})
            else:
                per.append({"path": d, "state": "falten", "falten": r["falten"] + r["diferents"]})
        connected = [x for x in per if x["state"] != "desconnectat"]
        if connected and all(x["state"] == "complet" for x in connected):
            st = "complet"
        else:
            st = "falten"
        return {"state": st, "per_dest": per, "total": res.get("total", 0)}

    def preview(self, path: str, info: dict):
        try:
            inf = self._info(info)
            sub = core.build_subpath(self._cfg["template"], inf)
        except ValueError as e:
            return {"error": str(e)}
        first = next((d for d in self._cfg["destinations"] if Path(d).exists()), None)
        tree = core.tree_preview(Path(first), sub) if first else \
            [{"name": n, "depth": i, "exists": False} for i, n in enumerate(sub.split("/"))]
        return {"subpath": sub, "tree": tree,
                "dest_name": (Path(first).name if first else None),
                "status": self.card_status(path, info)}

    # ------------------------------------------------------------ destinations
    def add_destination(self, path: str | None = None):
        if not path:
            path = self._pick("Tria una carpeta de destí")
        if not path:
            return False
        path = str(Path(path))
        if path not in self._cfg["destinations"]:
            self._cfg["destinations"].append(path)
            self._save()
        return True

    def remove_destination(self, path: str):
        self._cfg["destinations"] = [d for d in self._cfg["destinations"] if d != path]
        self._save()
        return True

    def set_template(self, t: str):
        t = (t or "").strip() or core.DEFAULT_TEMPLATE
        try:
            core.build_subpath(t, core.JobInfo(data="2026-01-01"))
        except ValueError as e:
            return {"error": str(e)}
        self._cfg["template"] = t
        self._save()
        return {"ok": True, "template": t}

    # ------------------------------------------------------------ copy
    def start(self, path: str, info: dict):
        if self._thread and self._thread.is_alive():
            return {"error": "Ja hi ha una còpia en marxa."}
        dests = [Path(d) for d in self._cfg["destinations"] if Path(d).exists()]
        if not dests:
            return {"error": "No hi ha cap disc de destí connectat."}
        inf = self._info(info)
        if not inf.projecte or not inf.targeta:
            return {"error": "Cal omplir com a mínim el projecte i la targeta."}
        self._log, self._error = [], None
        self._last_info = info
        self._cfg["last"] = {k: info.get(k, "") for k in ("client", "projecte", "dia", "camera", "operador")}
        self._save()
        try:
            self._job = core.OffloadJob(Path(path), dests, inf, self._cfg["template"],
                                        log=self._log.append)
        except ValueError as e:
            return {"error": str(e)}
        self._last_card = self._summary_cache.get(path) or core.card_summary(Path(path))

        def run():
            try:
                self._job.run()
                s = self._job.summary()
                if s["ok"] and s["conflicte"] == 0:
                    self._cfg["cards"][self._last_card["fingerprint"]] = {
                        k: info.get(k, "") for k in core.JobInfo.__dataclass_fields__}
                    self._save()
            except ValueError as e:
                self._error = str(e)
            except Exception as e:  # noqa
                self._error = f"Error inesperat: {e}"

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
        return {"ok": True, "destinations": [str(d) for d in dests]}

    def progress(self):
        j = self._job
        if not j:
            return {"running": False}
        running = bool(self._thread and self._thread.is_alive())
        p = j.prog
        frac = min(1.0, p.done_bytes / p.total_bytes) if p.total_bytes else 0.0
        card_bytes = (self._last_card or {}).get("bytes", 0)
        dur = ((j.finished_at or __import__("datetime").datetime.now()) - j.started_at).total_seconds() \
            if j.started_at else 0
        out = {
            "running": running, "phase": p.phase, "fraction": frac,
            "speed": p.xfer_speed if running else 0.0,
            "avg_speed": (p.xfer_bytes / p.xfer_time) if p.xfer_time > 0 else 0.0,
            "duration": dur,
            "files_done": p.done_files, "files_total": p.total_files,
            "bytes_done": int(frac * card_bytes), "bytes_total": card_bytes,
            "eta": p.eta, "current": p.current, "error": self._error,
            "log": self._log[-200:],
        }
        if not running:
            s = j.summary() if j.results else None
            out["summary"] = s
            out["reports"] = [str(x) for x in j.report_paths]
            out["dest_dirs"] = [str(d) for d in j.dest_dirs]
        return out

    def cancel(self):
        if self._job:
            self._job.cancel()
        return True

    def is_busy(self):
        return bool(self._thread and self._thread.is_alive())

    # ------------------------------------------------------------ system
    def open_path(self, path: str):
        p = str(path)
        if platform.system() == "Darwin":
            subprocess.Popen(["open", p])
        elif platform.system() == "Windows":
            os.startfile(p)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", p])
        return True

    def reveal(self, paths: list):
        for p in paths:
            if Path(p).exists():
                self.open_path(p)
        return True
