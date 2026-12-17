"""
Desfilming Backup — motor de còpia verificada.

Principis:
  * L'origen (la targeta) només s'obre en mode lectura. Mai s'hi escriu res.
  * Cada fitxer es llegeix un sol cop de l'origen i s'escriu a tots els destins
    alhora, calculant-ne el hash (xxHash64) al vol.
  * Després es torna a llegir cada còpia del disc de destí i se'n compara el hash.
    Només si coincideix el fitxer es dona per bo.
  * Si un fitxer ja existeix al destí i és idèntic, no es torna a copiar.
    Si existeix però és diferent, no es sobreescriu mai: es desa amb un sufix.
"""
from __future__ import annotations

import csv
import datetime as _dt
import html
import json
import os
import platform
import re
import shutil
import socket
import threading
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Optional
from xml.sax.saxutils import escape as xml_escape

try:
    import xxhash

    def _new_hasher():
        return xxhash.xxh64()

    HASH_NAME = "xxhash64"
except ImportError:  # pragma: no cover - només si falta la dependència
    import hashlib

    def _new_hasher():
        return hashlib.md5()

    HASH_NAME = "md5"

APP_NAME = "Desfilming Backup"
APP_VERSION = "1.0.0"
CHUNK = 8 * 1024 * 1024  # 8 MB
MAX_RETRIES = 2
META_DIR = ".desfilming_backup"
REPORTS_DIR = "_INFORMES"

# Fitxers de sistema que no s'han de copiar mai
IGNORED_NAMES = {
    ".DS_Store", ".Spotlight-V100", ".Trashes", ".fseventsd", ".TemporaryItems",
    ".DocumentRevisions-V100", "System Volume Information", "$RECYCLE.BIN",
    "Thumbs.db", "desktop.ini", META_DIR,
}

DEFAULT_TEMPLATE = "{projecte}/01_BRUTS/{data}_{dia}/{camera}/{targeta}"
TEMPLATE_FIELDS = ["client", "projecte", "data", "dia", "camera", "targeta", "operador", "any", "data_curta"]


# --------------------------------------------------------------------------- #
# Estructures
# --------------------------------------------------------------------------- #
@dataclass
class SourceFile:
    rel: str          # ruta relativa amb "/" com a separador
    size: int
    mtime: float


@dataclass
class FileResult:
    rel: str
    size: int
    hash: str = ""
    status: str = "pendent"   # copiat | ja_existia | conflicte | error | cancel·lat
    detail: str = ""
    dest_names: dict = field(default_factory=dict)  # dest_root -> nom final relatiu


@dataclass
class JobInfo:
    client: str = ""
    projecte: str = ""
    data: str = ""
    dia: str = ""
    camera: str = ""
    targeta: str = ""
    operador: str = ""
    notes: str = ""


class Cancelled(Exception):
    pass


# --------------------------------------------------------------------------- #
# Utilitats
# --------------------------------------------------------------------------- #
_BAD_CHARS = re.compile(r'[<>:"\\|?*\x00-\x1f]')


def sanitize(part: str) -> str:
    """Neteja un tros de ruta perquè sigui vàlid a Mac, Windows i NAS."""
    part = _BAD_CHARS.sub("_", part.strip())
    part = part.replace("/", "_").strip(" .")
    return part or "SENSE_NOM"


def build_subpath(template: str, info: JobInfo) -> str:
    values = {k: sanitize(getattr(info, k, "") or "") for k in TEMPLATE_FIELDS}
    try:
        d = _dt.date.fromisoformat(info.data)
        values["any"] = f"{d.year}"
        values["data_curta"] = d.strftime("%d.%m.%y")
    except (ValueError, TypeError):
        values["any"] = values["data_curta"] = "SENSE_DATA"
    try:
        raw = template.format(**values)
    except (KeyError, IndexError, ValueError) as e:
        raise ValueError(f"Plantilla de carpetes incorrecta: {e}")
    parts = [sanitize(p) for p in re.split(r"[\\/]+", raw) if p.strip()]
    return "/".join(parts)


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.2f} {unit}"
        n /= 1024
    return f"{n:.2f} TB"


