import os, sys, shutil, time, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import sync as S

T = Path(tempfile.gettempdir()) / "synctest"; shutil.rmtree(T, ignore_errors=True)
src, dst = T / "DISC_DMD", T / "NAS_DMD"
def w(p, data, mtime=None):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
    if mtime: os.utime(p, (mtime, mtime))
now = time.time()
# iguals
for i in range(3):
    d = os.urandom(50_000); w(src/f"BRUTS/DIA01/C000{i}.MP4", d, now-9000); w(dst/f"BRUTS/DIA01/C000{i}.MP4", d, now-9000)
# només a l'origen
w(src/"BRUTS/DIA02/C0100.MP4", os.urandom(80_000), now-5000)
w(src/"BRUTS/DIA02/C0101.MP4", os.urandom(80_000), now-5000)
# projecte premiere: origen més recent
w(dst/"PROJECTE/DMD.prproj", b"vella"*100, now-7200); w(src/"PROJECTE/DMD.prproj", b"nova versio"*100, now-60)
# guió: destí més recent
w(src/"DOCS/guio.docx", b"a"*300, now-7200); w(dst/"DOCS/guio.docx", b"b"*350, now-30)
# mateixa mida, data diferent, mateix contingut (ha de sortir igual)
d = os.urandom(1000); w(src/"MUSICA/tema.wav", d, now-100); w(dst/"MUSICA/tema.wav", d, now-90000)
# mateixa mida, data diferent, contingut diferent
w(src/"GRAFISME/logo.png", b"x"*500, now-50); w(dst/"GRAFISME/logo.png", b"y"*500, now-90000)
# només al destí
w(dst/"EXPORTS/teaser_v1.mp4", os.urandom(20_000), now-3000)
# brossa
w(src/".DS_Store", b"z"); w(src/"BRUTS/._C0000.MP4", b"z")

c = S.Comparison(src, dst); c.run(); assert not c.error, c.error
st = {e.rel: (e.status, e.newer, e.default_action()) for e in c.entries}
for k, v in st.items(): print(k, v)
assert st["BRUTS/DIA02/C0100.MP4"][0] == "nou"
assert st["PROJECTE/DMD.prproj"] == ("diferent", "origen", "origen")
assert st["DOCS/guio.docx"] == ("diferent", "desti", "desti")
assert "MUSICA/tema.wav" not in st
assert st["GRAFISME/logo.png"][0] == "diferent"
assert st["EXPORTS/teaser_v1.mp4"][0] == "nomes_desti"
assert not any(".DS_Store" in k or "._" in k for k in st)
print(c.summary())
tree = c.tree(); assert tree["children"][0]["dir"]

# Execució: excloc C0101 (omet), porto el teaser a l'origen
acts = {e.rel: e.default_action() for e in c.entries}
acts["BRUTS/DIA02/C0101.MP4"] = "omet"
acts["EXPORTS/teaser_v1.mp4"] = "porta"
j = S.SyncJob(src, dst, c.entries, acts, log=print); j.run()
s = j.summary(); print(s)
assert s["error"] == 0 and s["fet"] == 5
assert (dst/"PROJECTE/DMD.prproj").read_bytes() == (src/"PROJECTE/DMD.prproj").read_bytes()
assert (src/"DOCS/guio.docx").read_bytes() == b"b"*350
vers = list((dst/S.VERSIONS_DIR).rglob("DMD.prproj")); assert vers and vers[0].read_bytes() == b"vella"*100
assert list((src/S.VERSIONS_DIR).rglob("guio.docx"))
assert (src/"EXPORTS/teaser_v1.mp4").exists()
assert not s["identical"] and s["remaining"]["nou"] == 1    # el que hem omès
# 2a passada: copiem el que falta -> idèntiques
c2 = S.Comparison(src, dst); c2.run()
assert len(c2.entries) == 1
j2 = S.SyncJob(src, dst, c2.entries, {e.rel: e.default_action() for e in c2.entries}); j2.run()
assert j2.summary()["identical"], j2.after
assert not list(dst.rglob("*.part"))
print("informe:", j2.report)
print("SYNC OK")
