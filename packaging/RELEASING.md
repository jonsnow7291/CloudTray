# Publicar una versión

1. Comprueba que la versión coincide en `cloudtray/__init__.py`, `pyproject.toml`, `packaging/PKGBUILD` y `CHANGELOG.md`.
2. `python -m unittest discover -s tests` sin fallos, y sube todo (`git push`).
3. En GitHub: **Releases → Draft a new release**. Tag `v0.1.0` sobre `main`, título `CloudTray 0.1.0`, y pega la sección
   de esa versión de `CHANGELOG.md`. Publica.
4. Solo entonces, haz que la página descargue esa versión en vez de lo último de `main`:
   ```
   V=0.1.0
   sed -i "s|archive/refs/heads/main.zip|archive/refs/tags/v$V.zip|g; s|CloudTray-main|CloudTray-$V|g" docs/index.html
   git commit -am "Point the download page to $V" && git push
   ```
   Antes de publicar la versión no lo hagas: el botón daría error.

En las versiones siguientes el paso 4 cambia `v` anterior por la nueva.
