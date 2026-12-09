#!/usr/bin/env python3
"""Remove a Trident installation, its shortcuts and its uninstall entry.

Also removes what an install from before the rename left behind (Nexarch names), including the
"Cute Chess - Nexarch Remake" shortcuts that the old uninstaller missed.
"""
import argparse
import os
import shutil
import sys
from pathlib import Path


def remove(path):
    try:
        if path.is_symlink() or path.is_file():
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path)
    except FileNotFoundError:
        pass
    except Exception as exc:
        print(f"could not remove {path}: {exc}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--keep-data", action="store_true")
    args = ap.parse_args()
    prefix = Path(args.prefix).expanduser()
    if not args.yes:
        answer = input(f"Remove Trident from {prefix}? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            print("Cancelled.")
            return
    home = Path.home()
    remove(prefix)
    names = ("Trident", "Nexarch")  # current name first, then the name before the rename
    if os.name == "nt":
        try:
            import winreg
            for name in names:
                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{name}")
                except Exception:
                    pass
        except Exception:
            pass
        for folder in (Path(os.environ.get("USERPROFILE", str(home))) / "Desktop",
                       Path(os.environ.get("APPDATA", str(home))) / "Microsoft" / "Windows" / "Start Menu" / "Programs"):
            for name in names:
                remove(folder / f"Cute Chess - {name} Remake.lnk")
                remove(folder / f"{name}.lnk")
    elif sys.platform == "darwin":
        for name in names:
            remove(home / "Applications" / f"Cute Chess - {name} Remake.app")
            remove(home / "Applications" / f"{name}.app")
            remove(home / "Desktop" / f"{name}.command")
    else:
        for name in (n.lower() for n in names):
            remove(home / ".local" / "share" / "applications" / f"{name}.desktop")
            remove(home / ".local" / "share" / "applications" / f"{name}-uninstall.desktop")
            remove(home / "Desktop" / f"{name}.desktop")
    if not args.keep_data:
        for name in (n.lower() for n in names):
            remove(home / ".config" / name)
            remove(home / ".local" / "share" / name / "games.jsonl")
    print("Trident removed.")


if __name__ == "__main__":
    main()
