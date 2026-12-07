"""Registration and administrator approval handlers."""

import html

from jupyterhub.auth import Authenticator
from jupyterhub.handlers import BaseHandler
from jupyterhub.handlers.login import LoginHandler
from jupyterhub.utils import url_path_join
from tornado import web
from traitlets import Unicode

from password_store import PasswordStore


def page_shell(title, body, xsrf_token, hub_base_url):
    escaped_title = html.escape(title)
    escaped_xsrf = html.escape(xsrf_token)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escaped_title}</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 760px;
           margin: 3rem auto; padding: 0 1rem; color: #222; }}
    input, button {{ font: inherit; padding: .6rem; margin: .35rem 0; }}
    input {{ width: 100%; box-sizing: border-box; }}
    button {{ cursor: pointer; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ border-bottom: 1px solid #ddd; padding: .55rem;
              text-align: left; }}
    .status {{ font-weight: 600; }}
    .error {{ color: #b00020; }}
  </style>
</head>
<body>
  <input type="hidden" name="_xsrf" value="{escaped_xsrf}">
  <h1>{escaped_title}</h1>
  {body}
  <p><a href="{html.escape(hub_base_url)}login">返回登录</a> ·
     <a href="{html.escape(hub_base_url)}register">注册账号</a> ·
     <a href="{html.escape(hub_base_url)}admin-register">首次管理员注册</a> ·
     <a href="{html.escape(hub_base_url)}approvals">用户审批</a></p>
</body>
</html>"""


class SimplePasswordAuthenticator(Authenticator):
    database_path = Unicode("", config=True)

    @property
    def store(self):
        if not self.database_path:
            raise RuntimeError("database_path is not configured")
        return PasswordStore(self.database_path)

    def check_allowed(self, username, authentication=None):
        return self.store.user_exists(username)

    async def authenticate(self, handler, data):
        username = (data.get("username") or "").strip().lower()
        password = data.get("password") or ""
        if not username or not password:
            return None
        if not self.store.authenticate(username, password):
            return None
        return {
            "name": username,
            "admin": self.store.is_admin(username),
        }

    def is_admin(self, handler, authentication):
        return self.store.is_admin(authentication["name"])

    def is_authorized(self, handler, user):
        username = getattr(user, "name", None)
        if username is None and isinstance(user, dict):
            username = user.get("name")
        if not username:
            return False
        return self.store.is_authorized(username)

    def get_handlers(self, app):
        return [
            (r"/login", UnifiedLoginHandler),
            (r"/admin-register", FirstAdminHandler),
            (r"/register", RegisterHandler),
            (r"/approvals", ApprovalHandler),
        ]


class UnifiedLoginHandler(LoginHandler):
    def _render(self, login_error=None, username=None, **kwargs):
        kwargs.update(
            {
                "admin_exists": self.authenticator.store.has_admin(),
                "register_url": url_path_join(self.hub.base_url, "register"),
                "admin_register_url": url_path_join(
                    self.hub.base_url, "admin-register"
                ),
            }
        )
        return super()._render(
            login_error=login_error,
            username=username,
            **kwargs,
        )

    def get_next_url(self, user=None, default=None):
        if user is not None and user.admin:
            return url_path_join(self.hub.base_url, "admin")
        return super().get_next_url(user, default)


class FirstAdminHandler(BaseHandler):
    def render_page(self, error="", status=200):
        if self.authenticator.store.has_admin():
            self.set_status(410)
            body = "<p>管理员账号已经完成一次性注册，不能再次创建。</p>"
            self.finish(
                page_shell(
                    "管理员初始化已完成",
                    body,
                    self.xsrf_token.decode(),
                    self.hub.base_url,
                )
            )
            return

        xsrf_token = html.escape(self.xsrf_token.decode())
        body = ""
        if error:
            body += f'<p class="error">{html.escape(error)}</p>'
        body += f"""
        <p>此页面仅在系统没有管理员时开放。第一个成功注册的账号将永久成为
           管理员，并立即完成审批。</p>
        <form method="post">
          <input type="hidden" name="_xsrf" value="{xsrf_token}">
          <label>管理员用户名</label>
          <input name="username" autocomplete="username" required>
          <label>密码（至少 10 位）</label>
          <input type="password" name="password"
                 autocomplete="new-password" required>
          <label>确认密码</label>
          <input type="password" name="confirm_password"
                 autocomplete="new-password" required>
          <button type="submit">注册为管理员</button>
        </form>
        """
        self.set_status(status)
        self.finish(
            page_shell(
                "首次管理员注册",
                body,
                self.xsrf_token.decode(),
                self.hub.base_url,
            )
        )

    async def get(self):
        self.render_page()

    async def post(self):
        username = (self.get_body_argument("username", "") or "").strip().lower()
        password = self.get_body_argument("password", "")
        confirm_password = self.get_body_argument("confirm_password", "")
        if password != confirm_password:
            self.render_page("两次输入的密码不一致", 400)
            return
        try:
            claimed = self.authenticator.store.claim_admin(username, password)
        except ValueError as exc:
            self.render_page(str(exc), 400)
            return
        if not claimed:
            self.render_page("", 410)
            return
        self.redirect(f"{self.hub.base_url}login?admin_registered=1")


class RegisterHandler(BaseHandler):
    def render_page(self, error="", status=200):
        xsrf_token = self.xsrf_token.decode("utf-8")
        body = ""
        if error:
            body += f'<p class="error">{html.escape(error)}</p>'
        body += f"""
        <form method="post">
          <input type="hidden" name="_xsrf" value="{html.escape(xsrf_token)}">
          <label>用户名（小写字母、数字、点、下划线或连字符）</label>
          <input name="username" autocomplete="username" required>
          <label>密码（至少 10 位）</label>
          <input type="password" name="password"
                 autocomplete="new-password" required>
          <label>确认密码</label>
          <input type="password" name="confirm_password"
                 autocomplete="new-password" required>
          <button type="submit">提交注册申请</button>
        </form>
        <p>注册后需要管理员在“用户审批”页面批准。</p>
        """
        self.set_status(status)
        self.finish(page_shell("注册账号", body, xsrf_token, self.hub.base_url))

    async def get(self):
        self.render_page()

    async def post(self):
        username = (self.get_body_argument("username", "") or "").strip().lower()
        password = self.get_body_argument("password", "")
        confirm_password = self.get_body_argument("confirm_password", "")
        if password != confirm_password:
            self.render_page("两次输入的密码不一致", 400)
            return
        try:
            self.authenticator.store.register(username, password)
        except ValueError as exc:
            self.render_page(str(exc), 400)
            return
        self.redirect(f"{self.hub.base_url}login?registered=1")


class ApprovalHandler(BaseHandler):
    @web.authenticated
    async def get(self):
        if not self.current_user.admin:
            raise web.HTTPError(403)
        xsrf_token = html.escape(self.xsrf_token.decode())
        rows = []
        for user in self.authenticator.store.list_users():
            username = html.escape(user["username"])
            status = html.escape(user["status"])
            if user["is_admin"]:
                buttons = "管理员"
            else:
                buttons = f"""
                  <form method="post" style="display:inline">
                    <input type="hidden" name="_xsrf" value="{xsrf_token}">
                    <input type="hidden" name="username" value="{username}">
                    <button name="action" value="approve">批准</button>
                    <button name="action" value="reject">拒绝</button>
                  </form>
                """
            rows.append(
                f"<tr><td>{username}</td><td class='status'>{status}</td>"
                f"<td>{html.escape(user['created_at'])}</td>"
                f"<td>{buttons}</td></tr>"
            )
        body = """
        <table>
          <thead><tr><th>用户</th><th>状态</th><th>注册时间</th>
          <th>操作</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
        """.format(
            rows="".join(rows) or "<tr><td colspan='4'>暂无注册用户</td></tr>"
        )
        self.finish(
            page_shell(
                "用户审批",
                body,
                self.xsrf_token.decode(),
                self.hub.base_url,
            )
        )

    @web.authenticated
    async def post(self):
        if not self.current_user.admin:
            raise web.HTTPError(403)
        username = self.get_body_argument("username", "")
        action = self.get_body_argument("action", "")
        status_map = {"approve": "approved", "reject": "rejected"}
        if action not in status_map:
            raise web.HTTPError(400)
        try:
            self.authenticator.store.set_status(username, status_map[action])
        except ValueError:
            raise web.HTTPError(404)
        self.redirect(f"{self.hub.base_url}approvals")

