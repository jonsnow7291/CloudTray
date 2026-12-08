"""Create an rclone remote through `rclone config create --non-interactive`, answering its follow-up questions.

Some backends (OneDrive, Dropbox, Google Drive...) ask more questions after the browser login, such as the account
type or which drive to use. In non-interactive mode rclone prints each question as JSON and expects it to be
answered with `--continue --state ... --result ...`.
"""
import json
import os
import shutil
import signal

from PyQt6.QtCore import QObject, QProcess, pyqtSignal

# Questions that are safe to answer automatically.
AUTO = {"config_is_local": "true", "config_drive_ok": "true", "config_change_configuration": "false"}
# Questions where rclone's default is the right choice for a typical personal account.
USE_DEFAULT = {"config_type", "config_siteid", "config_site_url"}


def default_of(option):
    if option.get("DefaultStr") not in (None, ""):
        return str(option["DefaultStr"])
    value = option.get("Default")
    if isinstance(value, bool):
        return "true" if value else "false"
    return None if value in (None, "") else str(value)


def usable_drives(examples):
    """Drop the internal drives that personal OneDrive accounts list next to the real one: they do not work.

    They are marked "(personal)" like the real one but their ID starts with "b!". Work and school drives also use
    "b!" IDs, so those are kept and the user is asked.
    """
    def personal(e):
        return "(personal)" in str(e.get("Help", "")).lower()

    def internal(e):
        return personal(e) and str(e.get("Value", "")).startswith("b!")

    if not any(personal(e) and not internal(e) for e in examples):
        return examples
    return [e for e in examples if not internal(e)]


def auto_answer(question):
    """Return the answer for a question, or None when the user has to decide."""
    option = question.get("Option") or {}
    name = option.get("Name", "")
    if name in AUTO:
        return AUTO[name]
    if name in USE_DEFAULT:
        return default_of(option)
    if name == "config_driveid":
        # Picking the first drive blindly can select a school/company drive that does not work, so only
        # decide automatically when there is nothing to choose from.
        examples = usable_drives(option.get("Examples") or [])
        return str(examples[0]["Value"]) if len(examples) == 1 else None
    return None


def is_login_attempt(argv):
    """An rclone process started by this wizard: they wait for the browser and hold its fixed local port."""
    return (len(argv) > 3 and os.path.basename(argv[0]) == "rclone" and argv[1:3] == ["config", "create"]
            and "--non-interactive" in argv)


def stop_abandoned_logins(proc="/proc"):
    """Stop login attempts left running (window closed or tray restarted), which would block the next one."""
    for entry in os.listdir(proc):
        if not entry.isdigit():
            continue
        try:
            with open(f"{proc}/{entry}/cmdline", "rb") as f:
                argv = f.read().decode("utf-8", "replace").split("\0")
            if is_login_attempt(argv):
                os.kill(int(entry), signal.SIGTERM)
        except OSError:
            pass


class ConfigFlow(QObject):
    """Runs the create/continue loop. `ask(option)` must return a string or None (cancel)."""
    done = pyqtSignal(bool, str)

    def __init__(self, name, rtype, args, ask, parent=None):
        super().__init__(parent)
        self.name, self.rtype, self.args, self.ask = name, rtype, list(args), ask
        self.proc = None
        self.finished_flag = False

    def start(self):
        stop_abandoned_logins()
        self._run(["config", "create", self.name, self.rtype, *self.args, "--non-interactive"])

    def cancel(self):
        self.finished_flag = True
        if self.proc is not None and self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.kill()

    def _run(self, args):
        exe = shutil.which("rclone") or "rclone"
        self.proc = QProcess(self)
        self.proc.finished.connect(self._step_done)
        self.proc.start(exe, args)

    def _step_done(self, code, _status):
        if self.finished_flag:
            return
        out = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace").strip()
        err = bytes(self.proc.readAllStandardError()).decode("utf-8", "replace").strip()
        if code != 0:
            self._finish(False, (err or out or f"exit {code}").splitlines()[-1])
            return
        try:
            question = json.loads(out) if out else {}
        except ValueError:
            self._finish(False, out.splitlines()[-1] if out else "unexpected output from rclone")
            return
        if question.get("Error"):
            self._finish(False, question["Error"])
            return
        state = question.get("State", "")
        if not state:
            self._finish(True, "")
            return
        answer = auto_answer(question)
        if answer is None:
            option = question.get("Option") or {}
            if option.get("Name") == "config_driveid":
                option = dict(option, Examples=usable_drives(option.get("Examples") or []))
            answer = self.ask(option)
        if answer is None:
            self._finish(False, "cancelled")
            return
        self._run(["config", "create", self.name, self.rtype, "--continue", "--state", state,
                   "--result", answer, "--non-interactive"])

    def _finish(self, ok, detail):
        self.finished_flag = True
        self.done.emit(ok, detail)
