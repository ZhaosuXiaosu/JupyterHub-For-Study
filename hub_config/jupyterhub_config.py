"""Host-local JupyterHub configuration."""

import os
from pathlib import Path

c = get_config()


def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if required and not value:
        raise RuntimeError(f"Required environment variable {name} is not set")
    return value


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


mode = env("JUPYTERHUB_MODE", "test").strip().lower()
public_url = env("JUPYTERHUB_PUBLIC_URL", required=True).rstrip("/")
secure_cookie = env_bool("JUPYTERHUB_SECURE_COOKIE", mode == "production")
bind_address = env("JUPYTERHUB_BIND_ADDRESS", "127.0.0.1")
port = env("JUPYTERHUB_PORT", required=True)

if mode not in {"test", "production"}:
    raise RuntimeError(f"Unsupported JUPYTERHUB_MODE: {mode}")
if mode == "production" and not (public_url.startswith("https://") and secure_cookie):
    raise RuntimeError("Production mode requires an HTTPS public URL and secure cookies")
if mode == "test" and secure_cookie:
    raise RuntimeError("Test mode must not enable secure cookies")

project_root = Path(env("JUPYTERHUB_PROJECT_ROOT", required=True))
data_dir = Path(env("JUPYTERHUB_DATA_DIR", str(project_root / "data")))
secrets_dir = Path(env("JUPYTERHUB_SECRETS_DIR", str(project_root / "secrets")))
workspaces_root = Path(
    env("JUPYTERHUB_WORKSPACES_DIR", str(project_root / "workspaces"))
)
data_dir.mkdir(parents=True, exist_ok=True)
workspaces_root.mkdir(parents=True, exist_ok=True)

c.JupyterHub.bind_url = f"http://{bind_address}:{port}"
c.JupyterHub.hub_ip = "127.0.0.1"
c.JupyterHub.public_url = public_url
c.JupyterHub.base_url = "/"
c.JupyterHub.trusted_downstream_ips = ["127.0.0.1", "::1"]
c.JupyterHub.tornado_settings = {
    "cookie_options": {
        "httponly": True,
        "secure": secure_cookie,
        "samesite": "lax",
    }
}

c.JupyterHub.authenticator_class = "simple_auth.SimplePasswordAuthenticator"
c.JupyterHub.spawner_class = "native_spawner.SharedCondaSpawner"
c.JupyterHub.db_url = f"sqlite:///{data_dir / 'jupyterhub.sqlite'}"
c.JupyterHub.cookie_secret_file = str(secrets_dir / "cookie-secret")
c.JupyterHub.cookie_max_age_days = 14
c.JupyterHub.cleanup_servers = True
c.JupyterHub.active_server_limit = int(env("MAX_ACTIVE_USERS", "3"))

c.ConfigurableHTTPProxy.auth_token = env(
    "CONFIGPROXY_AUTH_TOKEN", required=True
)
c.ConfigurableHTTPProxy.command = env(
    "CONFIGURABLE_HTTP_PROXY_BIN", required=True
)

c.SimplePasswordAuthenticator.database_path = str(data_dir / "auth.sqlite")
c.Authenticator.any_allow_config = True
c.JupyterHub.template_paths = [
    str(project_root / "hub_config" / "templates"),
]

c.SharedCondaSpawner.conda_prefix = env("CONDA_PREFIX", required=True)
c.SharedCondaSpawner.workspaces_root = str(workspaces_root)
c.SharedCondaSpawner.runtime_root = str(project_root / "runtime")

