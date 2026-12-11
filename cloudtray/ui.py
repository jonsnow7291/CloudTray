"""Qt tray icon and status panel. The pieces live in their own modules; this one keeps the old names."""
from .mountpanel import MountPanel
from .removeui import RemoveDialog, RemoveMixin
from .syncpanel import SyncPanel
from .transfers import TransferMonitor
from .widgets import Section, asset_icon, badge, scrollable
from .window import ProblemBanner, Switcher, Window, main

__all__ = ["MountPanel", "RemoveDialog", "RemoveMixin", "SyncPanel", "TransferMonitor", "Section", "asset_icon",
           "badge", "scrollable", "ProblemBanner", "Switcher", "Window", "main"]
