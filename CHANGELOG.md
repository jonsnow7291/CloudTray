# Cambios / Changelog

## 0.1.0

Primera versión. / First release.

### Nubes
- Montaje bajo demanda con caché limitada, y sincronización en dos sentidos (rclone).
- Carpetas disponibles sin conexión dentro de una nube bajo demanda.
- Asistente para Google Drive, OneDrive, Dropbox y Proton Drive; ajustes por nube; eliminar por completo.

### Archivos
- Menú de clic derecho e iconos de estado en Dolphin (KDE).
- Google Drive: ver en la web, enlaces, papelera y conversión de documentos de Google.

### Respaldos
- Copia diaria en un sentido con versiones, opcionalmente cifrada y al guardar, y recuperación.

### Uso diario
- Pausar todo, límite de velocidad, avisos de inicio de sesión y de fallos, errores explicados.
- Español e inglés, pantalla de bienvenida, instalador (`install.sh`, también en los dos idiomas).

### Interfaz
- Paneles con tarjetas que toman los colores y el color de acento de tu tema, claro u oscuro; sin emojis: todos los
  iconos son de línea y se pintan con el tema. Los logos de Google Drive, OneDrive, Dropbox y Proton Drive también.
- Estados al pasar el ratón, pulsar, enfocar con el teclado y deshabilitar; transiciones suaves, secciones que se
  despliegan deslizándose y barras que se llenan. `CLOUDTRAY_NO_ANIMATION=1` las quita.
- Icono de la bandeja con una insignia (sincronizando, en pausa, atención) y un menú con cada nube y Configuración. Si el
  escritorio no tiene bandeja, la ventana se queda abierta.
- La actividad nombra el archivo que cambió, con un icono según su tipo; el botón **Errores…** lleva un contador.
- Pestaña de respaldos con una tarjeta por respaldo y su propio interruptor de «respaldar al guardar».
- **Configuración** con categorías a la izquierda (Nubes, General, Dolphin, Acerca de): agregar, cambiar y quitar nubes
  se hace ahí. «Acerca de» incluye las versiones de tu sistema para copiar en un informe.
- La ventana se ajusta a lo que estás viendo y sigue a las listas que se abren y se cierran.
- Los accesos directos de Google Drive se siguen en los montajes y su listado se refresca cada 5 minutos.
- Capturas nuevas en `docs/img`, que se regeneran con `python tools/screenshots.py`.

### Para quien desarrolla
- `ui.py` se parte en módulos (`widgets`, `mountpanel`, `syncpanel`, `window`, `settings`, `trayicon`…).
- Pruebas de la interfaz gráfica, del instalador, de las claves de idioma y de que no vuelvan los emojis.

### Límites conocidos / Known limitations
- La sincronización de rclone (bisync) es beta. Proton Drive usa una conexión no oficial.
- El menú y los iconos son solo para Dolphin.
