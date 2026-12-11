# CloudTray

A small system tray panel for [rclone](https://rclone.org) on Linux. It manages cloud drives in two ways and shows
their state in one window:

- **Mount** (on demand): the whole drive appears in a folder, files are downloaded when you open them, and a
  size-limited cache keeps what you use. Good for large drives you don't want duplicated on disk.
- **Sync** (two-way copy): a local copy kept in sync every N minutes with `rclone bisync`, with **per-folder
  control**: mark a folder as *cloud-only* to free its local space without deleting it from the cloud.

Written for Google Drive and Proton Drive, but any rclone remote that supports mounting or bisync should work.

![Status badges in Dolphin](docs/img/dolphin-iconos.png)

<p>
  <img src="docs/img/panel.png" alt="The panel of a cloud, in a light theme" width="48%">
  <img src="docs/img/panel-oscuro.png" alt="The same panel in a dark theme with an orange accent color" width="48%">
</p>
<p>
  <img src="docs/img/dolphin-menu.png" alt="Context menu" width="52%">
  <img src="docs/img/respaldos.png" alt="The Backups tab" width="44%">
</p>

## Features

- **Tray icon** that wears a badge on the cloud when something is syncing, paused or needs attention, and a right-click
  menu: the panel, sync or pause everything, each cloud (open its folder, open it on the web, its log) and Settings.
- **One card per thing**, in the colors of your desktop theme (light or dark) and its accent color, with soft hover and
  keyboard-focus states and gentle animations (`CLOUDTRAY_NO_ANIMATION=1` turns the motion off).
- Mount drives: how much of the cache is used, which files are already downloaded (and which only partially), free
  the cache with one click.
- **Activity** names the file that changed, with an icon for its type (image, video, audio, document, sheet, slides,
  code, archive; anything else gets a general file icon).
- Sync drives: last and next run, local size, account usage, recent changes (new, changed, deleted), pause / resume,
  change the interval, sync now.
- Per-folder **keep on this computer / cloud-only** toggle. Before a folder is removed locally, CloudTray uploads
  pending changes and verifies that everything is in the cloud.
- Mount drives show **download progress**: a Transfers section in the panel (file, progress bar, speed, time left) and,
  for transfers that last more than a couple of seconds, a desktop notification with a progress bar. The data comes from
  rclone's remote-control API, which each mount exposes on a unix socket inside your runtime directory.
- **Errors…** sits in the header of the activity list with a red number of how many errors there have been, so you
  know without opening it.
- Safety: sync runs abort if more than a configurable percentage of files would be deleted at once.
- Warns when you need to **sign in again** (with a reconnect button) or when a drive has not worked for a while, and
  repeats the warning every 4 hours while it lasts.
- Desktop notifications for failures, conflicts and aborted mass deletes.
- Syncs **queue up**: one runs at a time, however many folders you have.
- A **Backups** tab with one card per backup: its state, its own actions and its own "back up after saving" switch.
- On Google Drive, a **Trash** view to search and restore deleted files.
- Everything runs as `systemd --user` units; closing the tray icon does not stop syncing.
- English and Spanish (follows your locale; the installer too).

## Requirements

- Linux with systemd, a system tray (KDE Plasma, GNOME with AppIndicator extension, etc.)
- `rclone` (1.66 or newer recommended), `fuse3` for mounts
- Python 3.11+ and PyQt6

On Arch: `sudo pacman -S rclone fuse3 python-pyqt6 qt6-svg`

## Install

Download or clone the project and, from its folder:

```
bash install.sh
```

It installs missing dependencies (asking first), the application, autostart and, on KDE, the Dolphin menu and badges.
Run it again to update; `bash install.sh --uninstall` removes it (your folders and the cloud are not touched). Messages
follow your language (English or Spanish). An Arch package recipe is in `packaging/PKGBUILD`.

## Setup

1. Create the rclone remotes you want (`rclone config`). For Google Drive, create your own OAuth client ID — see
   [docs/google-client-id.md](docs/google-client-id.md).
2. Write the example config and edit it:
   ```
   cloudtray init
   $EDITOR ~/.config/cloudtray/config.toml
   ```
3. Install the systemd units. Mount drives start right away:
   ```
   cloudtray install-units
   ```
4. For each `sync` drive, download the initial copy once (this also starts its timer):
   ```
   cloudtray first-sync proton
   ```
5. Start the tray (add `packaging/cloudtray.desktop` to your autostart to launch it at login):
   ```
   cloudtray
   ```

A mount drive's local folder must be empty before mounting.

## Configuration

`~/.config/cloudtray/config.toml`, one `[[drive]]` table per cloud:

| Key | Applies to | Meaning |
|---|---|---|
| `name` | all | Label shown in the panel |
| `remote` | all | rclone remote name, e.g. `gdrive:` |
| `mode` | all | `mount` or `sync` |
| `local` | all | Local folder (`~` is expanded) |
| `web` | all | URL opened by the "On the web" button |
| `note` | all | Optional text shown after the account usage |
| `rclone_flags` | all | Extra rclone flags, as a list |
| `cache_size` | mount | Max local cache, e.g. `5G` |
| `interval` | sync | Minutes between runs (changeable from the panel) |
| `compare` | sync | `--compare` value for bisync (default `size,modtime`) |
| `max_delete` | sync | Abort if a run would delete more than this % |

Units are generated from this file; after editing it run `cloudtray install-units` again.

## Backups

The **Backups** tab, a right click on a folder in Dolphin (or `cloudtray backup add ~/folder`) copies a folder one way, daily, to
`CloudTray/<computer>/<name>/current`. Replaced or deleted files move to `versions/<date_time>/` and are kept
30 days. In Dolphin, folders with a finished backup show an **orange shield**. `node_modules`, Python environments, caches and temporary files are skipped.

## Cloud-only folders

For a sync drive, deleting a file in the local folder also deletes it in the cloud. To free space *without* deleting
from the cloud, untick the folder in the panel, or:

```
cloudtray folder proton release "Folder name"   # remove the local copy, keep it in the cloud
cloudtray folder proton keep    "Folder name"   # download it again and keep it in sync
```

Excluded folders are listed in `~/.config/cloudtray/<drive>.filters`. Changing the exclusions makes bisync rebuild its
baseline (`--resync`); CloudTray does this for you.

Only top-level folders can be toggled. Files at the root of the drive are always kept locally.

## Dolphin badges (KDE)

`cloudtray install-integration` adds a **CloudTray** submenu to Dolphin's context menu. An optional plugin adds badges that
show whether each file of a mount is downloaded, partial or cloud-only; see [plugin/README.md](plugin/README.md).

## Removing a cloud

From **Settings → Clouds → Remove…** (the gear button). Or from a terminal:

```
cloudtray remove proton                    # stop managing it, keep the local copy
cloudtray remove proton --delete-local     # also delete the local copy (pending changes are uploaded first)
cloudtray remove proton --delete-remote    # also delete the rclone login
```

Removing a cloud deletes its systemd units, its entry in `config.toml`, its exclusions, logs and caches. **Remove completely** (`--complete`) also removes its
offline copies, scheduled backups, local folders and login. **Files in the cloud are never deleted.** The rclone remote is kept unless you ask for `--delete-remote`.

On Google Drive the menu has **View on the web**. The Dolphin menu has a **Links** submenu with **Copy link (private)** (permissions unchanged) and **Share with anyone who has the
link**, which asks before making it public.

Use the mount when online and the copy when offline: Dolphin gets an **(offline)** shortcut in its side panel and an
**Open offline copy** menu entry.

**Remove from this PC** on something kept offline also removes its local copy, after uploading pending changes: just that file or subfolder, or the whole folder if that is what you marked.

Optional (in **Settings**, off by default): entering the drive in Dolphin opens a split view with the
local copy.

**Make available offline** on a folder of a mount keeps a copy in `<mount folder>-offline/`, synced both ways every 15
minutes. It appears in the **Offline** view (the button next to "On demand") of its drive, where it can be removed. Google documents are not copied. The folder gets a
`.cloudtray-offline` file that must stay: without it rclone aborts when every file changed. In Dolphin, items kept offline show a **purple arrow**.

Native Google documents (Docs, Sheets, Slides) show up in a mount as 0-byte files and cannot be opened. With the
Dolphin plugin, **Convert to an editable copy** creates a real Office file next to them; the original is unchanged and
the two are independent from then on. **Convert and replace** keeps a single file: the original goes to the Drive
trash, and its link, sharing, comments and history do not carry over.

## Encrypted backups

Tick **Encrypt before uploading** when creating a backup: contents and names are uploaded scrambled (`rclone crypt`).
**Without the password they cannot be recovered.** In the panel, **Open copy** asks for a folder and recovers the files
there (`cloudtray backup restore <name> --to <folder>`). On another computer, use **Recover an encrypted backup…**.

## Sync on save

Backups have the same checkbox in the **Backups** tab: a minute after saving, at most every 5 minutes.

A checkbox on every sync, off by default: a few seconds after something changes in the local folder a run starts. Needs
the tray running; changes made in the cloud still arrive with the timer.

## Settings, pause and speed

The gear button opens **Settings**, with its categories on the left:

- **Clouds**: **Settings…** changes a cloud's name and, for on-demand ones, its cache size and folder; **Remove…** takes it
  out; **Add cloud…** opens the wizard.
- **General**: language (the Dolphin menu follows it) and a speed limit.
- **Dolphin**: the split view, and what each icon means.
- **About**: version, links, the versions of your system to copy into a bug report (no personal data), credits and license.

The tray menu has **Pause all syncs and backups**.

**Errors…**, in the header of each cloud's activity (or recent changes), shows what failed in plain words plus the
technical message, with a button to copy it without personal data. The red number next to it is how many there have
been.

## The tray icon

The cloud next to your clock shows how things are: nothing extra when all is well, arrows while something syncs, bars
when everything is paused and a mark when something needs your attention. Right click it for the menu.

<p>
  <img src="docs/img/bandeja-estados.png" alt="The four states of the tray icon" width="26%">
  <img src="docs/img/bandeja-menu.png" alt="The tray menu" width="24%">
</p>

If your desktop has no system tray (GNOME without the AppIndicator extension, for example), CloudTray keeps its window
open, tells you why, and closing the window ends the program. On Plasma, if you ever lose the icon: right click the
tray → *Configure System Tray…* → *Entries* → CloudTray → *Always shown*.

## Limitations

- `rclone bisync` is still marked beta upstream. Keep backups of anything you cannot lose.
- The Proton Drive backend in rclone is not an official Proton API and can break when Proton changes its service.
- Google Drive: Google Docs/Sheets/Slides are exported as `.docx`/`.xlsx`/`.pptx` in mount mode and skipped in sync
  mode. Shortcuts to folders are followed in mount mode; Drive does not announce changes made inside them, so CloudTray
  refreshes their listing every 5 minutes. To hide them, add `rclone_flags = ["--drive-skip-shortcuts"]` to the drive.
- A mount needs internet for files that are not cached.
- Mount drives show cache usage by reading rclone's cache directory (`~/.cache/rclone/vfs`).

## Development

```
python -m unittest discover -s tests
python -m cloudtray            # run from the source tree
```

Set `CLOUDTRAY_CONFIG_DIR`, `CLOUDTRAY_STATE_DIR` and `CLOUDTRAY_CACHE_DIR` to try it without touching your real setup.
`python tools/screenshots.py` redraws the screenshots of this page with sample data. How the code is organized:
[CONTRIBUTING.md](CONTRIBUTING.md).

## Contributing

Fork the repository and open a pull request. Setup and rules: [CONTRIBUTING.md](CONTRIBUTING.md).

## Disclaimer

CloudTray is an independent project. It is not affiliated with or endorsed by Google, Microsoft, Dropbox, Proton or the rclone project.
Product names are trademarks of their respective owners and are used only to describe compatibility. The one-color
icons of Google Drive, OneDrive, Dropbox and Proton Drive come from [Simple Icons](https://simpleicons.org) (CC0) and only
say which service a cloud is; CloudTray paints them in the colors of your theme.

Changes per version: [CHANGELOG.md](CHANGELOG.md).

## License

MIT, see [LICENSE](LICENSE).
