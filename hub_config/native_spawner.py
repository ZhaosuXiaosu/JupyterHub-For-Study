"""JupyterHub spawner for shared-user workspaces."""

import asyncio
import os
import signal
import socket
import subprocess
from pathlib import Path

from jupyterhub.spawner import Spawner
from traitlets import Unicode


class SharedCondaSpawner(Spawner):
    """Run all user servers as the current OS user with separate directories."""

    conda_prefix = Unicode(
        os.environ.get("CONDA_PREFIX", ""),
        config=True,
        help="Conda environment shared by all Jupyter servers",
    )
    workspaces_root = Unicode(
        "",
        config=True,
        help="Root directory containing per-user workspaces",
    )
    runtime_root = Unicode(
        "",
        config=True,
        help="Directory for per-user Jupyter configuration and runtime data",
    )

    def _free_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    def _safe_username(self):
        username = self.user.name
        if not username or username in {".", ".."} or "/" in username or "\\" in username:
            raise RuntimeError(f"Unsafe username: {username!r}")
        return username

    def _paths(self):
        username = self._safe_username()
        workspaces = Path(self.workspaces_root).expanduser().resolve()
        user_workspace = workspaces / username
        admin_workspace = workspaces / username
        user_workspace.mkdir(parents=True, exist_ok=True)

        if self.user.admin:
            notebook_dir = workspaces
            home_dir = admin_workspace
        else:
            notebook_dir = user_workspace
            home_dir = user_workspace

        runtime_root = Path(self.runtime_root).expanduser().resolve()
        user_runtime = runtime_root / "users" / username
        paths = {
            "notebook_dir": notebook_dir,
            "home_dir": home_dir,
            "config_dir": user_runtime / "config",
            "data_dir": user_runtime / "data",
            "runtime_dir": user_runtime / "runtime",
            "ipython_dir": user_runtime / "ipython",
            "matplotlib_dir": user_runtime / "matplotlib",
            "lab_settings_dir": user_runtime / "lab-settings",
        }
        for key, path in paths.items():
            if key != "notebook_dir":
                path.mkdir(parents=True, exist_ok=True)
        return paths

    async def start(self):
        conda_prefix = Path(self.conda_prefix).expanduser().resolve()
        singleuser = conda_prefix / "bin" / "jupyterhub-singleuser"
        if not singleuser.is_file():
            raise RuntimeError(f"jupyterhub-singleuser not found: {singleuser}")

        paths = self._paths()
        self.ip = "127.0.0.1"
        self.port = self._free_port()

        env = self.get_env()
        env["HOME"] = str(paths["home_dir"])
        env["CONDA_PREFIX"] = str(conda_prefix)
        env["CONDA_DEFAULT_ENV"] = conda_prefix.name
        env["CONDA_SHLVL"] = "1"
        env["CONDA_PYTHON_EXE"] = str(conda_prefix / "bin" / "python")
        env["PATH"] = f"{conda_prefix / 'bin'}:{env.get('PATH', os.environ.get('PATH', ''))}"
        env["JUPYTER_CONFIG_DIR"] = str(paths["config_dir"])
        env["JUPYTER_DATA_DIR"] = str(paths["data_dir"])
        env["JUPYTER_RUNTIME_DIR"] = str(paths["runtime_dir"])
        env["IPYTHONDIR"] = str(paths["ipython_dir"])
        env["MPLCONFIGDIR"] = str(paths["matplotlib_dir"])
        env["JUPYTERLAB_SETTINGS_DIR"] = str(paths["lab_settings_dir"])

        cmd = [
            str(singleuser),
            "--ip=127.0.0.1",
            f"--port={self.port}",
            f"--ServerApp.base_url={self.server.base_url}",
            f"--ServerApp.notebook_dir={paths['notebook_dir']}",
            "--ServerApp.default_url=/lab",
        ]

        self.log.info(
            "Starting %s in %s with Conda environment %s",
            self.user.name,
            paths["notebook_dir"],
            conda_prefix,
        )
        self.proc = subprocess.Popen(
            cmd,
            env=env,
            cwd=paths["notebook_dir"],
            start_new_session=True,
        )
        return self.ip, self.port

    def poll(self):
        if not hasattr(self, "proc") or self.proc is None:
            return 0
        return self.proc.poll()

    async def stop(self, now=False):
        if not hasattr(self, "proc") or self.proc is None:
            return
        if self.proc.poll() is not None:
            return
        sig = signal.SIGKILL if now else signal.SIGTERM
        try:
            os.killpg(self.proc.pid, sig)
        except ProcessLookupError:
            return
        if not now:
            try:
                await asyncio.to_thread(self.proc.wait, 10)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
