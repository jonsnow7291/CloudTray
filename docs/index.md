CloudTray es un panel de bandeja del sistema para Linux que monta o sincroniza tus nubes con
[rclone](https://rclone.org). *A system tray panel for rclone on Linux:
[English documentation](https://github.com/jonsnow7291/CloudTray#readme).*

## [⬇ Descargar CloudTray (.zip)](https://github.com/jonsnow7291/CloudTray/archive/refs/heads/main.zip)

[Ver el código en GitHub](https://github.com/jonsnow7291/CloudTray)

## Qué hace

- **Montaje bajo demanda:** los archivos se descargan al abrirlos.
- **Sincronización en dos sentidos**, con carpetas que puedes dejar solo en la nube.
- Estado, progreso y avisos desde la bandeja.

## Requisitos

Linux con systemd y bandeja del sistema, `rclone`, `fuse3`, Python 3.11 o superior y PyQt6.

En Arch o CachyOS: `sudo pacman -S rclone fuse3 python-pyqt6`

## Instalación

Descomprime el archivo, abre una terminal en la carpeta `CloudTray-main` y ejecuta:

```
python -m venv --system-site-packages ~/.local/share/cloudtray/venv
~/.local/share/cloudtray/venv/bin/pip install .
mkdir -p ~/.local/bin
ln -sf ~/.local/share/cloudtray/venv/bin/cloudtray ~/.local/bin/cloudtray
~/.local/bin/cloudtray
```

Después configura tus nubes siguiendo la
[guía de configuración](https://github.com/jonsnow7291/CloudTray/blob/main/README.es.md#configuraci%C3%B3n-inicial).
Para Google Drive cada persona crea [su propio Client ID](https://github.com/jonsnow7291/CloudTray/blob/main/docs/google-client-id.md).

---

CloudTray es un proyecto independiente, sin relación con Google, Proton ni rclone. Licencia MIT.

[Política de privacidad](privacy.md)
