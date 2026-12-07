# JupyterHub 共享 Conda 环境部署

该项目使用宿主机进程运行 JupyterHub，不使用 Docker、Colima 或其他虚拟机。
每位注册用户获得独立的 Jupyter 工作目录、配置目录和运行目录；所有用户服务器
统一使用启动项目时激活的 `JupyterLab` Conda 环境。

## 重要边界

所有 Jupyter 服务器都以当前 macOS 用户运行，没有操作系统级隔离。用户可以
通过 JupyterLab Terminal 访问其他目录；此方案只提供目录和 Jupyter 配置的
逻辑分离，不提供安全隔离。

管理员默认工作目录为：

```text
workspaces/
```

普通用户默认工作目录为：

```text
workspaces/<username>
```

因此管理员可在 JupyterLab 文件浏览器和 Terminal 中查看所有用户目录。

## 首次部署

```bash
git clone git@github.com:ZhaosuXiaosu/JupyterHub-For-Study.git
cd JupyterHub-For-Study
./scripts/init.sh
./scripts/start.sh
```

初始化会把 JupyterHub 安装到当前 `JupyterLab` Conda 环境，并在项目中安装
`configurable-http-proxy`。账号系统使用项目内置的 SQLite 和 PBKDF2，
不依赖 NativeAuthenticator。首次部署前请根据本机环境修改 `.env` 中的
`CONDA_BASE` 和公网地址。

测试入口为：

```text
https://your-domain.example/hub/login
https://your-domain.example/hub/admin-register
https://your-domain.example/hub/admin
```

项目固定监听本机 `127.0.0.1:8888`。外部 HTTPS 隧道应将公网请求转发到该
端口。

管理员和普通用户统一从 `/hub/login` 登录。登录页始终显示普通用户注册入口；
`/hub/admin-register` 只在系统不存在管理员时显示。第一个成功注册的管理员
账号会立即生效，注册成功后登录页不再显示管理员注册入口，该页面也永久失效。

## 用户与目录

- 用户通过 `/hub/register` 注册，注册后需要管理员在
  `/hub/approvals` 批准。
- 新用户第一次启动服务器后，系统自动创建 `workspaces/<username>`。
- Kernel 和 Terminal 的 `python`、`jupyter`、`conda` 均指向 `JupyterLab`
  Conda 环境。
- Jupyter 配置、数据、Kernel 和 Lab 设置按用户分别存放于 `runtime/users/`。

## 日常运维

```bash
./scripts/status.sh
./scripts/stop.sh
./scripts/start.sh
./scripts/backup.sh all
./scripts/backup.sh <username>
./scripts/restore.sh <username> backups/<stamp>/<username>.tar.gz
```

`backup.sh` 不包含 Cookie Secret、管理员密码或代理 Token。恢复前必须先停止
JupyterHub。

## 正式切换

```bash
./scripts/cutover.sh
```

脚本会停止现有服务、备份数据，并在 `127.0.0.1:8888` 重新启动。

