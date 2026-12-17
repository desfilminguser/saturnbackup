import os, sys, stat, threading, shutil
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "app"))
import core
from pathlib import Path
T = Path(__import__("tempfile").gettempdir()) / "dbtest"; shutil.rmtree(T, ignore_errors=True)
card = T/"A001"; (card/"PRIVATE/M4ROOT/CLIP").mkdir(parents=True)
for i in range(5):
    (card/f"PRIVATE/M4ROOT/CLIP/C000{i}.MP4").write_bytes(os.urandom(3_000_000 + i))
(card/".DS_Store").write_bytes(b"x"); (card/"._C0001.MP4").write_bytes(b"x")
# make card read-only to prove we never write
for p in card.rglob("*"):
    os.chmod(p, 0o555 if p.is_dir() else 0o444)
os.chmod(card, 0o555)
d1, d2 = T/"DISC1", T/"DISC2"; d1.mkdir(); d2.mkdir()
info = core.JobInfo(client="Kevabrö", projecte="DMD", data="2026-12-17", dia="DIA01", camera="A", targeta="A001", operador="Dimas")
logs=[]
j = core.OffloadJob(card, [d1, d2], info, log=logs.append)
r = j.run(); print("1a:", j.summary())
assert j.summary()["copiat"] == 5 and len(r) == 5
p = d1/"DMD/01_BRUTS/2026-12-17_DIA01/A/A001/PRIVATE/M4ROOT/CLIP/C0003.MP4"
assert p.read_bytes() == (card/"PRIVATE/M4ROOT/CLIP/C0003.MP4").read_bytes()
assert not list(d1.rglob("._*")) and not list(d1.rglob(".DS_Store"))
# 2a: re-run -> ja_existia
j = core.OffloadJob(card, [d1, d2], info); j.run(); print("2a:", j.summary()); assert j.summary()["ja_existia"] == 5
# 3a: delete one in d2, corrupt one in d1 (same size) -> copy missing, conflict corrupted
dd2 = d2/"DMD/01_BRUTS/2026-12-17_DIA01/A/A001/PRIVATE/M4ROOT/CLIP"
(dd2/"C0001.MP4").unlink()
b = bytearray(p.read_bytes()); b[100]^=1; p.write_bytes(b)
print(core.check_missing(card, j.dest_dirs))
j = core.OffloadJob(card, [d1, d2], info); j.run(); s=j.summary(); print("3a:", s)
assert s["conflicte"] == 1 and s["copiat"] == 1 and s["ja_existia"] == 3
assert (p.parent/"C0003_CONFLICTE_1.MP4").exists()
# 4a: cancel
d3 = T/"DISC3"; d3.mkdir()
j = core.OffloadJob(card, [d3], info)
orig = j._add_bytes
def slow(n):
    orig(n)
    if j.prog.done_bytes > 4_000_000: j.cancel()
j._add_bytes = slow
j.run(); s=j.summary(); print("4a:", s); assert s["cancel·lat"] > 0 and not list(d3.rglob("*.part"))
# preflight: dest inside source / missing
try:
    core.OffloadJob(card, [T/"nope"], info).run(); assert False
except ValueError as e: print("preflight ok:", e)
print("reports:", sorted(x.name for x in (d1/"DMD/01_BRUTS/2026-12-17_DIA01/A/A001/_INFORMES").iterdir())[:3])
print(open(sorted((d1/"DMD/01_BRUTS/2026-12-17_DIA01/A/A001/_INFORMES").glob("*.mhl"))[0]).read()[:600])
print("TOT OK")
