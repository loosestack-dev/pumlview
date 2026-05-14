"""pumlview — live PlantUML viewer with zoom and pan (GTK4 / libadwaita)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Rsvg", "2.0")
from gi.repository import Adw, Gio, GLib, Gtk, Rsvg  # noqa: E402

from . import __version__


class DiagramArea(Gtk.DrawingArea):
    MIN_ZOOM = 0.05
    MAX_ZOOM = 50.0

    _ERROR_COLOR = (0.85, 0.2, 0.2)
    _INFO_COLOR = (0.45, 0.45, 0.45)
    # PlantUML SVGs assume a light background; paint one ourselves so the
    # diagram stays readable under dark GTK themes.
    _CANVAS_COLOR = (1.0, 1.0, 1.0)

    def __init__(self):
        super().__init__()
        self.handle: Rsvg.Handle | None = None
        self.message: str | None = None
        self.message_color: tuple[float, float, float] = self._INFO_COLOR
        self.zoom = 1.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self._user_interacted = False
        self._pointer_x = 0.0
        self._pointer_y = 0.0
        self._drag_origin = (0.0, 0.0)

        self.set_draw_func(self._on_draw)
        self.set_hexpand(True)
        self.set_vexpand(True)

        scroll = Gtk.EventControllerScroll.new(
            Gtk.EventControllerScrollFlags.VERTICAL
        )
        scroll.connect("scroll", self._on_scroll)
        self.add_controller(scroll)

        motion = Gtk.EventControllerMotion.new()
        motion.connect("motion", self._on_motion)
        self.add_controller(motion)

        drag = Gtk.GestureDrag.new()
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        self.add_controller(drag)

    def set_svg(self, svg_bytes: bytes) -> None:
        try:
            self.handle = Rsvg.Handle.new_from_data(svg_bytes)
        except GLib.Error as exc:
            self.handle = None
            self.set_error(f"Invalid SVG: {exc.message}")
            return
        self.message = None
        if not self._user_interacted:
            self.fit()
        self.queue_draw()

    def set_error(self, msg: str) -> None:
        self.handle = None
        self.message = msg
        self.message_color = self._ERROR_COLOR
        self.queue_draw()

    def set_info(self, msg: str) -> None:
        self.handle = None
        self.message = msg
        self.message_color = self._INFO_COLOR
        self.queue_draw()

    def reset_state(self) -> None:
        """Clear the diagram so a new file starts fresh."""
        self.handle = None
        self.message = None
        self._user_interacted = False
        self.zoom = 1.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.queue_draw()

    def reset_zoom(self) -> None:
        self.zoom = 1.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self._user_interacted = True
        self.queue_draw()

    def fit(self) -> None:
        if self.handle is None:
            return
        w, h = self.get_width(), self.get_height()
        if w <= 0 or h <= 0:
            GLib.idle_add(self._fit_when_ready)
            return
        sw, sh = self._svg_size()
        if sw <= 0 or sh <= 0:
            return
        self.zoom = min(w / sw, h / sh) * 0.98
        self.offset_x = (w - sw * self.zoom) / 2
        self.offset_y = (h - sh * self.zoom) / 2
        self.queue_draw()

    def _fit_when_ready(self) -> bool:
        if self.get_width() > 0 and self.get_height() > 0:
            self.fit()
            return False
        return True

    def _svg_size(self) -> tuple[float, float]:
        # rsvg 2.59+ returns (has_size, width, height)
        _has, sw, sh = self.handle.get_intrinsic_size_in_pixels()
        return sw, sh

    def _on_motion(self, _ctrl, x: float, y: float) -> None:
        self._pointer_x = x
        self._pointer_y = y

    def _on_scroll(self, _controller, _dx: float, dy: float) -> bool:
        factor = 1.15 if dy < 0 else 1 / 1.15
        new_zoom = self.zoom * factor
        if not (self.MIN_ZOOM < new_zoom < self.MAX_ZOOM):
            return True
        cx, cy = self._pointer_x, self._pointer_y
        self.offset_x = cx - (cx - self.offset_x) * factor
        self.offset_y = cy - (cy - self.offset_y) * factor
        self.zoom = new_zoom
        self._user_interacted = True
        self.queue_draw()
        return True

    def _on_drag_begin(self, _g, _x: float, _y: float) -> None:
        self._drag_origin = (self.offset_x, self.offset_y)

    def _on_drag_update(self, _g, dx: float, dy: float) -> None:
        ox, oy = self._drag_origin
        self.offset_x = ox + dx
        self.offset_y = oy + dy
        self._user_interacted = True
        self.queue_draw()

    def _on_draw(self, _area, cr, _w: int, _h: int) -> None:
        cr.set_source_rgb(*self._CANVAS_COLOR)
        cr.paint()

        if self.message:
            r, g, b = self.message_color
            cr.set_source_rgb(r, g, b)
            cr.select_font_face("Monospace")
            cr.set_font_size(13)
            y = 24
            for line in self.message.splitlines() or [self.message]:
                cr.move_to(12, y)
                cr.show_text(line)
                y += 18
            return
        if self.handle is None:
            return
        cr.save()
        cr.translate(self.offset_x, self.offset_y)
        cr.scale(self.zoom, self.zoom)
        sw, sh = self._svg_size()
        rect = Rsvg.Rectangle()
        rect.x, rect.y, rect.width, rect.height = 0.0, 0.0, sw, sh
        try:
            self.handle.render_document(cr, rect)
        except GLib.Error as exc:
            cr.restore()
            self.set_error(f"Render error: {exc.message}")
            return
        cr.restore()


WAITING_MESSAGE = (
    "No file loaded.\n"
    "\n"
    "Run  pumlview <file.puml>  in a terminal —\n"
    "if this instance is already running, the file\n"
    "will be forwarded here automatically."
)


class PumlWindow(Adw.ApplicationWindow):
    DEBOUNCE_MS = 150
    RENDER_TIMEOUT_S = 20

    def __init__(self, app: Adw.Application):
        super().__init__(application=app)
        self.path: Path | None = None
        self.set_title("pumlview")
        self.set_default_size(1100, 800)

        self._title = Adw.WindowTitle(title="pumlview", subtitle="no file loaded")

        header = Adw.HeaderBar()
        header.set_title_widget(self._title)

        fit_btn = Gtk.Button.new_from_icon_name("zoom-fit-best-symbolic")
        fit_btn.set_tooltip_text("Fit to window (Ctrl+F)")
        fit_btn.connect("clicked", lambda *_: self.diagram.fit())

        reset_btn = Gtk.Button.new_from_icon_name("zoom-original-symbolic")
        reset_btn.set_tooltip_text("Reset zoom (Ctrl+0)")
        reset_btn.connect("clicked", lambda *_: self.diagram.reset_zoom())

        header.pack_start(fit_btn)
        header.pack_start(reset_btn)

        toolbar_view = Adw.ToolbarView()
        toolbar_view.add_top_bar(header)

        self.diagram = DiagramArea()
        self.diagram.set_info(WAITING_MESSAGE)
        toolbar_view.set_content(self.diagram)
        self.set_content(toolbar_view)

        self._install_shortcuts()

        self._debounce_source = 0
        self._render_cancellable: Gio.Cancellable | None = None
        self._render_timeout_source = 0
        self._monitor: Gio.FileMonitor | None = None

        self.connect("close-request", self._on_close_request)

    def _install_shortcuts(self) -> None:
        sc = Gtk.ShortcutController()
        sc.set_scope(Gtk.ShortcutScope.GLOBAL)
        bindings = (
            ("<Ctrl>0", self.diagram.reset_zoom),
            ("f", self.diagram.fit),
            ("<Ctrl>f", self.diagram.fit),
            ("<Ctrl>r", self.render),
            ("<Ctrl>q", self.close),
        )
        for accel, fn in bindings:
            sc.add_shortcut(
                Gtk.Shortcut.new(
                    Gtk.ShortcutTrigger.parse_string(accel),
                    self._callback_action(fn),
                )
            )
        self.add_controller(sc)

    @staticmethod
    def _callback_action(fn) -> Gtk.CallbackAction:
        def cb(*_args):
            fn()
            return True

        return Gtk.CallbackAction.new(cb)

    def load_file(self, path: Path) -> None:
        resolved = path.resolve()
        if self.path == resolved:
            # Same file already loaded — just re-render to be safe.
            self.render()
            return

        self._cancel_pending()
        self._detach_monitor()

        self.path = resolved
        self.set_title(f"pumlview — {resolved.name}")
        self._title.set_title(resolved.name)
        self._title.set_subtitle(str(resolved))
        self.diagram.reset_state()

        gfile = Gio.File.new_for_path(str(resolved))
        self._monitor = gfile.monitor_file(
            Gio.FileMonitorFlags.WATCH_MOVES, None
        )
        self._monitor.connect("changed", self._on_file_changed)

        # Defer first render so the new window/page is laid out for fit().
        GLib.idle_add(self._initial_render)

    def _detach_monitor(self) -> None:
        if self._monitor is not None:
            self._monitor.cancel()
            self._monitor = None

    def _cancel_pending(self) -> None:
        if self._render_cancellable is not None:
            self._render_cancellable.cancel()
            self._render_cancellable = None
        if self._debounce_source:
            GLib.source_remove(self._debounce_source)
            self._debounce_source = 0
        if self._render_timeout_source:
            GLib.source_remove(self._render_timeout_source)
            self._render_timeout_source = 0

    def _initial_render(self) -> bool:
        self.render()
        return False

    def _on_file_changed(self, *_args) -> None:
        if self._debounce_source:
            GLib.source_remove(self._debounce_source)
        self._debounce_source = GLib.timeout_add(
            self.DEBOUNCE_MS, self._debounced_render
        )

    def _debounced_render(self) -> bool:
        self._debounce_source = 0
        self.render()
        return False

    def _on_close_request(self, *_args) -> bool:
        self._cancel_pending()
        self._detach_monitor()
        return False

    def _set_rendering(self, rendering: bool) -> None:
        if self.path is None:
            return
        if rendering:
            self._title.set_subtitle("rendering…")
        else:
            self._title.set_subtitle(str(self.path))

    def render(self) -> None:
        if self.path is None:
            return
        if not self.path.exists():
            self.diagram.set_error(f"File not found: {self.path}")
            return
        try:
            source = self.path.read_bytes()
        except OSError as exc:
            self.diagram.set_error(f"Read error: {exc}")
            return
        if not source.strip():
            self.diagram.set_error("(empty file)")
            return

        self._cancel_pending()

        cancellable = Gio.Cancellable.new()
        self._render_cancellable = cancellable
        self._set_rendering(True)

        try:
            proc = Gio.Subprocess.new(
                ["plantuml", "-tsvg", "-pipe"],
                Gio.SubprocessFlags.STDIN_PIPE
                | Gio.SubprocessFlags.STDOUT_PIPE
                | Gio.SubprocessFlags.STDERR_PIPE,
            )
        except GLib.Error as exc:
            self._render_cancellable = None
            self._set_rendering(False)
            if "No such file" in exc.message or "ENOENT" in exc.message:
                self.diagram.set_error("plantuml command not found in PATH")
            else:
                self.diagram.set_error(f"Failed to start plantuml: {exc.message}")
            return

        self._render_timeout_source = GLib.timeout_add_seconds(
            self.RENDER_TIMEOUT_S, self._on_render_timeout, cancellable
        )

        proc.communicate_async(
            GLib.Bytes.new(source),
            cancellable,
            self._on_render_done,
            cancellable,
        )

    def _on_render_timeout(self, cancellable: Gio.Cancellable) -> bool:
        self._render_timeout_source = 0
        if cancellable is self._render_cancellable and not cancellable.is_cancelled():
            cancellable.cancel()
            self._render_cancellable = None
            self._set_rendering(False)
            self.diagram.set_error(
                f"plantuml timed out (>{self.RENDER_TIMEOUT_S}s)"
            )
        return False

    def _on_render_done(
        self,
        proc: Gio.Subprocess,
        result: Gio.AsyncResult,
        cancellable: Gio.Cancellable,
    ) -> None:
        # Stale callback from a superseded render — ignore.
        if cancellable is not self._render_cancellable:
            return

        self._render_cancellable = None
        if self._render_timeout_source:
            GLib.source_remove(self._render_timeout_source)
            self._render_timeout_source = 0
        self._set_rendering(False)

        try:
            _success, stdout, stderr = proc.communicate_finish(result)
        except GLib.Error as exc:
            self.diagram.set_error(f"plantuml error: {exc.message}")
            return

        exited_ok = proc.get_if_exited() and proc.get_exit_status() == 0
        if exited_ok and stdout is not None and stdout.get_size() > 0:
            self.diagram.set_svg(bytes(stdout.get_data()))
            return

        err = b""
        if stderr is not None:
            err = bytes(stderr.get_data())
        if not err and stdout is not None:
            err = bytes(stdout.get_data())
        msg = err.decode("utf-8", errors="replace").strip() or "unknown error"
        self.diagram.set_error(f"plantuml error:\n{msg}")


class PumlApp(Adw.Application):
    def __init__(self):
        super().__init__(
            application_id="org.local.pumlview",
            flags=Gio.ApplicationFlags.HANDLES_OPEN,
        )
        self._window: PumlWindow | None = None

    def _ensure_window(self) -> PumlWindow:
        if self._window is None:
            self._window = PumlWindow(self)
            self._window.connect("close-request", self._on_window_close)
        return self._window

    def _on_window_close(self, *_args) -> bool:
        self._window = None
        return False

    def do_activate(self) -> None:
        win = self._ensure_window()
        win.present()

    def do_open(self, files, _n_files, _hint) -> None:
        win = self._ensure_window()
        # Use the last file in the batch — most-recently requested wins.
        path_str = files[-1].get_path() if files else None
        if path_str:
            win.load_file(Path(path_str))
        win.present()


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="pumlview",
        description=(
            "Live PlantUML viewer with zoom and pan. "
            "Runs as a single instance: invoking 'pumlview <path>' while "
            "another instance is open forwards the file to it."
        ),
    )
    parser.add_argument(
        "file",
        type=Path,
        nargs="?",
        help="Path to the .puml file to render. Optional — omit to launch "
        "the viewer in a 'waiting' state and send files later.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    args = parser.parse_args()

    argv = [sys.argv[0]]
    if args.file is not None:
        path = args.file
        if not path.exists():
            try:
                path.touch()
            except OSError as exc:
                print(f"pumlview: cannot create {path}: {exc}", file=sys.stderr)
                return 1
        # Pass an absolute path so the receiving instance gets a usable path
        # regardless of its own working directory.
        argv.append(str(path.resolve()))

    return PumlApp().run(argv)


if __name__ == "__main__":
    sys.exit(main())
