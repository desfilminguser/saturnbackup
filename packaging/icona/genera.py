"""Regenera icon.png i menubar.png.  Ús:  python3 genera.py [variant]   (1, 2 o 3)"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
import glass
from glass import B, pil
V = {"1": ['#3DDC97', '#FFC247', '#FF5E7E'], "2": ['#FFC93C', '#FF6B35', '#FF2D87'], "3": ['#2EE6D6', '#8B7CFF', '#FF5CA8']}
glass.GRAD = V.get(sys.argv[1] if len(sys.argv) > 1 else "1")
app = os.path.join(os.path.dirname(__file__), "..", "..", "app")
pil(B(1024)).save(os.path.join(app, "icon.png"))
pil(B(72, mono=(0, 0, 0, 1))).save(os.path.join(app, "menubar.png"))
print("Fet")
