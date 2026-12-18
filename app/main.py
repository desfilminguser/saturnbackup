"""Desfilming Backup — punt d'entrada (Mac i Windows).

Al Mac, per defecte l'app viu a la barra de menús: una icona a dalt i un panell que s'obre
just a sota. A Preferències es pot canviar a mode finestra. A Windows és una finestra normal.
"""
import json
import os
import platform
import sys

import webview

import core
from api import Api

import logging
import traceback

IS_MAC = platform.system() == "Darwin"
IS_WIN = platform.system() == "Windows"
PANEL_W, PANEL_H = 520, 700


def _setup_log():
    """Registre a ~/Library/Logs (Mac) o %APPDATA% (Windows), per poder diagnosticar problemes."""
    try:
        if platform.system() == "Darwin":
            d = os.path.expanduser("~/Library/Logs")
        elif platform.system() == "Windows":
            d = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Desfilming Backup")
        else:
            d = os.path.expanduser("~/.config/desfilming-backup")
        os.makedirs(d, exist_ok=True)
        logging.basicConfig(filename=os.path.join(d, "Desfilming Backup.log"), level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(message)s")
        logging.getLogger().addHandler(logging.StreamHandler(sys.stderr))
        sys.excepthook = lambda t, v, tb: logging.error("".join(traceback.format_exception(t, v, tb)))
    except Exception:
        pass


log = logging.getLogger("desfilming")


def _js_async(window, code):
    import threading

    def run():
        try:
            window.evaluate_js(code)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()


def resource(rel: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


# --------------------------------------------------------------------------- #
# Barra de menús (només Mac)
# --------------------------------------------------------------------------- #
class MenuBarShell:
    """Icona a la barra de menús + panell (la finestra de pywebview, sense marc) a sota."""

    def __init__(self, window, api):
        self.window = window
        self.api = api
        self.item = None
        self.target = None
        self.visible = False
        self._hidden_at = 0.0
        self._shown_at = 0.0

    # Tot el que toca AppKit s'ha de fer al fil principal.
    def _main(self, fn, *a):
        from PyObjCTools import AppHelper
        AppHelper.callAfter(fn, *a)

    def _nswindow(self):
        try:
            if self.window.native is not None:
                return self.window.native
        except Exception:
            pass
        from AppKit import NSApplication
        for w in NSApplication.sharedApplication().windows():
            try:
                if str(w.title()) == core.APP_NAME:
                    return w
            except Exception:
                continue
        return None

    def install(self):
        self._main(self._safe_install)

    def _safe_install(self):
        try:
            self._install()
            log.info("Icona de la barra de menús instal·lada")
        except Exception:
            log.error("Error instal·lant la icona de la barra de menús:\n%s", traceback.format_exc())

    def _install(self):
        import objc
        from AppKit import (NSApp, NSStatusBar, NSVariableStatusItemLength, NSImage, NSMenu,
                            NSMenuItem, NSNotificationCenter)
        from Foundation import NSObject

        shell = self

        class _Target(NSObject):
            def clicked_(self, sender):
                try:
                    ev = NSApp.currentEvent()
                    right = ev is not None and (ev.type() == 4 or (ev.modifierFlags() & (1 << 18)))
                    shell._on_click(right, "acció")
                except Exception:
                    log.error("Error en clicar la icona:\n%s", traceback.format_exc())

            def openPanel_(self, sender):
                shell._show()

            def quit_(self, sender):
                shell.api.quit()

            def resigned_(self, note):
                import time
                # just després d'obrir-se, el panell pot perdre el focus un instant: no l'amaguem
                if time.time() - shell._shown_at < 0.6:
                    return
                if not shell.api._dialog_open:
                    shell._hide()

        NSApp.setActivationPolicy_(1)     # accessori: sense icona al Dock
        self.target = _Target.alloc().init()
        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        btn = self.item.button()
        img = NSImage.alloc().initWithContentsOfFile_(resource("menubar.png"))
        if img is not None:
            img.setSize_((18, 18))
            img.setTemplate_(True)        # s'adapta sol a la barra clara o fosca
            btn.setImage_(img)
        else:
            btn.setTitle_("DB")
        btn.setImagePosition_(2)          # imatge a l'esquerra del text (percentatge)
        btn.setTarget_(self.target)
        btn.setAction_("clicked:")
        btn.sendActionOn_((1 << 2) | (1 << 4))   # clic esquerre i dret

        # A macOS 26 l'acció del botó no sempre arriba. Per assegurar-ho, també escoltem
        # directament els clics que rep la icona.
        from AppKit import NSEvent

        def monitor(ev):
            try:
                if ev.window() is not None and ev.window() == btn.window():
                    right = ev.type() in (3, 4) or bool(ev.modifierFlags() & (1 << 18))
                    shell._on_click(right, "monitor")
            except Exception:
                log.error("Error al monitor de clics:\n%s", traceback.format_exc())
            return ev
        # clic avall (esquerre i dret): és el primer que arriba i no el "menja" el botó
        self._monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_((1 << 1) | (1 << 3), monitor)

        self.menu = NSMenu.alloc().init()
        for title, sel, key in (("Obre Desfilming Backup", "openPanel:", ""), (None, None, None),
                                ("Surt", "quit:", "q")):
            if title is None:
                self.menu.addItem_(NSMenuItem.separatorItem())
                continue
            mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, sel, key)
            mi.setTarget_(self.target)
            self.menu.addItem_(mi)

        w = self._nswindow()
        if w is not None:
            try:
                w.setCollectionBehavior_((1 << 0) | (1 << 8))   # a tots els escriptoris
                w.setHasShadow_(True)
                cv = w.contentView()
                for v in [cv] + list(cv.subviews()):
                    v.setWantsLayer_(True)
                    v.layer().setCornerRadius_(14.0)
                    v.layer().setMasksToBounds_(True)
                w.invalidateShadow()
            except Exception:
                pass
            NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
                self.target, "resigned:", "NSWindowDidResignKeyNotification", w)

        # En obrir l'app, el panell es mostra perquè es vegi que s'ha engegat
        # (a la barra de menús, la icona pot quedar amagada darrere la càmera dels MacBook).
        from PyObjCTools import AppHelper
        AppHelper.callLater(0.8, self._show)

    def _on_click(self, right, source):
        import time
        now = time.time()
        if now - getattr(self, "_last_click", 0) < 0.4:     # el mateix clic pot arribar per dues vies
            return
        self._last_click = now
        log.info("Clic %s a la icona (%s)", "dret" if right else "esquerre", source)
        if right:
            self._show_menu()
        else:
            self._toggle()

    def _show_menu(self):
        self.item.popUpStatusItemMenu_(self.menu)

    def _toggle(self):
        import time
        # Si el panell s'acaba d'amagar perquè has clicat la icona (ha perdut el focus),
        # aquest mateix clic no l'ha de tornar a obrir.
        if not self.visible and time.time() - self._hidden_at < 0.35:
            return
        self._hide() if self.visible else self._show()

    def _show(self):
        import time
        try:
            from AppKit import NSApplication, NSScreen, NSEvent
            app = NSApplication.sharedApplication()
            w = self._nswindow()
            if w is None or self.item is None:
                log.error("No es troba la finestra del panell (w=%s, item=%s)", w, self.item)
                return
            wf = w.frame()
            # Pantalla on hi ha el ratolí (la de la barra de menús que s'ha clicat)
            mouse = NSEvent.mouseLocation()
            scr = None
            for sc in NSScreen.screens():
                f = sc.frame()
                if f.origin.x <= mouse.x <= f.origin.x + f.size.width and f.origin.y <= mouse.y <= f.origin.y + f.size.height:
                    scr = sc
                    break
            scr = scr or NSScreen.mainScreen()
            vf = scr.visibleFrame()
            # horitzontal: centrat sota la icona (o sota el ratolí); vertical: just sota la barra de menús
            ax = mouse.x
            try:
                bf = self.item.button().window().frame()
                if vf.origin.x <= bf.origin.x <= vf.origin.x + vf.size.width:
                    ax = bf.origin.x + bf.size.width / 2
            except Exception:
                pass
            x = ax - wf.size.width / 2
            x = max(vf.origin.x + 8, min(x, vf.origin.x + vf.size.width - wf.size.width - 8))
            y = vf.origin.y + vf.size.height - wf.size.height - 6
            w.setFrameOrigin_((x, y))
            self._shown_at = time.time()
            try:
                app.activate()                       # macOS 14 o posterior
            except Exception:
                app.activateIgnoringOtherApps_(True)
            w.makeKeyAndOrderFront_(None)
            w.orderFrontRegardless()
            self.visible = True
            log.info("Panell obert a (%.0f, %.0f), mida %.0fx%.0f; pantalla visible %s; ratolí %s",
                     x, y, wf.size.width, wf.size.height,
                     (vf.origin.x, vf.origin.y, vf.size.width, vf.size.height), (mouse.x, mouse.y))
        except Exception:
            log.error("Error en obrir el panell:\n%s", traceback.format_exc())
            return
        # IMPORTANT: evaluate_js espera la resposta del fil principal. Si es crida des del
        # fil principal (com aquí), el bloqueja per sempre. Per això va en un fil a part.
        _js_async(self.window, "window.__panelShown && window.__panelShown()")

    def _hide(self):
        w = self._nswindow()
        if w is not None:
            w.orderOut_(None)
        if self.visible:
            import time
            self._hidden_at = time.time()
        self.visible = False

    # API pública (es pot cridar des de qualsevol fil)
    def show(self):
        self._main(self._show)

    def hide(self):
        self._main(self._hide)

    def set_title(self, text):
        def f():
            if self.item is not None:
                self.item.button().setTitle_((" " + text) if text else "")
        self._main(f)



