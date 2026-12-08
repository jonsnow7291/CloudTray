"""Tiny translation helper (English / Spanish). The language follows the locale."""
import os

EN = {
    "up_to_date": "Up to date", "syncing": "Syncing…", "working": "Working…", "paused": "Paused",
    "last_error": "Error in last run", "mounted": "Mounted", "unmounted": "Unmounted",
    "freeing": "Freeing space…",
    "last_sync": "Last sync", "next_sync": "Next", "local_folder": "Local folder", "account": "Account",
    "mode": "Mode", "downloaded": "Downloaded on this computer", "on_demand": "On demand · {path}",
    "cached_files": "Files already downloaded on this computer",
    "cache_hint": "The rest of your drive is listed in the folder but only downloaded when you open it. "
                  "When the cache is full, the files you haven't used for the longest time are removed.",
    "folders": "Folders", "folders_hint": "(checked = copy on this computer)",
    "recent_changes": "Recent changes", "no_changes": "No recent changes",
    "no_cached": "No files opened yet", "sync_every": "Sync every",
    "sync_now": "Sync now", "pause": "Pause", "resume": "Resume", "open_folder": "Open folder",
    "on_web": "On the web", "free_space": "Free up space", "restart_mount": "Restart mount",
    "in_progress": "in progress…", "paused_next": "Paused", "files": "{n} files",
    "used_of": "{used} used of {total}", "cache_of": "{used} of {limit} cache", "offline": "offline",
    "partial": "partial, {got} of {size}", "starting": "Starting…",
    "minutes": "{n} minutes", "hour": "1 hour",
    "ago_secs": "a few seconds ago", "ago_min": "{n} min ago", "ago_h": "{n} h ago", "ago_d": "{n} d ago",
    "in_lt_min": "in less than 1 min", "in_min": "in {n} min", "in_h": "in {n} h",
    "show_panel": "Show panel", "sync_all": "Sync everything now", "open_named": "Open {name} folder",
    "log_named": "Show {name} log", "quit": "Quit",
    "tip_syncing": "syncing…", "tip_error": "error", "tip_paused": "paused", "tip_ok": "up to date",
    "tip_mounted": "mounted", "tip_unmounted": "unmounted", "tip_working": "working…",
    "n_fail_title": "{name}: sync failed",
    "n_fail_body": "Possibly no internet or another error. Check the log for details.",
    "n_mass_title": "{name}: mass delete stopped",
    "n_mass_body": "Too many files were about to be deleted at once (more than {pct}%). Nothing was "
                   "applied. Check the log before continuing.",
    "n_conflict_title": "{name}: conflicts found",
    "n_conflict_body": "A file changed on both sides. The newest was kept and the other copy got a "
                       ".conflict suffix.",
    "n_done": "Sync finished", "n_freed": "Space freed",
    "q_free_title": "Free up space",
    "q_free_body": "Downloaded files of {name} will be removed from this computer. They stay in your "
                   "drive and are downloaded again when opened.\n\nThe mount restarts (a few seconds). Continue?",
    "q_keep": "«{folder}» ({size}) will be downloaded to this computer and kept in sync.\n\nContinue?",
    "q_release": "The copy of «{folder}» will be deleted from this computer to free {size}.\n\n"
                 "Before deleting, it is verified that everything is complete in the cloud, and the folder "
                 "stops syncing (deleting it here no longer deletes it in the cloud).\n\nContinue?",
    "f_upload": "[1/4] Uploading pending changes…", "f_verify": "[2/4] Checking everything is in the cloud…",
    "f_exclude": "[3/4] Excluding from sync…", "f_free": "[4/4] Freeing local space…",
    "f_released": "Done: «{folder}» is now cloud-only.",
    "f_k1": "[1/2] Removing the exclusion…", "f_k2": "[2/2] Downloading «{folder}»…",
    "f_kept": "Done: «{folder}» is on this computer and kept in sync.",
    "f_busy": "Another operation is running", "f_missing": "The folder does not exist locally",
    "f_space": "Not enough free space", "f_bad": "Invalid folder name",
    "no_drives": "No drives configured.\nRun «cloudtray init» and edit ~/.config/cloudtray/config.toml.",
    "failed_with": "Could not complete ({detail})",
    "add_cloud": "Add cloud…",
    "a_not_managed": "{path} is not inside a CloudTray folder",
    "a_mount_free": "This drive is on demand: downloaded files are removed automatically when the cache "
                    "fills up, or use «Free up space» in the panel.",
    "a_top_level": "Only top-level folders of a synced drive can be freed.",
    "a_working": "Freeing «{folder}»…",
    "a_already_local": "This drive keeps a full local copy; the files are already here.",
    "a_too_big": "{size} does not fit in the {limit} cache.",
    "a_downloading": "Downloading {n} files ({size})…",
    "a_downloaded": "{n} files downloaded to the cache.",
    "w_title": "Add a cloud", "w_pick": "Which service do you want to connect?",
    "w_existing": "Another rclone remote that is already configured", "w_account": "Account",
    "w_connect": "Connect", "w_use": "Use this remote", "w_remote_pick": "Remote",
    "w_connecting": "Waiting for the login in your browser…",
    "w_connected": "Connected: «{remote}»", "w_fail": "Could not connect: {detail}",
    "w_google_help": "Google needs your own OAuth client ID (free, about 5 minutes). Create one and paste it here.",
    "w_proton_help": "Your credentials are only passed to rclone, which keeps them in its own config file.",
    "w_oauth_help": "A browser window will open so you can authorize rclone.",
    "w_open_guide": "Open the guide", "w_open_console": "Open Google Cloud Console",
    "w_err_required": "Fill in all the fields.",
    "w_err_folder_empty": "The folder for an on-demand mount must be empty: {path}",
    "w_err_exists": "{remote} is already configured in CloudTray.",
    "w_options": "Options", "w_name": "Name shown", "w_folder": "Local folder", "w_browse": "Browse…",
    "w_mode": "How do you want to use it?", "w_mode_mount_t": "On demand", "w_mode_sync_t": "Two-way sync",
    "w_mode_mount": "Recommended for big drives: files are downloaded when you open them, "
                    "with a size-limited cache.",
    "w_mode_sync": "A full local copy kept up to date. You can free space per folder later.",
    "w_cache": "Cache size", "w_interval": "Sync every",
    "w_install": "Installing", "w_installing": "Setting everything up…",
    "w_first_sync": "Downloading the initial copy (this can take a while)…",
    "w_done": "Done. CloudTray restarts to show the new cloud.",
    "transfers": "Transfers in progress", "downloading": "Downloading…", "tip_downloading": "downloading…",
    "n_dl_title": "Downloading {name}", "n_dl_done": "Downloaded: {name}", "eta_s": "{n} s left",
    "eta_m": "{n} min left", "per_second": "{size}/s",
    "r_button": "Remove this cloud…", "r_title": "Remove {name}",
    "r_body": "CloudTray will stop managing this cloud: its services, settings and caches are removed. "
              "The files in the cloud are NOT deleted.",
    "r_delete_local": "Also delete the local copy", "r_delete_local_hint": "In {path}. The copy in the cloud stays.",
    "r_disconnect": "Also disconnect the account from rclone", "r_disconnect_hint": "You would have to log in again to add it back.",
    "r_remove": "Remove", "r_cancel": "Cancel",
    "r_uploading": "Uploading pending changes…", "r_upload_failed": "Could not upload pending changes; nothing was removed.",
    "r_stopping": "Stopping services…", "r_cleaning": "Removing settings and caches…",
    "r_deleting_local": "Deleting the local copy…", "r_done": "«{name}» removed.",
    "w_hint_drive": "That drive is not available. Try again and pick a different drive. If the account is from a "
                    "school or company, its OneDrive may not be set up yet.",
    "w_f_client_id": "Client ID", "w_f_client_secret": "Client secret", "w_f_username": "Email / username",
    "w_f_password": "Password", "w_f_2fa": "2FA code (if enabled)",
}