def human_time(sec: float) -> str:
    sec = int(max(0, sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s"


def is_ignored(name: str) -> bool:
    return name in IGNORED_NAMES or name.startswith("._")


def scan_source(source: Path) -> list[SourceFile]:
    """Llista tots els fitxers útils de la targeta (sense tocar-la)."""
    source = Path(source)
    files: list[SourceFile] = []
    for root, dirs, names in os.walk(source):
        dirs[:] = sorted(d for d in dirs if not is_ignored(d))
        for n in sorted(names):
            if is_ignored(n):
                continue
            p = Path(root) / n
            try:
                st = p.stat()
            except OSError:
                continue
            if not p.is_file():
                continue
            files.append(SourceFile(p.relative_to(source).as_posix(), st.st_size, st.st_mtime))
    return files


def guess_card_name(source: Path) -> str:
    name = Path(source).name or str(source)
    return sanitize(name)


def free_space(path: Path) -> Optional[int]:
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return None


def hash_file(path: Path, cancel: Optional[threading.Event] = None,
              on_bytes: Optional[Callable[[int], None]] = None) -> str:
    h = _new_hasher()
    with open(path, "rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
            if on_bytes:
                on_bytes(len(b))
    return h.hexdigest()


def _unique_conflict_name(target: Path) -> Path:
    i = 1
    while True:
        cand = target.with_name(f"{target.stem}_CONFLICTE_{i}{target.suffix}")
        if not cand.exists():
            return cand
        i += 1


# --------------------------------------------------------------------------- #
# Planificació: què falta a cada destí
# --------------------------------------------------------------------------- #
@dataclass
class PlanEntry:
    file: SourceFile
    missing_in: list      # destins on no existeix
    present_in: list      # destins on existeix amb la mateixa mida (es verificarà)
    differs_in: list      # destins on existeix amb mida diferent


def plan(files: list[SourceFile], dest_dirs: list[Path]) -> list[PlanEntry]:
    out = []
    for f in files:
        miss, pres, diff = [], [], []
        for d in dest_dirs:
            t = Path(d) / f.rel
            if not t.exists():
                miss.append(d)
            elif t.stat().st_size == f.size:
                pres.append(d)
            else:
                diff.append(d)
        out.append(PlanEntry(f, miss, pres, diff))
    return out


# --------------------------------------------------------------------------- #
# Motor
# --------------------------------------------------------------------------- #
class Progress:
    """Informació que el motor envia a la interfície."""

    def __init__(self):
        self.phase = ""
        self.total_bytes = 0
        self.done_bytes = 0
        self.total_files = 0
        self.done_files = 0
        self.current = ""
        self.started = time.time()
        self.xfer_speed = 0.0     # velocitat de la targeta cap als discos (B/s), suavitzada
        self.xfer_bytes = 0       # bytes llegits de la targeta i escrits als destins
        self.xfer_time = 0.0      # temps dedicat a aquesta transferència

    @property
    def speed(self) -> float:
        el = time.time() - self.started
        return self.done_bytes / el if el > 0 else 0.0

    @property
    def eta(self) -> float:
        s = self.speed
        return (self.total_bytes - self.done_bytes) / s if s > 0 else 0.0


class OffloadJob:
    def __init__(self, source: Path, dest_roots: list[Path], info: JobInfo,
                 template: str = DEFAULT_TEMPLATE,
                 log: Optional[Callable[[str], None]] = None,
                 progress: Optional[Callable[[Progress], None]] = None):
        self.source = Path(source)
        self.dest_roots = [Path(d) for d in dest_roots]
        self.info = info
        self.template = template
        self.subpath = build_subpath(template, info)
        self.dest_dirs = [r / self.subpath for r in self.dest_roots]
        self._log = log or (lambda s: None)
        self._progress_cb = progress or (lambda p: None)
        self.cancel_event = threading.Event()
        self.results: list[FileResult] = []
        self.prog = Progress()
        self.started_at: Optional[_dt.datetime] = None
        self.finished_at: Optional[_dt.datetime] = None
        self.report_paths: list[Path] = []
        self._last_emit = 0.0

    # --------------------------------------------------------------- helpers
    def log(self, msg: str):
        self._log(f"[{_dt.datetime.now():%H:%M:%S}] {msg}")

    def _emit(self, force=False):
        now = time.time()
        if force or now - self._last_emit > 0.15:
            self._last_emit = now
            self._progress_cb(self.prog)

    def _add_bytes(self, n: int):
        self.prog.done_bytes += n
        self._emit()

    def cancel(self):
        self.cancel_event.set()

    def _check_cancel(self):
        if self.cancel_event.is_set():
            raise Cancelled()

    # --------------------------------------------------------------- checks
    def preflight(self, files: list[SourceFile]) -> list[str]:
        """Retorna una llista de problemes que impedeixen començar."""
        problems = []
        if not self.source.is_dir():
            problems.append("L'origen no existeix o no és una carpeta.")
        if not self.dest_roots:
            problems.append("Cal triar com a mínim un destí.")
        src_res = self.source.resolve()
        for r in self.dest_roots:
            if not r.exists():
                problems.append(f"El destí no existeix: {r}")
                continue
            rr = r.resolve()
            if rr == src_res or src_res in rr.parents:
                problems.append(f"El destí no pot ser dins de la targeta: {r}")
        existing_roots = [d.resolve() for d in self.dest_roots if d.exists()]
        if len(set(existing_roots)) < len(existing_roots):
            problems.append("Hi ha dos destins repetits.")
        needed = sum(f.size for f in files)
        for r, d in zip(self.dest_roots, self.dest_dirs):
            fs = free_space(r)
            existing = sum((d / f.rel).stat().st_size for f in files if (d / f.rel).exists())
            if fs is not None and fs < needed - existing:
                problems.append(f"No hi ha prou espai a {r}: calen {human_size(needed - existing)}, "
                                f"n'hi ha {human_size(fs)}.")
        return problems

    # --------------------------------------------------------------- main
    def run(self) -> list[FileResult]:
        self.started_at = _dt.datetime.now()
        self.prog = Progress()
        self.prog.phase = "Analitzant la targeta"
        self._emit(True)
        self.log(f"Origen: {self.source}")
        for d in self.dest_dirs:
            self.log(f"Destí: {d}")

        files = scan_source(self.source)
        if not files:
            raise ValueError("La targeta no conté cap fitxer.")
        problems = self.preflight(files)
        if problems:
            raise ValueError("\n".join(problems))

        entries = plan(files, self.dest_dirs)
        self.prog.total_files = len(files)
        # bytes totals = llegir origen + verificar cada destí (lectura) per fitxer
        self.prog.total_bytes = sum(e.file.size * (1 + len(self.dest_dirs)) for e in entries)
        self.prog.started = time.time()
        self.log(f"{len(files)} fitxers, {human_size(sum(f.size for f in files))}")

        for d in self.dest_dirs:
            d.mkdir(parents=True, exist_ok=True)

        try:
            for e in entries:
                self._check_cancel()
                self.prog.current = e.file.rel
                self.prog.phase = "Copiant i verificant"
                self._emit()
                res = self._process(e)
                self.results.append(res)
                self.prog.done_files += 1
                self._emit(True)
        except Cancelled:
            self.log("Còpia cancel·lada per l'usuari.")
            done = {r.rel for r in self.results}
            for e in entries:
                if e.file.rel not in done:
                    self.results.append(FileResult(e.file.rel, e.file.size, status="cancel·lat"))
        finally:
            self._cleanup_parts()
            self.finished_at = _dt.datetime.now()
            self.prog.phase = "Generant informes"
            self._emit(True)
            try:
                self.report_paths = self.write_reports()
            except Exception as ex:  # l'informe mai ha de tapar el resultat
                self.log(f"No s'ha pogut escriure l'informe: {ex}")
            s = self.summary()
            self.log(f"Acabat: {s['copiat']} copiats, {s['ja_existia']} ja hi eren, "
                     f"{s['conflicte']} conflictes, {s['error']} errors, {s['cancel·lat']} cancel·lats.")
            for rp in self.report_paths:
                self.log(f"Informe: {rp}")
            self.prog.phase = "Acabat"
            self._emit(True)
        return self.results

    def _process(self, e: PlanEntry) -> FileResult:
        f = e.file
        src = self.source / f.rel
        res = FileResult(f.rel, f.size)
        attempt = 0
        while True:
            try:
                return self._copy_once(e, src, res)
            except Cancelled:
                raise
            except Exception as ex:
                attempt += 1
                if attempt > MAX_RETRIES:
                    res.status = "error"
                    res.detail = str(ex)
                    self.log(f"ERROR {f.rel}: {ex}")
                    return res
                self.log(f"Reintent {attempt}/{MAX_RETRIES} de {f.rel}: {ex}")

    def _copy_once(self, e: PlanEntry, src: Path, res: FileResult) -> FileResult:
        f = e.file
        # 1) Decideix a quins destins cal escriure.
        #    - Si no existeix: s'escriu.
        #    - Si existeix amb la mateixa mida: es comprova el hash; si és igual, es salta.
        #    - Si és diferent: s'escriu amb sufix _CONFLICTE_n (mai se sobreescriu res).
        src_hash: Optional[str] = None
        targets: dict[Path, Path] = {}   # dest_dir -> ruta final
        skipped: list[Path] = []
        conflicts: list[Path] = []

        need_src_hash_first = bool(e.present_in)
        if need_src_hash_first:
            src_hash = hash_file(src, self.cancel_event, self._add_bytes)

        for d in self.dest_dirs:
            t = d / f.rel
            if d in e.missing_in or not t.exists():
                targets[d] = t
            elif d in e.present_in:
                dh = hash_file(t, self.cancel_event, self._add_bytes)
                if dh == src_hash:
                    skipped.append(d)
                    res.dest_names[str(d)] = f.rel
                else:
                    c = _unique_conflict_name(t)
                    targets[d] = c
                    conflicts.append(d)
            else:  # differs_in
                c = _unique_conflict_name(t)
                targets[d] = c
                conflicts.append(d)

        # 2) Llegeix l'origen un cop i escriu a tots els destins pendents.
        if targets:
            parts = {d: t.with_name(t.name + ".part") for d, t in targets.items()}
            for p in parts.values():
                p.parent.mkdir(parents=True, exist_ok=True)
            h = _new_hasher()
            outs = {d: open(p, "wb") for d, p in parts.items()}
            try:
                with open(src, "rb") as fin:   # NOMÉS LECTURA
                    t_last = time.time()
                    while True:
                        self._check_cancel()
                        b = fin.read(CHUNK)
                        if not b:
                            break
                        h.update(b)
                        for fo in outs.values():
                            fo.write(b)
                        now = time.time()
                        dt = max(now - t_last, 1e-6)
                        t_last = now
                        inst = len(b) / dt
                        pg = self.prog
                        pg.xfer_speed = inst if pg.xfer_speed == 0 else pg.xfer_speed * 0.8 + inst * 0.2
                        pg.xfer_bytes += len(b)
                        pg.xfer_time += dt
                        if not need_src_hash_first:
                            self._add_bytes(len(b))
                for fo in outs.values():
                    fo.flush()
                    os.fsync(fo.fileno())
            finally:
                for fo in outs.values():
                    fo.close()
            copy_hash = h.hexdigest()
            if src_hash is not None and copy_hash != src_hash:
                raise IOError("La targeta ha retornat dades diferents en dues lectures")
            src_hash = copy_hash

            # 3) Verifica cada còpia rellegint-la del disc.
            for d, p in parts.items():
                vh = hash_file(p, self.cancel_event, self._add_bytes)
                if vh != src_hash:
                    p.unlink(missing_ok=True)
                    raise IOError(f"Verificació fallida a {d}")
            for d, p in parts.items():
                final = targets[d]
                os.replace(p, final)
                try:
                    os.utime(final, (f.mtime, f.mtime))
                except OSError:
                    pass
                res.dest_names[str(d)] = final.relative_to(d).as_posix()
        else:
            # ho hem saltat tot: compta igualment la feina com a feta
            pass

        # completa el comptador de bytes d'aquest fitxer (per a una barra coherent)
        res.hash = src_hash or ""
        if conflicts:
            res.status = "conflicte"
            res.detail = ("Ja hi havia un fitxer diferent amb el mateix nom; "
                          "s'ha desat amb el sufix _CONFLICTE")
            self.log(f"CONFLICTE {f.rel} (desat amb un altre nom)")
        elif skipped and not targets:
            res.status = "ja_existia"
            res.detail = "Ja hi era i és idèntic"
        else:
            res.status = "copiat"
            if skipped:
                res.detail = "Copiat on faltava; a la resta ja hi era"
        return res

    def _cleanup_parts(self):
        for d in self.dest_dirs:
            if d.exists():
                for p in d.rglob("*.part"):
                    try:
                        p.unlink()
                    except OSError:
                        pass

    # --------------------------------------------------------------- reports
    def summary(self) -> dict:
        c = {"copiat": 0, "ja_existia": 0, "conflicte": 0, "error": 0, "cancel·lat": 0}
        for r in self.results:
            c[r.status] = c.get(r.status, 0) + 1
        c["total"] = len(self.results)
        c["bytes"] = sum(r.size for r in self.results)
        c["ok"] = c["error"] == 0 and c["cancel·lat"] == 0
        return c

    def write_reports(self) -> list[Path]:
        stamp = self.started_at.strftime("%Y%m%d_%H%M%S")
        base = f"{stamp}_{sanitize(self.info.targeta or guess_card_name(self.source))}"
        written = []
        for d in self.dest_dirs:
            if not d.exists():
                continue
            rdir = d / REPORTS_DIR
            rdir.mkdir(exist_ok=True)
            csv_p = rdir / f"{base}.csv"
            mhl_p = rdir / f"{base}.mhl"
            html_p = rdir / f"{base}.html"
            self._write_csv(csv_p, d)
            self._write_mhl(mhl_p, d)
            self._write_html(html_p, d)
            # registre intern (per saber què s'ha bolcat)
            mdir = d / META_DIR
            mdir.mkdir(exist_ok=True)
            (mdir / f"{base}.json").write_text(json.dumps({
                "app": APP_NAME, "version": APP_VERSION,
                "info": asdict(self.info), "source": str(self.source),
                "started": self.started_at.isoformat(),
                "finished": self.finished_at.isoformat() if self.finished_at else None,
                "summary": self.summary(),
                "files": [asdict(r) for r in self.results],
            }, ensure_ascii=False, indent=1), encoding="utf-8")
            written.append(html_p)
        return written

    def _write_csv(self, path: Path, d: Path):
        with open(path, "w", newline="", encoding="utf-8-sig") as fp:
            w = csv.writer(fp, delimiter=";")
            w.writerow(["fitxer", "nom_al_desti", "mida_bytes", HASH_NAME, "estat", "detall"])
            for r in self.results:
                w.writerow([r.rel, r.dest_names.get(str(d), ""), r.size, r.hash, r.status, r.detail])

    def _write_mhl(self, path: Path, d: Path):
        """MHL (format clàssic v1.1), compatible amb la majoria d'eines de postproducció."""
        utc = _dt.timezone.utc
        now = _dt.datetime.now(utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        start_utc = self.started_at.astimezone(utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<hashlist version="1.1">',
                 "  <creatorinfo>",
                 f"    <name>{xml_escape(self.info.operador or '')}</name>",
                 f"    <username>{xml_escape(os.environ.get('USER') or os.environ.get('USERNAME') or '')}</username>",
                 f"    <hostname>{xml_escape(socket.gethostname())}</hostname>",
                 f"    <tool>{APP_NAME} {APP_VERSION}</tool>",
                 f"    <startdate>{start_utc}</startdate>",
                 f"    <finishdate>{now}</finishdate>",
                 "  </creatorinfo>"]
        tag = "xxhash64be" if HASH_NAME == "xxhash64" else "md5"
        for r in self.results:
            if not r.hash or r.status in ("error", "cancel·lat"):
                continue
            name = r.dest_names.get(str(d), r.rel)
            lines += ["  <hash>",
                      f"    <file>{xml_escape(name)}</file>",
                      f"    <size>{r.size}</size>",
                      f"    <{tag}>{r.hash}</{tag}>",
                      f"    <hashdate>{now}</hashdate>",
                      "  </hash>"]
        lines.append("</hashlist>")
        path.write_text("\n".join(lines), encoding="utf-8")

    def _write_html(self, path: Path, d: Path):
        s = self.summary()
        i = self.info
        ok = s["ok"] and s["conflicte"] == 0
        verdict = ("CÒPIA CORRECTA I VERIFICADA" if ok else
                   "CÒPIA AMB INCIDÈNCIES — REVISA-HO" if s["error"] or s["conflicte"] else
                   "CÒPIA INCOMPLETA")
        labels = {"copiat": "Copiat", "ja_existia": "Ja hi era", "conflicte": "Conflicte",
                  "error": "Error", "cancel·lat": "Cancel·lat"}
        rows = "\n".join(
            f"<tr class='{html.escape(r.status)}'><td>{html.escape(r.dest_names.get(str(d), r.rel))}</td>"
            f"<td class='n'>{human_size(r.size)}</td><td class='mono'>{r.hash}</td>"
            f"<td>{labels.get(r.status, r.status)}</td><td>{html.escape(r.detail)}</td></tr>"
            for r in self.results)
        dur = (self.finished_at - self.started_at).total_seconds() if self.finished_at else 0
        meta = [("Client", i.client), ("Projecte", i.projecte), ("Data", i.data), ("Dia", i.dia),
                ("Càmera", i.camera), ("Targeta", i.targeta), ("Operador/a", i.operador),
                ("Origen", str(self.source)), ("Destí", str(d)),
                ("Ordinador", f"{socket.gethostname()} ({platform.system()})"),
                ("Inici", f"{self.started_at:%d/%m/%Y %H:%M:%S}"), ("Durada", human_time(dur)),
                ("Verificació", f"{HASH_NAME} (lectura de l'origen + relectura de cada còpia)"),
                ("Notes", i.notes)]
        meta_html = "".join(f"<tr><th>{k}</th><td>{html.escape(v or '—')}</td></tr>" for k, v in meta)
        doc = f"""<!DOCTYPE html><html lang="ca"><head><meta charset="utf-8">
<title>Informe de còpia — {html.escape(i.targeta)}</title>
<style>
body{{font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;margin:32px;color:#111}}
h1{{font-size:20px;margin:0 0 4px}} .sub{{color:#666;margin-bottom:20px}}
.v{{display:inline-block;padding:8px 14px;border-radius:6px;font-weight:700;color:#fff;
background:{'#1f8a4c' if ok else '#d7261e'}}}
table{{border-collapse:collapse;width:100%;margin-top:16px;font-size:12px}}
th,td{{text-align:left;padding:5px 8px;border-bottom:1px solid #e5e5e5;vertical-align:top}}
.meta th{{width:140px;color:#666;font-weight:500}} .n{{text-align:right;white-space:nowrap}}
.mono{{font-family:Menlo,Consolas,monospace}} tr.error td,tr.conflicte td{{background:#fdecea}}
.cards{{display:flex;gap:12px;margin-top:16px}} .card{{border:1px solid #e5e5e5;border-radius:8px;padding:10px 14px}}
.card b{{display:block;font-size:20px}}
@media print{{body{{margin:12mm}}}}
</style></head><body>
<h1>Informe de còpia de seguretat</h1>
<div class="sub">{APP_NAME} {APP_VERSION} · Desfilming Films</div>
<div class="v">{verdict}</div>
<div class="cards">
<div class="card"><b>{s['total']}</b>fitxers</div>
<div class="card"><b>{human_size(s['bytes'])}</b>en total</div>
<div class="card"><b>{s['copiat']}</b>copiats</div>
<div class="card"><b>{s['ja_existia']}</b>ja hi eren</div>
<div class="card"><b>{s['conflicte']}</b>conflictes</div>
<div class="card"><b>{s['error']}</b>errors</div>
</div>
<table class="meta">{meta_html}</table>
<table><tr><th>Fitxer</th><th class="n">Mida</th><th>{HASH_NAME}</th><th>Estat</th><th>Detall</th></tr>
{rows}</table>
</body></html>"""
        path.write_text(doc, encoding="utf-8")


# --------------------------------------------------------------------------- #
# "Què falta": compara la targeta amb el destí sense copiar res
# --------------------------------------------------------------------------- #
def check_missing(source: Path, dest_dirs: list[Path]) -> dict:
    files = scan_source(source)
    entries = plan(files, [Path(d) for d in dest_dirs])
    out = {"total": len(files), "bytes": sum(f.size for f in files), "per_dest": {}}
    for d in dest_dirs:
        d = Path(d)
        miss = [e.file for e in entries if d in e.missing_in]
        diff = [e.file for e in entries if d in e.differs_in]
        out["per_dest"][str(d)] = {
            "falten": len(miss), "falten_bytes": sum(f.size for f in miss),
            "diferents": len(diff), "hi_son": len(files) - len(miss) - len(diff),
        }
    return out


# --------------------------------------------------------------------------- #
# Detecció de targetes, discos, càmera i data
# --------------------------------------------------------------------------- #
CARD_MARKERS = ["DCIM", "PRIVATE", "M4ROOT", "XDROOT", "CONTENTS", "CLIPS001", "AVCHD", "MISC"]
MEDIA_EXT = {".mp4", ".mov", ".mxf", ".braw", ".r3d", ".crm", ".avi", ".mts", ".m2ts", ".insv",
             ".jpg", ".jpeg", ".arw", ".cr2", ".cr3", ".nef", ".dng", ".raf", ".heic", ".wav"}
PHOTO_EXT = {".jpg", ".jpeg", ".arw", ".cr2", ".cr3", ".nef", ".dng", ".raf", ".heic"}


def _is_card(root: Path) -> bool:
    try:
        names = {p.name.upper() for p in root.iterdir()}
    except OSError:
        return False
    return any(m in names for m in CARD_MARKERS)


def list_volumes() -> list[dict]:
    """Volums connectats: {path, name, kind: card|drive|network, free, total}."""
    out = []
    if platform.system() == "Darwin":
        base = Path("/Volumes")
        try:
            vols = sorted(base.iterdir())
        except OSError:
            vols = []
        for v in vols:
            try:
                if os.path.realpath(v) == "/" or not v.is_dir():
                    continue
            except OSError:
                continue
            kind = "card" if _is_card(v) else "drive"
            if kind == "drive" and _is_network_mac(v):
                kind = "network"
            out.append(_vol_dict(v, v.name, kind))
    elif platform.system() == "Windows":
        import ctypes
        k32 = ctypes.windll.kernel32
        mask = k32.GetLogicalDrives()
        sysdrive = os.environ.get("SystemDrive", "C:").upper()
        for i in range(26):
            if not mask & (1 << i):
                continue
            letter = f"{chr(65 + i)}:"
            if letter == sysdrive:
                continue
            root = letter + "\\"
            dtype = k32.GetDriveTypeW(root)
            if dtype not in (2, 3, 4):
                continue
            buf = ctypes.create_unicode_buffer(261)
            ok = k32.GetVolumeInformationW(root, buf, 261, None, None, None, None, 0)
            if not ok:
                continue
            label = buf.value or letter
            p = Path(root)
            kind = "network" if dtype == 4 else ("card" if _is_card(p) else "drive")
            out.append(_vol_dict(p, f"{label} ({letter})", kind))
    return out


def _is_network_mac(v: Path) -> bool:
    try:
        import subprocess
        r = subprocess.run(["/sbin/mount"], capture_output=True, text=True, timeout=2)
        for line in r.stdout.splitlines():
            if f" on {v} (" in line:
                return any(t in line for t in ("smbfs", "afpfs", "nfs", "webdav"))
    except Exception:
        pass
    return False


def _vol_dict(p: Path, name: str, kind: str) -> dict:
    try:
        u = shutil.disk_usage(p)
        free, total = u.free, u.total
    except OSError:
        free = total = None
    return {"path": str(p), "name": name, "kind": kind, "free": free, "total": total}


def volume_of(path: Path) -> Optional[str]:
    """Retorna l'arrel del volum que conté la ruta (/Volumes/X o la lletra d'unitat)."""
    p = Path(path)
    if platform.system() == "Windows":
        return p.drive + "\\" if p.drive else None
    parts = p.parts
    if len(parts) >= 3 and parts[1] == "Volumes":
        return str(Path(*parts[:3]))
    return "/"


_SONY_MODEL = re.compile(r'modelName="([^"]+)"')


def detect_camera(card: Path) -> str:
    card = Path(card)
    xml_dirs = ["PRIVATE/M4ROOT/CLIP", "M4ROOT/CLIP", "XDROOT/Clip", "PRIVATE/XDROOT/Clip"]
    for d in xml_dirs:
        p = card / d
        if p.is_dir():
            for x in sorted(p.glob("*.XML"))[:3] + sorted(p.glob("*.xml"))[:3]:
                try:
                    m = _SONY_MODEL.search(x.read_text(errors="ignore")[:20000])
                except OSError:
                    continue
                if m:
                    model = m.group(1)
                    for pre in ("ILME-", "ILCE-", "PXW-", "DSC-", "ZV-"):
                        if model.startswith(pre):
                            return model[len(pre):] if pre in ("ILME-", "PXW-") else model
                    return model
            return "Sony"
    dcim = card / "DCIM"
    if dcim.is_dir():
        try:
            subs = [x.name.upper() for x in dcim.iterdir()]
        except OSError:
            subs = []
        if any("GOPRO" in x for x in subs):
            return "GoPro"
        if any("CANON" in x or x.endswith("EOS") for x in subs):
            return "Canon"
        if any("MEDIA" in x or "DJI" in x for x in subs):
            return "DJI"
        if any("MSDCF" in x for x in subs):
            return "Sony"
        if any("NIKON" in x or "NCZ" in x for x in subs):
            return "Nikon"
        if any("_PANA" in x for x in subs):
            return "Panasonic"
        if any("_FUJI" in x for x in subs):
            return "Fujifilm"
    if (card / "CONTENTS" / "CLIPS001").is_dir():
        return "Canon Cinema"
    try:
        for p in card.rglob("*.braw"):
            return "Blackmagic"
    except OSError:
        pass
    return ""


def card_summary(card: Path) -> dict:
    files = scan_source(card)
    dates: dict = {}
    clips = photos = 0
    for f in files:
        ext = os.path.splitext(f.rel)[1].lower()
        if ext in MEDIA_EXT:
            d = _dt.date.fromtimestamp(f.mtime).isoformat()
            dates[d] = dates.get(d, 0) + 1
            if ext in PHOTO_EXT:
                photos += 1
            elif ext != ".wav":
                clips += 1
    days = sorted(dates)
    main_date = max(dates, key=dates.get) if dates else _dt.date.today().isoformat()
    return {
        "path": str(card), "name": Path(card).name or str(card),
        "files": len(files), "bytes": sum(f.size for f in files),
        "clips": clips, "photos": photos,
        "camera": detect_camera(card), "date": main_date,
        "first_date": days[0] if days else main_date, "last_date": days[-1] if days else main_date,
        "multi_day": len(days) > 1,
        "fingerprint": f"{Path(card).name}|{len(files)}|{sum(f.size for f in files)}",
    }


def tree_preview(dest_root: Path, subpath: str) -> list[dict]:
    """Per a cada nivell de carpeta: nom, profunditat i si ja existeix."""
    out = []
    cur = Path(dest_root)
    for i, part in enumerate(subpath.split("/")):
        cur = cur / part
        out.append({"name": part, "depth": i, "exists": cur.is_dir()})
    return out
