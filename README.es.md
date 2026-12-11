# CloudTray

Un panel de bandeja del sistema para [rclone](https://rclone.org) en Linux. Gestiona nubes de dos formas y muestra su
estado en una sola ventana:

- **Montaje** (bajo demanda): toda la nube aparece en una carpeta, los archivos se descargan al abrirlos y una caché con
  tope de tamaño guarda lo que usas. Útil para nubes grandes que no quieres duplicar en el disco.
- **Sincronización** (copia en dos sentidos): una copia local que se mantiene al día cada N minutos con `rclone bisync`,
  con **control por carpeta**: marca una carpeta como *solo en la nube* para liberar su espacio local sin borrarla de la
  nube.

Pensado para Google Drive y Proton Drive, pero debería servir cualquier remoto de rclone que admita montaje o bisync.

![Iconos de estado en Dolphin](docs/img/dolphin-iconos.png)

<p>
  <img src="docs/img/panel.png" alt="El panel de una nube, con un tema claro" width="48%">
  <img src="docs/img/panel-oscuro.png" alt="El mismo panel con un tema oscuro y un color de acento naranja" width="48%">
</p>
<p>
  <img src="docs/img/dolphin-menu.png" alt="Menú de clic derecho" width="52%">
  <img src="docs/img/respaldos.png" alt="La pestaña de respaldos" width="44%">
</p>

## Características

- **Icono de bandeja** que lleva una insignia sobre la nube cuando algo se sincroniza, está en pausa o necesita atención,
  y un menú de clic derecho: el panel, sincronizar o pausar todo, cada nube (abrir su carpeta, abrirla en la web, su
  registro) y Configuración.
- **Una tarjeta por cosa**, con los colores de tu tema de escritorio (claro u oscuro) y su color de acento, con estados
  suaves al pasar el ratón o al navegar con el teclado y animaciones discretas (`CLOUDTRAY_NO_ANIMATION=1` quita el
  movimiento).
- Montajes: cuánto se usa de la caché, qué archivos ya están descargados (y cuáles solo en parte) y liberar la caché con un clic.
- La **actividad** nombra el archivo que cambió, con un icono según su tipo (imagen, vídeo, audio, documento, hoja de
  cálculo, presentación, código, archivo comprimido; lo demás lleva un icono general de archivo).
- Sincronizaciones: última y próxima pasada, tamaño local, uso de la cuenta, cambios recientes (nuevo, modificado,
  borrado), pausar y reanudar, cambiar el intervalo y sincronizar ahora.
- Interruptor por carpeta **en este equipo / solo en la nube**. Antes de quitar una carpeta del disco, sube los cambios
  pendientes y verifica que todo está en la nube.
- Los montajes muestran el **progreso de las descargas**: una sección Transferencias en el panel (archivo, barra, velocidad y
  tiempo restante) y, para las que duran más de un par de segundos, una notificación con barra de progreso. Los datos
  salen de la API de control remoto de rclone, que cada montaje expone en un socket unix dentro de tu carpeta de ejecución.
- **Errores…** está en la cabecera de la lista de actividad con un número rojo de cuántos ha habido, para enterarte sin
  abrirlo.
- Seguridad: la sincronización se detiene si se fueran a borrar de golpe más de un porcentaje configurable de archivos.
- Avisa si hay que **volver a iniciar sesión** (con un botón para reconectar) o si una nube lleva tiempo sin funcionar,
  y lo repite cada 4 horas mientras siga así.
- Notificaciones de escritorio para fallos, conflictos y borrados masivos detenidos.
- Las sincronizaciones hacen **cola**: corre una a la vez, aunque tengas muchas carpetas.
- Una pestaña de **Respaldos** con una tarjeta por respaldo: su estado, sus propias acciones y su propio interruptor de
  «respaldar al guardar».
- En Google Drive, vista **Papelera** para buscar y restaurar archivos borrados.
- Todo corre como unidades `systemd --user`: cerrar el icono no detiene la sincronización.
- Inglés y español (según tu idioma del sistema; también el instalador).

## Requisitos

- Linux con systemd y bandeja del sistema (KDE Plasma, GNOME con la extensión AppIndicator, etc.)
- `rclone` (se recomienda 1.66 o superior) y `fuse3` para los montajes
- Python 3.11+ y PyQt6

En Arch: `sudo pacman -S rclone fuse3 python-pyqt6 qt6-svg`

## Instalación

Descarga o clona el proyecto y, desde su carpeta:

```
bash install.sh
```

Instala las dependencias que falten (pregunta antes), la aplicación, el arranque automático y, en KDE, el menú y los
iconos de Dolphin. Para actualizar, ejecútalo otra vez; para quitar todo, `bash install.sh --uninstall` (tus carpetas y
la nube no se tocan). Los mensajes siguen tu idioma (español o inglés). En `packaging/PKGBUILD` hay una receta de paquete para Arch.

## Configuración inicial

1. Crea los remotos de rclone que quieras (`rclone config`). Para Google Drive, crea tu propio Client ID de OAuth:
   [docs/google-client-id.md](docs/google-client-id.md).
2. Genera el archivo de ejemplo y edítalo:
   ```
   cloudtray init
   $EDITOR ~/.config/cloudtray/config.toml
   ```
3. Instala las unidades de systemd. Los montajes arrancan al momento:
   ```
   cloudtray install-units
   ```
4. Para cada nube en modo `sync`, descarga la copia inicial una vez (también activa su temporizador):
   ```
   cloudtray first-sync proton
   ```
5. Abre la bandeja (añade `packaging/cloudtray.desktop` a tu autoinicio para que arranque con la sesión):
   ```
   cloudtray
   ```

La carpeta local de un montaje debe estar vacía antes de montar.

## Configuración

`~/.config/cloudtray/config.toml`, una tabla `[[drive]]` por nube:

| Clave | Aplica a | Significado |
|---|---|---|
| `name` | todas | Nombre que se muestra en el panel |
| `remote` | todas | Nombre del remoto de rclone, p. ej. `gdrive:` |
| `mode` | todas | `mount` o `sync` |
| `local` | todas | Carpeta local (`~` se expande) |
| `web` | todas | URL del botón "En la web" |
| `note` | todas | Texto opcional junto al uso de la cuenta |
| `rclone_flags` | todas | Opciones extra de rclone, como lista |
| `cache_size` | mount | Tope de la caché local, p. ej. `5G` |
| `interval` | sync | Minutos entre pasadas (se cambia también desde el panel) |
| `compare` | sync | Valor de `--compare` para bisync (por defecto `size,modtime`) |
| `max_delete` | sync | Detener si una pasada borraría más de este % |

Las unidades se generan a partir de este archivo; tras editarlo, ejecuta de nuevo `cloudtray install-units`.

## Carpetas solo en la nube

En una sincronización, borrar un archivo de la carpeta local también lo borra en la nube. Para liberar espacio *sin*
borrar de la nube, desmarca la carpeta en el panel, o:

```
cloudtray folder proton release "Nombre de la carpeta"   # quita la copia local y la deja en la nube
cloudtray folder proton keep    "Nombre de la carpeta"   # la vuelve a descargar y sincronizar
```

Las carpetas excluidas se guardan en `~/.config/cloudtray/<nube>.filters`. Cambiar las exclusiones obliga a bisync a
rehacer su base (`--resync`); CloudTray lo hace por ti.

Solo se pueden alternar carpetas de primer nivel. Los archivos sueltos en la raíz siempre se mantienen en local.

## Iconos en Dolphin (KDE)

`cloudtray install-integration` agrega un submenú **CloudTray** al menú contextual de Dolphin. Un plugin opcional agrega
iconos que indican si cada archivo de un montaje está descargado, a medias o solo en la nube; ver
[plugin/README.md](plugin/README.md).

Los documentos nativos de Google (Docs, Hojas, Presentaciones) aparecen en un montaje con 0 bytes y no se pueden
abrir. Con el plugin de Dolphin, **Convertir en copia editable** crea al lado un archivo de Office real; el original no
cambia y desde entonces son independientes. **Convertir y reemplazar** deja un solo archivo: el original va a la
papelera de Drive, y no se conservan su enlace, permisos, comentarios ni historial.

En Google Drive el menú tiene **Ver en la web**. El menú de Dolphin tiene un submenú **Enlaces** con **Copiar enlace (privado)** (no cambia permisos) y **Compartir con cualquiera
que tenga el enlace**, que pide confirmación antes de hacerlo público.

### Carpetas sin conexión

Opcional (en **Configuración**, apagada por defecto): al entrar en la nube con Dolphin se abre una vista
dividida con la copia local.

**Quitar de este PC** sobre algo guardado sin conexión quita también su copia local, tras subir lo pendiente: solo ese archivo o subcarpeta, o toda la carpeta si es la que marcaste.

Con internet usa `~/GoogleDrive`; sin internet, la copia. Dolphin muestra un acceso **(sin conexión)** en el panel
lateral y la opción **Abrir copia sin conexión** en el menú.

En un montaje, clic derecho sobre una carpeta → **Disponible sin conexión** crea una copia en
`<carpeta del montaje>-offline/`, sincronizada en ambos sentidos cada 15 minutos. Aparece en la vista **Sin conexión** (botón junto a «Bajo demanda») de su nube,
desde donde se puede quitar. Los documentos de Google no se copian. La carpeta lleva un archivo
`.cloudtray-offline` que no hay que borrar: sin él rclone frena la sincronización cuando todos los archivos cambian. En Dolphin, lo que está disponible sin conexión
lleva una **flecha morada**.

## Respaldos

Pestaña **Respaldos**, clic derecho en una carpeta en Dolphin (o `cloudtray backup add ~/carpeta`): copia diaria en un solo sentido a
`CloudTray/<equipo>/<nombre>/current`. Lo reemplazado o borrado pasa a `versions/<fecha_hora>/` y se conserva
30 días. En Dolphin, las carpetas con una copia terminada llevan un **escudo naranja**. No se copian `node_modules`, entornos de Python, cachés ni temporales.

### Respaldos cifrados

Marca **Cifrar antes de subir** al crear la copia: contenido y nombres suben ilegibles (`rclone crypt`). **Sin la
contraseña no hay forma de recuperarlos.** En el panel, **Abrir copia** pide una carpeta y recupera ahí los archivos
(`cloudtray backup restore <nombre> --to <carpeta>`). En otro equipo, usa **Recuperar una copia cifrada…** en la pestaña
**Respaldos**: eliges la carpeta en la nube y escribes la contraseña.

## Sincronizar al guardar

Las copias de seguridad tienen la misma casilla en la pestaña **Respaldos**: copian un minuto después de guardar, como mucho
cada 5 minutos.

Casilla en cada sincronización, apagada por defecto: unos segundos después de cambiar algo en la carpeta local se lanza
una pasada. Requiere la bandeja abierta; los cambios hechos en la nube siguen llegando con el temporizador.

## Ajustes, pausa y velocidad

El botón de la tuerca abre **Configuración**, con sus categorías a la izquierda:

- **Nubes**: **Ajustes…** cambia el nombre de una nube y, en las de bajo demanda, el tamaño de la caché y la carpeta;
  **Quitar…** la quita; **Agregar nube…** abre el asistente.
- **General**: idioma (el menú de Dolphin lo sigue) y límite de velocidad.
- **Dolphin**: la vista dividida y qué significa cada icono.
- **Acerca de**: versión, enlaces, las versiones de tu sistema para copiar en un informe de error (sin datos personales),
  créditos y licencia.

El menú del icono tiene **Pausar sincronizaciones y respaldos**.

**Errores…**, en la cabecera de la actividad (o de los cambios recientes) de cada nube, muestra qué falló en palabras claras
y el mensaje técnico, con un botón para copiarlo sin datos personales. El número rojo a su lado es cuántos ha habido.

## El icono de la bandeja

La nube junto al reloj indica cómo van las cosas: nada extra cuando todo está bien, flechas mientras algo se sincroniza,
barras cuando todo está en pausa y una marca cuando algo necesita tu atención. Haz clic derecho para ver el menú.

<p>
  <img src="docs/img/bandeja-estados.png" alt="Los cuatro estados del icono de la bandeja" width="26%">
  <img src="docs/img/bandeja-menu.png" alt="El menú de la bandeja" width="24%">
</p>

Si tu escritorio no tiene bandeja del sistema (GNOME sin la extensión AppIndicator, por ejemplo), CloudTray deja su
ventana abierta, te explica por qué, y al cerrarla el programa termina. En Plasma, si alguna vez pierdes el icono: clic
derecho en la bandeja → *Configurar la bandeja del sistema…* → *Entradas* → CloudTray → *Siempre visible*.

## Quitar una nube

Desde **Configuración → Nubes → Quitar…** (el botón de la tuerca). O desde una terminal:

```
cloudtray remove proton                    # deja de gestionarla y conserva la copia local
cloudtray remove proton --delete-local     # borra también la copia local (antes sube lo pendiente)
cloudtray remove proton --delete-remote    # borra también el inicio de sesión de rclone
```

Quitar una nube elimina sus unidades de systemd, su entrada en `config.toml`, sus exclusiones, registros y cachés.
Con **Eliminar por completo** (`--complete`) se quitan además sus copias sin conexión, copias de seguridad programadas,
carpetas locales e inicio de sesión. **Los archivos de la nube nunca se borran.** El remoto de rclone se conserva salvo que pidas `--delete-remote`.

## Limitaciones

- `rclone bisync` sigue marcado como beta por rclone. Haz copias de lo que no puedas perder.
- El backend de Proton Drive en rclone no es una API oficial de Proton y puede romperse si Proton cambia su servicio.
- Google Drive: los Docs/Sheets/Slides se exportan como `.docx`/`.xlsx`/`.pptx` en montaje y se omiten en sincronización.
  Los accesos directos a carpetas se siguen en los montajes; Drive no avisa de los cambios dentro de ellos, así que
  CloudTray refresca su listado cada 5 minutos. Para ocultarlos, añade `rclone_flags = ["--drive-skip-shortcuts"]` a la nube.
- Un montaje necesita internet para los archivos que no están en caché.
- En los montajes, el uso de la caché se calcula leyendo el directorio de caché de rclone (`~/.cache/rclone/vfs`).

## Desarrollo

```
python -m unittest discover -s tests
python -m cloudtray            # ejecutar desde el código fuente
```

Define `CLOUDTRAY_CONFIG_DIR`, `CLOUDTRAY_STATE_DIR` y `CLOUDTRAY_CACHE_DIR` para probarlo sin tocar tu configuración real.
`python tools/screenshots.py` vuelve a dibujar las capturas de esta página con datos de ejemplo. Cómo está organizado el
código: [CONTRIBUTING.md](CONTRIBUTING.md).

## Contribuir

Haz un fork del repositorio y abre un pull request. Preparación y reglas: [CONTRIBUTING.md](CONTRIBUTING.md).

## Aviso

CloudTray es un proyecto independiente. No está afiliado ni respaldado por Google, Microsoft, Dropbox, Proton ni el proyecto rclone. Los
nombres de producto son marcas de sus respectivos dueños y se usan solo para describir la compatibilidad. Los iconos
de un solo color de Google Drive, OneDrive, Dropbox y Proton Drive vienen de [Simple Icons](https://simpleicons.org) (CC0)
y solo indican de qué servicio es cada nube; CloudTray los pinta con los colores de tu tema.

Cambios por versión: [CHANGELOG.md](CHANGELOG.md).

## Licencia

MIT, ver [LICENSE](LICENSE).
