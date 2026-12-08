# Dolphin overlay plugin

Shows a small badge on files and folders inside CloudTray mounts:

| Badge | On a file | On a folder |
|---|---|---|
| green check | fully downloaded to this computer | (not used, see below) |
| blue half circle | partially downloaded (more than 256 KB; less is only a file manager peek) | at least one file inside is downloaded |
| purple arrow | kept offline: it is in the always-local copy | the folder, or one above it, is kept offline |
| orange shield | (not used) | this local folder has a finished backup in the cloud |
| blue document | a native Google document (0 bytes here, edited on the web) | (not used) |
| grey cloud | only in the cloud, downloaded when opened | nothing inside is downloaded |

Items outside CloudTray mounts get no badge. Sync drives are not marked: everything inside them is local.

A folder is never marked "complete": that would require listing the whole cloud, which uses the network and could
freeze the file manager. Folder badges only use what is already in the cache.

It reads rclone's cache metadata (`~/.cache/rclone/vfsMeta`), which lists the exact byte ranges present, so it is
correct on compressed filesystems (btrfs with compression, for example).

## Build and install

Requires `g++`, Qt 6 and KIO development files (`install.sh` installs them on Arch, Debian, Ubuntu and Fedora). CMake
is not needed: the Makefile asks `qmake6` where Qt lives.

```
make                       # builds build/cloudtray_overlay.so
make test ARGS="/path/in/a/mount/file.pdf"   # loads the plugin and prints its badges for the given paths
sudo make install                          # badges and context menu
cloudtray install-integration               # installs the badge icons and the mount list
```

Dolphin only searches the system plugin directory, hence `sudo`. Restart Dolphin afterwards. Badges refresh when the
folder is reloaded (F5).

The context menu plugin (`cloudtray_menu.so`) shows the CloudTray submenu only inside managed folders, with the
download options grouped under **Downloads** and the link options under **Links**. Without
it, `install-integration` falls back to a static menu that KDE shows everywhere.

## How Dolphin loads it

Dolphin discovers plugins in `kf6/overlayicon` with `KPluginMetaData::findPlugins`, opens each one with
`QPluginLoader::instance()` and casts the root object to `KOverlayIconPlugin`. So the plugin class must be the root
object (`Q_PLUGIN_METADATA(IID ... FILE ...)`). A plugin packaged with `K_PLUGIN_CLASS_WITH_JSON` (a `KPluginFactory`)
is loaded into memory but silently ignored. `make test` loads the plugin the same way Dolphin does.

To log every query, create `~/.local/state/cloudtray/overlay.debug`; the plugin then writes
`~/.local/state/cloudtray/overlay-debug.log`. Delete the file to turn it off.

The plugin is loaded by every KDE application that lists files, so it keeps to cheap local lookups and never uses the
network. Remove it with `sudo rm /usr/lib/qt6/plugins/kf6/overlayicon/cloudtray_overlay.so`.
