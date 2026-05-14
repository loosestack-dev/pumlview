# pumlview

Live PlantUML viewer with zoom and pan. Watches a `.puml` file and re-renders
the diagram on every save. Built with GTK4 + libadwaita for a native GNOME
feel.

Pairs well with editing the source in nvim/vim/anywhere — pumlview owns the
viewing side, you keep your editor.

## Requirements

Tested on Ubuntu 26.04 (GNOME, Wayland). Needs:

- `plantuml` (system package — already pulls in a JRE)
- GTK4, libadwaita, librsvg GI typelibs (shipped with the GNOME default
  install on Ubuntu 26.04)

If for some reason they aren't installed:

```sh
sudo apt install plantuml \
    gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-rsvg-2.0 \
    python3-gi
```

If `uv` needs to build PyGObject/pycairo from source (older Python, no
matching wheel), also install the dev libs:

```sh
sudo apt install libgirepository-2.0-dev libcairo2-dev pkg-config
```

## Install

From a clone:

```sh
uv tool install --python 3.13 .
```

Or directly from a git URL:

```sh
uv tool install --python 3.13 git+https://example.com/you/pumlview
```

`--python 3.13` tells `uv` to use its own managed Python 3.13 build (which
ships with the headers needed to compile `pycairo` and `PyGObject`). It will
download it automatically the first time, if needed. On Ubuntu 26.04 this
avoids having to install `python3.14-dev` alongside the other build deps.

Make sure `~/.local/bin` is on your `PATH` (`uv tool update-shell` adds it).

## Use

```sh
pumlview diagram.puml
```

If the file doesn't exist, it's created empty — the moment you save real
content from your editor, the diagram appears.

You can also launch with no file:

```sh
pumlview
```

The window opens in a "waiting" state. Running `pumlview /some/other.puml`
from any terminal afterwards forwards that path to the running window — it
switches to the new file and starts watching it. This is a single-instance
app via `Gio.Application` / D-Bus session bus; you don't need any companion
tool to send the event.

### Shortcuts

| Action          | Shortcut          |
| --------------- | ----------------- |
| Zoom in/out     | Scroll wheel      |
| Pan             | Click + drag      |
| Fit to window   | F  (or Ctrl+F)    |
| Reset zoom      | Ctrl+0            |
| Force re-render | Ctrl+R            |
| Quit            | Ctrl+Q            |

### Desktop integration

A `.desktop` template is shipped under `data/pumlview.desktop.in`. It
contains a `@PUMLVIEW_BIN@` placeholder for the absolute path to the
`pumlview` executable — substitute it for your install, then drop the
result into either of:

- `~/.local/share/applications/pumlview.desktop` — user-only
- `/usr/share/applications/pumlview.desktop` — system-wide (needs sudo)

Then refresh the desktop database:

```sh
sed "s|@PUMLVIEW_BIN@|$(command -v pumlview)|" \
    data/pumlview.desktop.in > ~/.local/share/applications/pumlview.desktop
update-desktop-database ~/.local/share/applications
```

The app now shows up in the GNOME activities overview. The desktop entry
declares the MIME type `text/x-plantuml` — if you also want `.puml` /
`.uml` files in Nautilus to offer "Open with pumlview", you'll need a
MIME XML registration, but the `.desktop` file alone is enough to get
the launcher.

### Editor integration

Because any `pumlview <path>` call is routed to the running instance, an
editor can "send" the current file with a one-liner — on demand, when you
ask for it.

For nvim/vim, the simplest invocation is:

```vim
:silent !pumlview %:p &
```

`%:p` expands to the current file's absolute path. The `&` detaches so vim
doesn't block while the forwarder talks to D-Bus.

Drop a user command + keymap in your `init.vim` / `init.lua` to make it a
single keystroke:

```vim
" :Pumlview — send the current file to the running pumlview window
command! Pumlview silent! call jobstart(['pumlview', expand('%:p')])

" optional keymap: <leader>p in normal mode
nnoremap <leader>p :Pumlview<CR>
```

Now `:Pumlview` (or `<leader>p`) hands the path to the live viewer when you
ask for it. Once a file is loaded, the viewer keeps watching that path, so
subsequent `:w` saves re-render automatically — no further commands needed
until you want to switch to a different file.

## Develop

For local iteration without re-installing on every change:

```sh
uv venv
source .venv/bin/activate
uv pip install -e .
pumlview test.puml
```

When you've made changes and want to test the packaged install end-to-end:

```sh
uv tool install --force .
```

Uninstall later with:

```sh
uv tool uninstall pumlview
```
