import tempfile
import unittest
from unittest import mock

from cloudtray import autosplit, config


class FakeBus:
    def __init__(self):
        self.open, self.opened = set(), []

    def windows(self):
        return ["org.kde.dolphin-1"]

    def call(self, _window, method, *args):
        if method == "isUrlOpen":
            return args[0] in self.open
        self.opened.append(args)
        self.open.update(args[0])
        return True


class AutoSplitTests(unittest.TestCase):
    def test_opens_once_when_entering_and_only_if_enabled(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "CONFIG_DIR", tmp):
            bus = FakeBus()
            watcher = autosplit.AutoSplit([("/m", tmp)], bus=bus)
            bus.open = {"file:///m"}
            watcher.check()
            self.assertEqual(bus.opened, [])  # off by default
            autosplit.set_enabled(True)
            watcher.check()
            watcher.check()
            self.assertEqual(len(bus.opened), 1)
            bus.open = {"file:///m"}  # the user closes the copy but stays inside
            watcher.check()
            self.assertEqual(len(bus.opened), 1)

    def test_folder_lists_are_sent_as_string_arrays(self):
        bus = autosplit.DolphinBus.__new__(autosplit.DolphinBus)
        bus.bus = mock.Mock()
        with mock.patch.object(autosplit.QDBusMessage, "createMethodCall") as create:
            bus.call("svc", "openDirectories", ["file:///a"], True)
        sent = create.return_value.setArguments.call_args.args[0]
        self.assertIsInstance(sent[0], autosplit.QDBusArgument)
        self.assertIs(sent[1], True)

    def test_no_calls_without_an_offline_copy(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(config, "CONFIG_DIR", tmp):
            autosplit.set_enabled(True)
            bus = mock.Mock()
            autosplit.AutoSplit([("/m", f"{tmp}/missing")], bus=bus).check()
            self.assertEqual(bus.mock_calls, [])
