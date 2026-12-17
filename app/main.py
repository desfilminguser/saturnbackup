"""Desfilming Backup — punt d'entrada (Mac i Windows)."""
import json
import os
import platform
import sys

import webview

import core
from api import Api


def resource(rel: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def main():
    api = Api()
    is_mac = platform.system() == "Darwin"
    window = webview.create_window(
        core.APP_NAME, url=resource(os.path.join("ui", "index.html")), js_api=api,
        width=560, height=720, min_size=(480, 560),
        vibrancy=is_mac, transparent=is_mac,
        background_color="#1E1E20" if not is_mac else "#FFFFFF",
        text_select=False,
    )
    api._window = window

    def on_closing():
        if api.is_busy():
            ok = window.create_confirmation_dialog(
                "Hi ha una còpia en marxa",
                "Si tanques ara, la còpia s'aturarà i la targeta no quedarà copiada sencera. Vols sortir igualment?")
            if not ok:
                return False
            api.cancel()
        return True

    window.events.closing += on_closing

    def on_loaded():
        # Arrossegar una carpeta a la finestra: pywebview dona la ruta completa.
        try:
            from webview.dom import DOMEventHandler

            def on_drop(e):
                files = (e.get("dataTransfer") or {}).get("files") or []
                for f in files:
                    p = f.get("pywebviewFullPath")
                    if p and os.path.isdir(p):
                        window.evaluate_js(f"window.__dropPath({json.dumps(p)})")
                        break

            window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
        except Exception:
            pass

    window.events.loaded += on_loaded
    webview.start(debug=False, private_mode=False)


if __name__ == "__main__":
    main()
