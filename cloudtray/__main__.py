import argparse
import sys

from . import __version__, config, folders, units


def _find(drives, ident):
    for d in drives:
        if d.id == ident or d.name == ident:
            return d
    names = ", ".join(d.id for d in drives) or "(none)"
    raise SystemExit(f"unknown drive {ident!r}; configured: {names}")


def _backup(args):
    from . import actions, backup
    drives = config.load()
    try:
        if args.action == "list":
            for b in backup.load():
                print(f"{b.id}\t{b.source}\t{b.destination}")
        elif not args.target:
            raise backup.BackupError("missing folder or backup name")
        elif args.action == "add":
            remote = args.remote or next((d.remote for d in drives if d.mode == "mount"), None)
            if not remote:
                raise backup.BackupError("say which cloud with --remote")
            print(backup.add(args.target, remote, drives).id)
        elif args.action == "restore":
            b = backup.find(args.target)
            if not args.to:
                raise backup.BackupError("say where with --to")
            flags = next((d.rclone_flags for d in drives if d.remote == b.remote), [])
            backup.restore(b, args.to, flags)
        elif args.action == "run":
            b = backup.find(args.target)
            flags = next((d.rclone_flags for d in drives if d.remote == b.remote), [])
            try:
                backup.run(b, flags)
            except backup.BackupError as e:
                from . import errors
                reason = errors.last_problem(b.log)
                actions.notify("CloudTray", f"{reason}\n{e}" if reason else str(e), critical=True)
                raise
        else:
            backup.remove(backup.find(args.target))
    except backup.BackupError as e:
        print(e)
        return 1
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cloudtray", description="Tray panel for rclone mounts and syncs")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("init", help="write an example config file")
    sub.add_parser("install-units", help="create and enable the systemd user units")
    sub.add_parser("uninstall-units", help="disable and remove the systemd user units")
    fs = sub.add_parser("first-sync", help="download the initial copy of a sync drive and start its timer")
    fs.add_argument("drive")
    fo = sub.add_parser("folder", help="keep a folder on this computer or leave it cloud-only")
    fo.add_argument("drive")
    fo.add_argument("action", choices=["keep", "release"])
    fo.add_argument("name")
    bk = sub.add_parser("backup", help="one-way backups with versions: add, run, list, remove")
    bk.add_argument("action", choices=["add", "run", "list", "remove", "restore"])
    bk.add_argument("target", nargs="?", help="folder to add, or backup name")
    bk.add_argument("--to", help="folder to restore into")
    bk.add_argument("--remote", help="cloud to back up to, e.g. gdrive: (default: the first mounted one)")
    ac = sub.add_parser("action", help="file manager action on one or more paths")
    ac.add_argument("action", choices=["free", "download", "convert", "replace", "link", "share", "offline", "open-offline", "web", "backup", "show"])
    ac.add_argument("paths", nargs="+")
    ac.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    rm = sub.add_parser("remove", help="stop managing a cloud (files in the cloud are never deleted)")
    rm.add_argument("drive")
    rm.add_argument("--delete-local", action="store_true", help="also delete the local copy / mount folder")
    rm.add_argument("--complete", action="store_true",
                    help="also its offline copies, backups, local folders and login (files in the cloud are kept)")
    rm.add_argument("--delete-remote", action="store_true", help="also delete the rclone remote (the login)")
    rm.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    sub.add_parser("install-integration", help="add the CloudTray submenu to Dolphin / KDE")
    sub.add_parser("uninstall-integration", help="remove the Dolphin / KDE submenu")
    args = ap.parse_args(argv)

    if args.cmd == "backup":
        return _backup(args)
    if args.cmd == "action":
        from . import actions
        actions.run(args.action, args.paths, assume_yes=args.yes)
    elif args.cmd == "remove":
        from . import removal
        d = _find(config.load(), args.drive)
        if not args.yes and input(f"Remove {d.name} from CloudTray? Files in the cloud are kept. [y/N] ").lower() != "y":
            return 1
        try:
            if args.complete:
                removal.remove_completely(d)
            else:
                removal.remove(d, args.delete_local, args.delete_remote, say=lambda m: print(m, flush=True))
        except removal.RemovalError as e:
            print(str(e), flush=True)
            return 1
    elif args.cmd == "install-integration":
        from . import integration
        print("installed " + integration.install())
    elif args.cmd == "uninstall-integration":
        from . import integration
        print("removed" if integration.uninstall() else "nothing to remove")
    elif args.cmd == "init":
        created = config.write_example()
        print(("created " if created else "already exists: ") + config.CONFIG_FILE)
    elif args.cmd == "install-units":
        units.install(config.load())
        from . import backup
        backup.rewrite_units()
    elif args.cmd == "uninstall-units":
        units.uninstall(config.load())
    elif args.cmd == "first-sync":
        units.first_sync(_find(config.load(), args.drive))
    elif args.cmd == "folder":
        try:
            folders.run(_find(config.load(), args.drive), args.action, args.name, say=lambda m: print(m, flush=True))
        except folders.FolderError as e:
            print(str(e), flush=True)
            return 1
    else:
        from .ui import main as run_tray
        return run_tray()
    return 0


if __name__ == "__main__":
    sys.exit(main())
