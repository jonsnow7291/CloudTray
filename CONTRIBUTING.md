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

## Pull requests

1. Create a branch / Crea una rama: `git switch -c my-change`
2. Make the change and add a test if it changes behaviour. / Haz el cambio y añade una prueba si cambia el comportamiento.
3. Run the tests. / Ejecuta las pruebas.
4. Push the branch and open a pull request against `main`. / Sube la rama y abre un pull request hacia `main`.

UI texts live in `cloudtray/i18n.py`: add both English and Spanish. / Los textos van en ambos idiomas.

**Never commit** `rclone.conf`, tokens, client secrets, logs or your `config.toml`.
**Nunca subas** `rclone.conf`, tokens, secretos, registros ni tu `config.toml`.