# --------------------------------------------------------------------------- #
# Safata del sistema (només Windows)
# --------------------------------------------------------------------------- #
class TrayShell:
    """Icona a la safata del sistema (al costat del rellotge) + panell just a sobre.

    La icona va amb pystray en un fil propi; el panell és la finestra de pywebview sense marc.
    Mentre copia, la icona mostra un anell de progrés i el percentatge apareix al rètol.
    """

    def __init__(self, window, api):
        self.window = window
        self.api = api
        self.icon = None
        self.visible = False
        self._hidden_at = 0.0
        self._base = None
        self._last_pct = None

    # ---------------------------------------------------------------- icona
    def _image(self, pct=None):
        from PIL import Image, ImageDraw
        if self._base is None:
            self._base = Image.open(resource("icon.png")).convert("RGBA").resize((64, 64), Image.LANCZOS)
        if pct is None:
            return self._base
        im = self._base.copy()
        d = ImageDraw.Draw(im)
        # anell de progrés al voltant de la icona
        d.ellipse([2, 2, 61, 61], outline=(255, 255, 255, 110), width=7)
        d.arc([2, 2, 61, 61], start=-90, end=-90 + 360 * pct / 100, fill=(255, 255, 255, 255), width=7)
        return im

    def install(self):
        import threading
        import pystray

        def default_action(icon, item):
            self._toggle()

        menu = pystray.Menu(
            pystray.MenuItem("Obre Desfilming Backup", default_action, default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Surt", lambda icon, item: self.api.quit()),
        )
        self.icon = pystray.Icon("DesfilmingBackup", self._image(), core.APP_NAME, menu)
        threading.Thread(target=self.icon.run, daemon=True).start()
        self._setup_form()
        # En obrir l'app, el panell es mostra perquè es vegi que s'ha engegat
        threading.Timer(1.0, self._show).start()

    def _form(self):
        try:
            return self.window.native
        except Exception:
            return None

    def _ui(self, fn):
        """Executa fn al fil de la interfície de Windows Forms."""
        f = self._form()
        if f is None:
            return
        try:
            from System import Action
            if f.InvokeRequired:
                f.Invoke(Action(fn))
            else:
                fn()
        except Exception:
            pass

    def _setup_form(self):
        def setup():
            f = self._form()
            f.ShowInTaskbar = False
            f.Deactivate += lambda s, e: (None if self.api._dialog_open else self._hide())
            # cantonades arrodonides de Windows 11 (a Windows 10 no fa res)
            try:
                import ctypes
                hwnd = f.Handle.ToInt64()
                pref = ctypes.c_int(2)   # DWMWCP_ROUND
                ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 33,
                                                           ctypes.byref(pref), ctypes.sizeof(pref))
            except Exception:
                pass
        self._ui(setup)

    # ---------------------------------------------------------------- panell
    def _toggle(self):
        import time
        if not self.visible and time.time() - self._hidden_at < 0.35:
            return
        self._hide() if self.visible else self._show()

    def _show(self):
        def place():
            from System.Windows.Forms import Screen, Cursor
            from System.Drawing import Point
            f = self._form()
            wa = Screen.FromPoint(Cursor.Position).WorkingArea
            # a baix a la dreta, a sobre de la barra de tasques (o allà on sigui la safata)
            x = wa.Right - f.Width - 12
            y = wa.Bottom - f.Height - 12
            if Cursor.Position.Y < wa.Top + 80:          # barra de tasques a dalt
                y = wa.Top + 12
            if Cursor.Position.X < wa.Left + 80:         # barra de tasques a l'esquerra
                x = wa.Left + 12
            f.Location = Point(x, y)
        self._ui(place)
        self.window.show()
        self._ui(lambda: (self._form().Activate(), setattr(self._form(), "TopMost", True)))
        self.visible = True
        # IMPORTANT: evaluate_js espera la resposta del fil principal. Si es crida des del
        # fil principal (com aquí), el bloqueja per sempre. Per això va en un fil a part.
        _js_async(self.window, "window.__panelShown && window.__panelShown()")

    def _hide(self):
        import time
        self.window.hide()
        if self.visible:
            self._hidden_at = time.time()
        self.visible = False

    # ---------------------------------------------------------------- API pública
    def show(self):
        self._show()

    def hide(self):
        self._hide()

    def set_title(self, text):
        if not self.icon:
            return
        pct = None
        if text and text.endswith("%"):
            try:
                pct = int(text[:-1])
            except ValueError:
                pct = None
        if pct == self._last_pct:
            return
        self._last_pct = pct
        self.icon.icon = self._image(pct)
        self.icon.title = f"{core.APP_NAME} · {text}" if text else core.APP_NAME

    def notify(self, title, message):
        try:
            self.icon.notify(message, title)
        except Exception:
            pass

    def stop(self):
        try:
            self.icon.stop()
        except Exception:
            pass

