"""
Desfilming Backup — sincronització de dues carpetes (p. ex. disc del projecte ↔ NAS).

Principis:
  * Primer es compara, sense tocar res. L'usuari decideix què es fa amb cada diferència.
  * Mai s'esborra res. Quan un arxiu se substitueix per una altra versió, l'anterior es
    desa a _VERSIONS_ANTERIORS/<data>/ del mateix costat.
  * Cada còpia es verifica amb xxHash64 (lectura de l'original + relectura de la còpia).
  * La data de modificació es conserva, perquè la comparació següent sigui fiable.
"""
from __future__ import annotations

import csv
import datetime as _dt
import fnmatch
import html
import os
import threading
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Callable, Optional

import core

VERSIONS_DIR = "_VERSIONS_ANTERIORS"
# Carpetes que la mateixa app crea i que no s'han de comparar mai
APP_DIRS = {VERSIONS_DIR, core.REPORTS_DIR, core.META_DIR}
DEFAULT_EXCLUDES = ["._*", ".DS_Store", "Thumbs.db", "desktop.ini", ".Spotlight-V100", ".Trashes",
                    ".fseventsd", ".TemporaryItems", "$RECYCLE.BIN", "System Volume Information", "*.part"]
MTIME_TOLERANCE = 2.0          # FAT/exFAT i SMB arrodoneixen a 2 s

# Estats d'una entrada
NOU = "nou"                    # només a l'origen
DIFERENT = "diferent"          # als dos costats, contingut diferent
NOMES_DESTI = "nomes_desti"    # només al destí
IGUAL = "igual"

# Accions possibles
A_COPY = "copia"               # origen → destí (arxiu nou)
A_USE_SRC = "origen"           # la bona és la de l'origen: substitueix la del destí
A_USE_DST = "desti"            # la bona és la del destí: substitueix la de l'origen
A_PULL = "porta"               # només al destí → copia'l a l'origen
A_SKIP = "omet"


@dataclass
class Entry:
    rel: str
    status: str
    src_size: Optional[int] = None
    src_mtime: Optional[float] = None
    dst_size: Optional[int] = None
    dst_mtime: Optional[float] = None
    newer: Optional[str] = None        # "origen" | "desti" | None
    checked_hash: bool = False         # s'ha comprovat el contingut amb hash

    def default_action(self) -> str:
        if self.status == NOU:
            return A_COPY
        if self.status == DIFERENT:
            return A_USE_DST if self.newer == "desti" else A_USE_SRC
        return A_SKIP


class Cancelled(Exception):
    pass


def _excluded(name: str, patterns: list[str]) -> bool:
    if name in APP_DIRS or core.is_ignored(name):
        return True
    return any(fnmatch.fnmatch(name, p) for p in patterns)


def walk(root: Path, patterns: list[str], cancel: threading.Event,
         tick: Optional[Callable[[int], None]] = None) -> dict:
    """{rel: (size, mtime)} de tots els fitxers sota root."""
    out = {}
    root = Path(root)
    n = 0
    for dirpath, dirs, names in os.walk(root):
        if cancel.is_set():
            raise Cancelled()
        dirs[:] = sorted(d for d in dirs if not _excluded(d, patterns))
        for nm in names:
            if _excluded(nm, patterns):
                continue
            p = Path(dirpath) / nm
            try:
                st = p.stat()
            except OSError:
                continue
            if not os.path.isfile(p):
                continue
            out[p.relative_to(root).as_posix()] = (st.st_size, st.st_mtime)
            n += 1
            if tick and n % 500 == 0:
                tick(n)
    if tick:
        tick(n)
    return out