ES = {
    "up_to_date": "Al día", "syncing": "Sincronizando…", "working": "Trabajando…", "paused": "Pausado",
    "last_error": "Error en la última pasada", "mounted": "Montado", "unmounted": "Desmontado",
    "freeing": "Liberando espacio…",
    "last_sync": "Última sincronización", "next_sync": "Próxima", "local_folder": "Carpeta local",
    "account": "Cuenta", "mode": "Modo", "downloaded": "Descargado en este equipo",
    "on_demand": "Bajo demanda · {path}",
    "cached_files": "Archivos ya descargados en este equipo",
    "cache_hint": "El resto de tu nube aparece en la carpeta pero se descarga al abrirlo. "
                  "Al llenarse la caché se liberan solos los archivos que llevas más tiempo sin usar.",
    "folders": "Carpetas", "folders_hint": "(marcada = copia en este equipo)",
    "recent_changes": "Últimos cambios", "no_changes": "Sin cambios recientes",
    "no_cached": "Todavía no has abierto ningún archivo", "sync_every": "Sincronizar cada",
    "sync_now": "Sincronizar ahora", "pause": "Pausar", "resume": "Reanudar", "open_folder": "Abrir carpeta",
    "on_web": "En la web", "free_space": "Liberar espacio", "restart_mount": "Reiniciar montaje",
    "in_progress": "en curso…", "paused_next": "Pausada", "files": "{n} archivos",
    "used_of": "{used} usados de {total}", "cache_of": "{used} de {limit} de caché", "offline": "sin conexión",
    "partial": "parcial, {got} de {size}", "starting": "Iniciando…",
    "minutes": "{n} minutos", "hour": "1 hora",
    "ago_secs": "hace unos segundos", "ago_min": "hace {n} min", "ago_h": "hace {n} h", "ago_d": "hace {n} d",
    "in_lt_min": "en menos de 1 min", "in_min": "en {n} min", "in_h": "en {n} h",
    "show_panel": "Mostrar panel", "sync_all": "Sincronizar todo ahora", "open_named": "Abrir carpeta {name}",
    "log_named": "Ver registro de {name}", "quit": "Salir",
    "tip_syncing": "sincronizando…", "tip_error": "error", "tip_paused": "pausado", "tip_ok": "al día",
    "tip_mounted": "montado", "tip_unmounted": "desmontado", "tip_working": "trabajando…",
    "n_fail_title": "{name}: falló la sincronización",
    "n_fail_body": "Puede ser falta de internet u otro error. Mira el registro para más detalle.",
    "n_mass_title": "{name}: borrado masivo detenido",
    "n_mass_body": "Se iban a borrar demasiados archivos de golpe (más del {pct}%). No se aplicó nada. "
                   "Revisa el registro antes de continuar.",
    "n_conflict_title": "{name}: hubo conflictos",
    "n_conflict_body": "Un archivo cambió en los dos lados. Se conservó el más reciente y la otra versión "
                       "quedó con el sufijo .conflict.",
    "n_done": "Sincronización completada", "n_freed": "Espacio liberado",
    "q_free_title": "Liberar espacio",
    "q_free_body": "Se quitarán de este equipo los archivos descargados de {name}. Siguen en tu nube y se "
                   "vuelven a bajar al abrirlos.\n\nSe reinicia el montaje (unos segundos). ¿Continuar?",
    "q_keep": "Se descargará «{folder}» ({size}) a este equipo y se mantendrá sincronizada.\n\n¿Continuar?",
    "q_release": "Se borrará la copia de «{folder}» de este equipo para liberar {size}.\n\n"
                 "Antes de borrar se verifica que todo está completo en la nube, y la carpeta deja de "
                 "sincronizarse (borrarla aquí ya no la borra en la nube).\n\n¿Continuar?",
    "f_upload": "[1/4] Subiendo cambios pendientes…", "f_verify": "[2/4] Verificando que todo está en la nube…",
    "f_exclude": "[3/4] Excluyendo de la sincronización…", "f_free": "[4/4] Liberando espacio local…",
    "f_released": "Listo: «{folder}» ahora está solo en la nube.",
    "f_k1": "[1/2] Quitando la exclusión…", "f_k2": "[2/2] Descargando «{folder}»…",
    "f_kept": "Listo: «{folder}» está en este equipo y se mantiene sincronizada.",
    "f_busy": "Hay otra operación en curso", "f_missing": "La carpeta no existe en este equipo",
    "f_space": "No hay espacio suficiente", "f_bad": "Nombre de carpeta no válido",
    "no_drives": "No hay nubes configuradas.\nEjecuta «cloudtray init» y edita ~/.config/cloudtray/config.toml.",
    "failed_with": "No se pudo completar ({detail})",
    "add_cloud": "Agregar nube…",
    "a_not_managed": "{path} no está dentro de una carpeta de CloudTray",
    "a_mount_free": "Esta nube es bajo demanda: los archivos descargados se quitan solos cuando se llena la "
                    "caché, o usa «Liberar espacio» en el panel.",
    "a_top_level": "Solo se pueden liberar carpetas de primer nivel de una nube sincronizada.",
    "a_working": "Liberando «{folder}»…",
    "a_already_local": "Esta nube mantiene una copia local completa; los archivos ya están aquí.",
    "a_too_big": "{size} no caben en la caché de {limit}.",
    "a_downloading": "Descargando {n} archivos ({size})…",
    "a_downloaded": "{n} archivos descargados a la caché.",
    "w_title": "Agregar una nube", "w_pick": "¿Qué servicio quieres conectar?",
    "w_existing": "Otro remoto de rclone ya configurado", "w_account": "Cuenta",
    "w_connect": "Conectar", "w_use": "Usar este remoto", "w_remote_pick": "Remoto",
    "w_connecting": "Esperando el inicio de sesión en tu navegador…",
    "w_connected": "Conectado: «{remote}»", "w_fail": "No se pudo conectar: {detail}",
    "w_google_help": "Google exige tu propio Client ID de OAuth (gratis, unos 5 minutos). Créalo y pégalo aquí.",
    "w_proton_help": "Tus credenciales solo se pasan a rclone, que las guarda en su propio archivo de configuración.",
    "w_oauth_help": "Se abrirá una ventana del navegador para autorizar a rclone.",
    "w_open_guide": "Abrir la guía", "w_open_console": "Abrir Google Cloud Console",
    "w_err_required": "Completa todos los campos.",
    "w_err_folder_empty": "La carpeta de un montaje bajo demanda debe estar vacía: {path}",
    "w_err_exists": "{remote} ya está configurado en CloudTray.",
    "w_options": "Opciones", "w_name": "Nombre a mostrar", "w_folder": "Carpeta local", "w_browse": "Examinar…",
    "w_mode": "¿Cómo quieres usarla?", "w_mode_mount_t": "Bajo demanda", "w_mode_sync_t": "Sincronización en dos sentidos",
    "w_mode_mount": "Recomendado para nubes grandes: los archivos se descargan al abrirlos, "
                    "con una caché de tamaño limitado.",
    "w_mode_sync": "Una copia local completa siempre al día. Después puedes "
                   "liberar espacio por carpeta.",
    "w_cache": "Tamaño de la caché", "w_interval": "Sincronizar cada",
    "w_install": "Instalando", "w_installing": "Configurando todo…",
    "w_first_sync": "Descargando la copia inicial (puede tardar)…",
    "w_done": "Listo. CloudTray se reinicia para mostrar la nueva nube.",
    "transfers": "Transferencias en curso", "downloading": "Descargando…", "tip_downloading": "descargando…",
    "n_dl_title": "Descargando {name}", "n_dl_done": "Descargado: {name}", "eta_s": "faltan {n} s",
    "eta_m": "faltan {n} min", "per_second": "{size}/s",
    "r_button": "Quitar esta nube…", "r_title": "Quitar {name}",
    "r_body": "CloudTray dejará de gestionar esta nube: se eliminan sus servicios, ajustes y cachés. "
              "Los archivos que están en la nube NO se borran.",
    "r_delete_local": "Borrar también la copia local", "r_delete_local_hint": "En {path}. La copia en la nube se queda.",
    "r_disconnect": "Desconectar también la cuenta de rclone", "r_disconnect_hint": "Tendrías que iniciar sesión otra vez para volver a agregarla.",
    "r_remove": "Quitar", "r_cancel": "Cancelar",
    "r_uploading": "Subiendo cambios pendientes…", "r_upload_failed": "No se pudieron subir los cambios pendientes; no se quitó nada.",
    "r_stopping": "Deteniendo servicios…", "r_cleaning": "Quitando ajustes y cachés…",
    "r_deleting_local": "Borrando la copia local…", "r_done": "«{name}» quitada.",
    "w_hint_drive": "Esa unidad no está disponible. Vuelve a intentarlo y elige otra unidad. Si la cuenta es de un "
                    "colegio, universidad o empresa, puede que su OneDrive aún no esté activado.",
    "w_f_client_id": "Client ID", "w_f_client_secret": "Client secret", "w_f_username": "Correo / usuario",
    "w_f_password": "Contraseña", "w_f_2fa": "Código 2FA (si lo tienes activado)",
}


def language():
    loc = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return "es" if loc.lower().startswith("es") else "en"


_TABLE = ES if language() == "es" else EN


def t(key, **kw):
    s = _TABLE.get(key) or EN.get(key, key)
    return s.format(**kw) if kw else s
