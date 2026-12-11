# Contributing / Cómo contribuir

Issues and pull requests are welcome in English or Spanish.
Se aceptan issues y pull requests en español o en inglés.

## Setup / Preparación

1. Fork the repository on GitHub, then clone your fork. / Haz un fork en GitHub y clona tu copia.
   ```
   git clone https://github.com/YOUR-USER/CloudTray && cd CloudTray
   ```
2. Create a virtual environment. / Crea un entorno virtual. Needs / requiere Python 3.11+.
   ```
   python -m venv .venv
   source .venv/bin/activate      # fish: source .venv/bin/activate.fish
   pip install -e .
   ```
3. Run the tests and the app. / Ejecuta las pruebas y la aplicación.
   ```
   python -m unittest discover -s tests
   python -m cloudtray
   ```

To avoid touching your real configuration, set `CLOUDTRAY_CONFIG_DIR`, `CLOUDTRAY_STATE_DIR` and `CLOUDTRAY_CACHE_DIR`
to temporary folders, and do not run `install-units` while testing.

Para no tocar tu configuración real, apunta esas tres variables a carpetas temporales y no ejecutes `install-units`
mientras pruebas.

The optional Dolphin plugin (C++) is documented in [plugin/README.md](plugin/README.md).

## How the code is organized / Cómo está organizado

| Module / Módulo | What it holds / Qué contiene |
|---|---|
| `widgets.py` | Cards, status pill, rows, collapsible sections, themed buttons, icons, hover and animation engine / tarjetas, píldora, filas, secciones, botones, iconos, hover y animaciones |
| `mountpanel.py`, `syncpanel.py` | The panel of a mounted cloud and of a synced one / el panel de una nube montada y de una sincronizada |
| `backupview.py`, `backupdialog.py` | The Backups tab and its dialogs / la pestaña de respaldos y sus diálogos |
| `settings.py`, `drivesettings.py` | Settings (categories on the left) and the settings of one cloud / Configuración y los ajustes de una nube |
| `window.py`, `trayicon.py` | The main window, the tray icon and its menu / la ventana principal, el icono de la bandeja y su menú |
| `filetypes.py`, `sysinfo.py`, `theme.py` | Icon for a file type, system info for reports, theme colors / icono por tipo de archivo, datos del sistema, colores del tema |
| `i18n.py` | Every text, in English and Spanish / todos los textos, en inglés y español |

`ui.py` only re-exports the old names. / `ui.py` solo reexporta los nombres antiguos.

Interface rules / Reglas de la interfaz:

- **No emoji.** Use a line icon from `cloudtray/assets/icons` (`icon_pixmap`, `icon_label`); a test fails otherwise. /
  **Sin emojis.** Usa un icono de línea de `assets/icons`; una prueba falla si no.
- **Colors from the user's palette** (`palette(base)`, `palette(highlight)`…) or from `theme.py`, never fixed colors, so
  light and dark themes and the accent color work. / **Colores de la paleta del usuario**, nunca fijos.
- Buttons go through `styled(button, kind)` so they answer to hover, press, keyboard focus and being disabled. /
  Los botones pasan por `styled(...)`.
- Do not write the same key twice in `i18n.py` (the last one silently wins); a test checks it. / No repitas una clave en
  `i18n.py`; una prueba lo comprueba.
- Tests that need widgets run in their own process with `QT_QPA_PLATFORM=offscreen`; see `tests/test_panels.py`. /
  Las pruebas con widgets corren en su propio proceso.
- After changing how things look, run `python tools/screenshots.py` to refresh `docs/img`. / Tras cambiar el aspecto,
  ejecuta `python tools/screenshots.py`.

## Pull requests

1. Create a branch / Crea una rama: `git switch -c my-change`
2. Make the change and add a test if it changes behaviour. / Haz el cambio y añade una prueba si cambia el comportamiento.
3. Run the tests. / Ejecuta las pruebas.
4. Push the branch and open a pull request against `main`. / Sube la rama y abre un pull request hacia `main`.

UI texts live in `cloudtray/i18n.py`: add both English and Spanish. / Los textos van en ambos idiomas.

**Never commit** `rclone.conf`, tokens, client secrets, logs or your `config.toml`.
**Nunca subas** `rclone.conf`, tokens, secretos, registros ni tu `config.toml`.