# --------------------------------------------------------------------------- #
# Comparació
# --------------------------------------------------------------------------- #
class Comparison:
    def __init__(self, src: Path, dst: Path, patterns: Optional[list[str]] = None, deep: bool = False):
        self.src, self.dst = Path(src), Path(dst)
        self.patterns = list(patterns if patterns is not None else DEFAULT_EXCLUDES)
        self.deep = deep
        self.cancel_event = threading.Event()
        self.phase = ""
        self.counted = 0
        self.hash_done = 0
        self.hash_total = 0
        self.entries: list[Entry] = []
        self.equal_count = 0
        self.equal_bytes = 0
        self.src_total = 0
        self.dst_total = 0
        self.error: Optional[str] = None
        self.finished = False

    def run(self):
        try:
            self._run()
        except Cancelled:
            self.error = "Comparació cancel·lada."
        except Exception as e:  # noqa
            self.error = str(e)
        finally:
            self.finished = True

    def _run(self):
        if not self.src.is_dir():
            raise ValueError(f"No es troba la carpeta d'origen: {self.src}")
        if not self.dst.is_dir():
            raise ValueError(f"No es troba la carpeta de destí: {self.dst}")
        sr, dr = self.src.resolve(), self.dst.resolve()
        if sr == dr or sr in dr.parents or dr in sr.parents:
            raise ValueError("Una carpeta no pot ser dins de l'altra.")

        self.phase = "Llegint l'origen"
        s = walk(self.src, self.patterns, self.cancel_event, lambda n: setattr(self, "counted", n))
        self.src_total = len(s)
        self.phase = "Llegint el destí"
        self.counted = 0
        d = walk(self.dst, self.patterns, self.cancel_event, lambda n: setattr(self, "counted", n))
        self.dst_total = len(d)

        entries, ambiguous = [], []
        for rel in sorted(set(s) | set(d)):
            a, b = s.get(rel), d.get(rel)
            if a and not b:
                entries.append(Entry(rel, NOU, src_size=a[0], src_mtime=a[1]))
            elif b and not a:
                entries.append(Entry(rel, NOMES_DESTI, dst_size=b[0], dst_mtime=b[1]))
            else:
                e = Entry(rel, IGUAL, a[0], a[1], b[0], b[1])
                dt = a[1] - b[1]
                if abs(dt) > MTIME_TOLERANCE:
                    e.newer = "origen" if dt > 0 else "desti"
                if a[0] != b[0]:
                    e.status = DIFERENT
                    entries.append(e)
                elif e.newer or self.deep:
                    # mateixa mida però dates diferents (o comprovació a fons): cal mirar el contingut
                    ambiguous.append(e)
                else:
                    self.equal_count += 1
                    self.equal_bytes += a[0]

        if ambiguous:
            self.phase = "Comprovant el contingut"
            self.hash_total = sum(e.src_size for e in ambiguous) * 2
            for e in ambiguous:
                hs = core.hash_file(self.src / e.rel, self.cancel_event, self._hb)
                hd = core.hash_file(self.dst / e.rel, self.cancel_event, self._hb)
                e.checked_hash = True
                if hs == hd:
                    self.equal_count += 1
                    self.equal_bytes += e.src_size
                else:
                    e.status = DIFERENT
                    entries.append(e)
            entries.sort(key=lambda x: x.rel)
        self.entries = entries
        self.phase = "Fet"

    def _hb(self, n):
        self.hash_done += n

    def progress(self) -> dict:
        return {"phase": self.phase, "counted": self.counted, "finished": self.finished,
                "hash_done": self.hash_done, "hash_total": self.hash_total, "error": self.error}

    def summary(self) -> dict:
        c = {NOU: 0, DIFERENT: 0, NOMES_DESTI: 0}
        b = {NOU: 0, DIFERENT: 0, NOMES_DESTI: 0}
        for e in self.entries:
            c[e.status] += 1
            b[e.status] += (e.src_size if e.src_size is not None else e.dst_size) or 0
        return {"counts": c, "bytes": b, "equal": self.equal_count, "equal_bytes": self.equal_bytes,
                "src_total": self.src_total, "dst_total": self.dst_total,
                "identical": not self.entries}

    def tree(self) -> dict:
        """Arbre amb només les rutes que tenen alguna diferència (per a la interfície)."""
        root = {"name": self.src.name, "rel": "", "dir": True, "children": {}}
        for e in self.entries:
            parts = e.rel.split("/")
            node = root
            for i, p in enumerate(parts[:-1]):
                rel = "/".join(parts[:i + 1])
                node = node["children"].setdefault(p, {"name": p, "rel": rel, "dir": True, "children": {}})
            node["children"][parts[-1]] = {"name": parts[-1], "rel": e.rel, "dir": False,
                                           **asdict(e), "action": e.default_action()}

        def finish(n):
            if n["dir"]:
                kids = sorted(n["children"].values(), key=lambda k: (not k["dir"], k["name"].lower()))
                n["children"] = [finish(k) for k in kids]
            return n
        return finish(root)


