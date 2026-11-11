"""Windows service that supervises the agent process.

The service starts automatically with Windows and runs `python -m munshi_agent run`
as a child process, loading code from the version chosen by updater.select_code_path.
It restarts the child after a crash (with backoff) or after a staged update, and
stops it when the service stops. Running the agent as a child keeps a broken update
from taking the service down and lets rollback happen on the next start.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import servicemanager
import win32event
import win32service
import win32serviceutil

from . import updater
from .client import RESTART_EXIT_CODE
from .config import default_home

SERVICE_NAME = "MunshiAgent"


class MunshiAgentService(win32serviceutil.ServiceFramework):
    _svc_name_ = SERVICE_NAME
    _svc_display_name_ = "Munshi Connector Agent"
    _svc_description_ = "Connects this shop's POS database to Munshi cloud for read-only owner queries."

    def __init__(self, args):
        super().__init__(args)
        self._stop_event = win32event.CreateEvent(None, 0, 0, None)
        self._child: subprocess.Popen | None = None

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        win32event.SetEvent(self._stop_event)
        if self._child and self._child.poll() is None:
            self._child.terminate()

    def SvcDoRun(self):
        servicemanager.LogInfoMsg(f"{SERVICE_NAME} starting")
        home = default_home()
        base_path = str(Path(__file__).resolve().parents[1])
        backoff = 5
        while win32event.WaitForSingleObject(self._stop_event, 0) != win32event.WAIT_OBJECT_0:
            code_path = updater.select_code_path(home)
            env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(code_path) if code_path else None, base_path])))
            started = time.monotonic()
            self._child = subprocess.Popen([sys.executable, "-m", "munshi_agent", "run"], env=env, creationflags=subprocess.CREATE_NO_WINDOW)
            while self._child.poll() is None:
                if win32event.WaitForSingleObject(self._stop_event, 1000) == win32event.WAIT_OBJECT_0:
                    self._child.terminate()
                    self._child.wait(timeout=15)
                    return
            exit_code = self._child.returncode
            if exit_code == RESTART_EXIT_CODE:
                backoff = 5
                continue
            servicemanager.LogErrorMsg(f"{SERVICE_NAME} agent exited with code {exit_code}")
            backoff = 5 if time.monotonic() - started > 300 else min(backoff * 2, 300)
            win32event.WaitForSingleObject(self._stop_event, backoff * 1000)


def manage(action: str) -> int:
    if action == "install":
        win32serviceutil.InstallService(
            f"{__name__}.MunshiAgentService",
            SERVICE_NAME,
            MunshiAgentService._svc_display_name_,
            startType=win32service.SERVICE_AUTO_START,
            description=MunshiAgentService._svc_description_,
        )
        print(f"Installed {SERVICE_NAME} (starts automatically with Windows).")
    elif action == "start":
        win32serviceutil.StartService(SERVICE_NAME)
    elif action == "stop":
        win32serviceutil.StopService(SERVICE_NAME)
    elif action == "remove":
        win32serviceutil.RemoveService(SERVICE_NAME)
    return 0


if __name__ == "__main__":
    win32serviceutil.HandleCommandLine(MunshiAgentService)