# --------------------------------------------------------------------------- #
def main():
    _setup_log()
    log.info("Inici de %s %s (%s)", core.APP_NAME, core.APP_VERSION, platform.platform())
    api = Api()
    # "menubar" vol dir barra de menús al Mac i safata del sistema a Windows
    menubar = (IS_MAC or IS_WIN) and api._cfg.get("mode", "menubar") == "menubar"

    if menubar and IS_WIN:
        window = webview.create_window(
            core.APP_NAME, url=resource(os.path.join("ui", "index.html")), js_api=api,
            width=PANEL_W, height=PANEL_H, resizable=False, frameless=True, easy_drag=False,
            on_top=True, hidden=True, background_color="#1E1E20", text_select=False,
        )
    elif menubar:
        window = webview.create_window(
            core.APP_NAME, url=resource(os.path.join("ui", "index.html")), js_api=api,
            width=PANEL_W, height=PANEL_H, resizable=False, frameless=True, easy_drag=False,
            on_top=True, hidden=True, vibrancy=True, transparent=True,
            background_color="#FFFFFF", text_select=False,
        )
    else:
        window = webview.create_window(
            core.APP_NAME, url=resource(os.path.join("ui", "index.html")), js_api=api,
            width=560, height=760, min_size=(480, 560),
            vibrancy=IS_MAC, transparent=IS_MAC,
            background_color="#1E1E20" if not IS_MAC else "#FFFFFF",
            text_select=False,
        )
    api._window = window

    def on_closing():
        if api.is_busy() or api.sync_busy():
            ok = window.create_confirmation_dialog(
                "Hi ha una còpia en marxa",
                "Si tanques ara, la còpia s'aturarà i no quedarà completa. Vols sortir igualment?")
            if not ok:
                return False
            api.cancel()
            api.sync_cancel()
        return True

    window.events.closing += on_closing

    def on_loaded():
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

    def started():
        if menubar:
            shell = (TrayShell if IS_WIN else MenuBarShell)(window, api)
            api._shell = shell
            shell.install()

    webview.start(started, debug=False, private_mode=False)


if __name__ == "__main__":
    main()