# --------------------------------------------------------------------------- #
# Execució
# --------------------------------------------------------------------------- #
class SyncJob:
    def __init__(self, src: Path, dst: Path, entries: list[Entry], actions: dict,
                 patterns: Optional[list[str]] = None, log: Optional[Callable[[str], None]] = None):
        self.src, self.dst = Path(src), Path(dst)
        self.patterns = patterns
        by_rel = {e.rel: e for e in entries}
        self.tasks = []        # (entry, action)
        for rel, act in actions.items():
            e = by_rel.get(rel)
            if e and act != A_SKIP:
                self.tasks.append((e, act))
        self.tasks.sort(key=lambda t: t[0].rel)
        self._log = log or (lambda s: None)
        self.cancel_event = threading.Event()
        self.prog = core.Progress()
        self.results: list[dict] = []
        self.started_at = _dt.datetime.now()
        self.finished_at: Optional[_dt.datetime] = None
        self.stamp = self.started_at.strftime("%Y-%m-%d_%H%M%S")
        self.after: Optional[dict] = None   # resultat de la comparació final
        self.report: Optional[Path] = None

    def log(self, m):
        self._log(f"[{_dt.datetime.now():%H:%M:%S}] {m}")

    def cancel(self):
        self.cancel_event.set()

    def _direction(self, act):
        """(de, a, mida) per a cada acció."""
        return {
            A_COPY: (self.src, self.dst),
            A_USE_SRC: (self.src, self.dst),
            A_USE_DST: (self.dst, self.src),
            A_PULL: (self.dst, self.src),
        }[act]

    def run(self):
        p = self.prog
        p.total_files = len(self.tasks)
        size = lambda e, a: (e.src_size if a in (A_COPY, A_USE_SRC) else e.dst_size) or 0
        p.total_bytes = sum(size(e, a) * 2 for e, a in self.tasks)   # còpia + verificació
        p.started = time.time()
        p.phase = "Sincronitzant"
        self.log(f"Origen: {self.src}")
        self.log(f"Destí: {self.dst}")
        self.log(f"{len(self.tasks)} operacions, {core.human_size(sum(size(e, a) for e, a in self.tasks))}")
        # espai lliure
        need_dst = sum(size(e, a) for e, a in self.tasks if a in (A_COPY, A_USE_SRC))
        need_src = sum(size(e, a) for e, a in self.tasks if a in (A_USE_DST, A_PULL))
        for root, need in ((self.dst, need_dst), (self.src, need_src)):
            fs = core.free_space(root)
            if need and fs is not None and fs < need:
                raise ValueError(f"No hi ha prou espai a {root}: calen {core.human_size(need)}, "
                                 f"n'hi ha {core.human_size(fs)}.")
        try:
            for e, act in self.tasks:
                if self.cancel_event.is_set():
                    raise Cancelled()
                p.current = e.rel
                res = {"rel": e.rel, "action": act, "status": "", "detail": "", "hash": ""}
                for attempt in range(core.MAX_RETRIES + 1):
                    try:
                        res["hash"], res["detail"] = self._do(e, act)
                        res["status"] = "fet"
                        break
                    except Cancelled:
                        raise
                    except Exception as ex:
                        if attempt >= core.MAX_RETRIES:
                            res["status"], res["detail"] = "error", str(ex)
                            self.log(f"ERROR {e.rel}: {ex}")
                        else:
                            self.log(f"Reintent {attempt + 1} de {e.rel}: {ex}")
                self.results.append(res)
                p.done_files += 1
        except Cancelled:
            self.log("Sincronització aturada.")
            done = {r["rel"] for r in self.results}
            for e, act in self.tasks:
                if e.rel not in done:
                    self.results.append({"rel": e.rel, "action": act, "status": "cancel·lat",
                                         "detail": "", "hash": ""})
        finally:
            self.finished_at = _dt.datetime.now()
            p.phase = "Comprovant que les carpetes siguin iguals"
            try:
                c = Comparison(self.src, self.dst, self.patterns)
                c._run()
                self.after = c.summary()
                self.after_entries = c.entries
            except Exception as ex:
                self.log(f"No s'ha pogut fer la comprovació final: {ex}")
            try:
                self.report = self._write_report()
            except Exception as ex:
                self.log(f"No s'ha pogut escriure l'informe: {ex}")
            s = self.summary()
            self.log(f"Acabat: {s['fet']} fets, {s['error']} errors, {s['cancel·lat']} cancel·lats.")
            p.phase = "Acabat"

    def _do(self, e: Entry, act: str):
        frm, to = self._direction(act)
        src_p, dst_p = frm / e.rel, to / e.rel
        detail = ""
        if dst_p.exists():
            # mai se sobreescriu: l'anterior va a _VERSIONS_ANTERIORS/<data>/
            keep = to / VERSIONS_DIR / self.stamp / e.rel
            detail = f"Versió anterior desada a {VERSIONS_DIR}/{self.stamp}/"
        else:
            keep = None
        h = self._copy_verified(src_p, dst_p, keep)
        return h, detail

    def _copy_verified(self, src_p: Path, dst_p: Path, keep: Optional[Path]) -> str:
        p = self.prog
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        part = dst_p.with_name(dst_p.name + ".part")
        h = core._new_hasher()
        try:
            with open(src_p, "rb") as fin, open(part, "wb") as fo:
                t_last = time.time()
                while True:
                    if self.cancel_event.is_set():
                        raise Cancelled()
                    b = fin.read(core.CHUNK)
                    if not b:
                        break
                    h.update(b)
                    fo.write(b)
                    now = time.time()
                    dt = max(now - t_last, 1e-6)
                    t_last = now
                    inst = len(b) / dt
                    p.xfer_speed = inst if p.xfer_speed == 0 else p.xfer_speed * .8 + inst * .2
                    p.xfer_bytes += len(b)
                    p.xfer_time += dt
                    p.done_bytes += len(b)
                fo.flush()
                os.fsync(fo.fileno())
            digest = h.hexdigest()
            vh = core.hash_file(part, self.cancel_event, lambda n: setattr(p, "done_bytes", p.done_bytes + n))
            if vh != digest:
                raise IOError("La verificació de la còpia ha fallat")
            if keep is not None:
                keep.parent.mkdir(parents=True, exist_ok=True)
                os.replace(dst_p, keep)
            os.replace(part, dst_p)
            st = src_p.stat()
            try:
                os.utime(dst_p, (st.st_atime, st.st_mtime))
            except OSError:
                pass
            return digest
        finally:
            if part.exists():
                try:
                    part.unlink()
                except OSError:
                    pass

    def summary(self) -> dict:
        c = {"fet": 0, "error": 0, "cancel·lat": 0}
        for r in self.results:
            c[r["status"]] = c.get(r["status"], 0) + 1
        c["total"] = len(self.results)
        c["identical"] = bool(self.after and self.after["identical"])
        c["remaining"] = self.after["counts"] if self.after else None
        return c

    def _write_report(self) -> Path:
        rdir = self.dst / core.REPORTS_DIR
        rdir.mkdir(exist_ok=True)
        base = f"SYNC_{self.stamp}"
        labels = {A_COPY: "Copiat al destí", A_USE_SRC: "Versió de l'origen → destí",
                  A_USE_DST: "Versió del destí → origen", A_PULL: "Copiat a l'origen"}
        with open(rdir / f"{base}.csv", "w", newline="", encoding="utf-8-sig") as fp:
            w = csv.writer(fp, delimiter=";")
            w.writerow(["fitxer", "acció", "estat", core.HASH_NAME, "detall"])
            for r in self.results:
                w.writerow([r["rel"], labels.get(r["action"], r["action"]), r["status"], r["hash"], r["detail"]])
        s = self.summary()
        ok = s["identical"]
        rows = "".join(f"<tr class='{html.escape(r['status'])}'><td>{html.escape(r['rel'])}</td>"
                       f"<td>{labels.get(r['action'], r['action'])}</td><td>{html.escape(r['status'])}</td>"
                       f"<td class='mono'>{r['hash']}</td><td>{html.escape(r['detail'])}</td></tr>"
                       for r in self.results)
        rem = s["remaining"] or {}
        verdict = ("LES DUES CARPETES SÓN IDÈNTIQUES" if ok else
                   f"QUEDEN DIFERÈNCIES: {rem.get(NOU, 0)} només a l'origen, {rem.get(DIFERENT, 0)} diferents, "
                   f"{rem.get(NOMES_DESTI, 0)} només al destí")
        doc = f"""<!DOCTYPE html><html lang="ca"><head><meta charset="utf-8"><title>Sincronització {self.stamp}</title>
<style>body{{font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;margin:32px;color:#111}}
.v{{display:inline-block;padding:8px 14px;border-radius:6px;font-weight:700;color:#fff;background:{'#1f8a4c' if ok else '#c97a00'}}}
table{{border-collapse:collapse;width:100%;margin-top:16px;font-size:12px}}th,td{{text-align:left;padding:5px 8px;border-bottom:1px solid #e5e5e5}}
.mono{{font-family:Menlo,Consolas,monospace}}tr.error td{{background:#fdecea}}</style></head><body>
<h1 style="font-size:20px">Informe de sincronització</h1>
<p>Origen: {html.escape(str(self.src))}<br>Destí: {html.escape(str(self.dst))}<br>
Inici: {self.started_at:%d/%m/%Y %H:%M:%S}</p>
<div class="v">{verdict}</div>
<p>{s['fet']} operacions fetes · {s['error']} errors · {s['cancel·lat']} cancel·lades.
Les versions substituïdes es conserven a <b>{VERSIONS_DIR}/{self.stamp}/</b>.</p>
<table><tr><th>Fitxer</th><th>Acció</th><th>Estat</th><th>{core.HASH_NAME}</th><th>Detall</th></tr>{rows}</table>
</body></html>"""
        p = rdir / f"{base}.html"
        p.write_text(doc, encoding="utf-8")
        return p
