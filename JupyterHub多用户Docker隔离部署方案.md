# JupyterHub 多用户 Docker 隔离部署方案

## 摘要

在独立项目目录中新建一套 JupyterHub 部署，不修改现有 JupyterLab 目录中的
Notebook。

整体架构采用 JupyterHub、DockerSpawner 和 NativeAuthenticator：

- JupyterHub 负责统一登录、用户注册、管理员审核和服务路由。
- DockerSpawner 为每个用户创建独立 Docker 容器。
- 每个用户拥有独立、持久化的 Home Volume。
- 用户可以在自己的容器中创建独立 Conda 环境。
- 现有外部 HTTPS 隧道继续作为公网入口。

这套方案是目前同时满足“多用户登录、注册审核、Docker 隔离、独立环境、独立工作区”的最小实现。进一步简化通常需要放弃 Docker 隔离或取消多用户审核。

## 部署位置

所有项目文件统一放在项目根目录：

```text
<PROJECT_ROOT>
```

建议的目录结构：

```text
JupyterHub/
├── docker-compose.yml
├── .env
├── .env.example
├── jupyterhub/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── jupyterhub_config.py
├── user-image/
│   ├── Dockerfile
│   └── start-user.sh
├── scripts/
│   ├── init.sh
│   ├── start.sh
│   ├── stop.sh
│   ├── status.sh
│   ├── backup.sh
│   └── restore.sh
└── backups/
```

当前 `JupyterLab` 目录只保留本方案文档和原有课程资料，不迁移、不复制、不删除任何 Notebook。

## 资源规划

### Docker Desktop

- 内存上限：6 GB。
- CPU 上限：4 vCPU。
- 虚拟磁盘上限：40 GB。

Docker Desktop 的磁盘上限表示虚拟磁盘最多可以增长到多大，不会在安装时一次性占用 40 GB。实际空间会随着镜像、用户环境和文件写入逐步增长。

### 用户容器

- 每用户内存：1.5 GB。
- 每用户 CPU：2 vCPU。
- 最大同时在线用户：3 人。
- 闲置停止时间：60 分钟。

Hub、代理服务和三个用户容器预计总共占用约 5.5 GB 内存，因此给 Docker Desktop 分配 6 GB 比较合适。

建议对磁盘使用设置约 20 GB/用户的软告警阈值。Docker Desktop Volume 没有可靠的硬容量配额，因此需要定期检查磁盘占用并执行备份。

## 用户认证与审核

使用 `NativeAuthenticator` 提供用户名和密码登录：

1. 用户打开公网 HTTPS 地址。
2. 用户在注册页面自行创建账号。
3. 新账号进入待审核状态，不能启动服务器。
4. 管理员通过 `/hub/admin` 批准或拒绝账号。
5. 审核通过后，用户首次启动时获得独立容器和空工作区。

安全规则：

- 密码至少 10 位。
- 拒绝常见弱密码。
- 普通用户不能访问管理员页面。
- 首次部署创建 `admin` 管理员账号。
- 管理员初始密码随机生成，保存为权限 `0600` 的文件。
- 管理员首次登录后应修改初始密码。
- 用户忘记密码时由管理员重置。

## 用户容器与工作区

用户镜像基于 `minimal-notebook`，只提供：

- Python
- Conda
- JupyterLab
- 终端

初始镜像不预装 pandas 等课程包，用户可以在自己的 Conda 环境中按需安装。

每个用户对应一个独立 Docker 容器和独立命名卷：

```text
容器名称：jupyterhub-user-<username>
持久化卷：jupyterhub-user-<username>
挂载位置：/home/jovyan
工作目录：/home/jovyan/work
Conda 目录：/home/jovyan/.conda
```

新用户的工作区 `/home/jovyan/work` 初始为空。

用户自行创建 Conda 环境的示例：

```bash
conda create -n myenv python=3.12 ipykernel
conda activate myenv
python -m ipykernel install --user --name myenv --display-name "My Env"
```

Conda 环境、安装的包、包缓存和 Jupyter Kernel 都保存在持久化卷中。用户停止服务器后，运行容器会被删除，但再次启动时工作文件和 Conda 环境仍然存在。

## Docker 隔离边界

- 每个用户运行在独立容器中。
- 每个容器只挂载自己的持久化卷。
- 用户无法读取其他用户的 Home Volume。
- 用户容器不挂载 Docker Socket。
- Docker Socket 只提供给受信任的 JupyterHub 服务。
- 停止容器不会删除用户卷。
- 删除用户前必须先归档该用户的持久化卷。

## 网络与外部接入

最终正式模式：

```text
JupyterHub 监听：127.0.0.1:8888
公网入口：https://<PUBLIC_HOST>/hub/
管理入口：https://<PUBLIC_HOST>/hub/admin
用户 Lab：/user/<username>/lab
```

宿主机只绑定回环地址，不直接向局域网开放 `8888`。局域网用户统一使用外部
HTTPS 地址。

正式模式配置要求：

- 启用 Secure Cookie。
- 设置正确的公网 HTTPS URL。
- 信任外部隧道或本地反向代理传来的 Host 和协议头。
- 保留 WebSocket，确保终端和 Kernel 正常工作。
- 外部隧道继续映射本机 `8888`。

## 测试与正式切换

若现有 JupyterLab 占用了 `127.0.0.1:8888`，测试阶段不能占用这个端口。

### 第一阶段：本地测试

- JupyterHub 临时绑定 `127.0.0.1:8890`。
- 不修改外部隧道当前配置。
- 不停止当前 JupyterLab。
- 测试模式临时使用本机 HTTP 和 `Secure Cookie = false`。
- 只允许本机访问，不向局域网开放测试端口。

在 `8890` 上完成以下测试：

- 管理员登录。
- 用户注册和审核。
- 用户容器启动。
- JupyterLab 页面、终端和 Kernel。
- 文件与 Conda 环境持久化。
- 多用户文件隔离。
- 3 人并发限制。
- 第 4 个用户的容量不足提示。
- 闲置服务器自动停止。

### 第二阶段：正式切换

用户确认 Hub 可用后：

1. 停止当前占用 `8888` 的单用户 JupyterLab。
2. 将 JupyterHub 监听端口改为 `127.0.0.1:8888`。
3. 将公网地址改为现有 HTTPS 地址。
4. 启用 Secure Cookie。
5. 关闭测试模式。
6. 重启 JupyterHub 和代理服务。
7. 验证公网登录、终端和 Kernel。

启动脚本应拒绝以下正式配置：

- 正式模式仍使用 HTTP。
- 正式模式仍保留测试 Cookie。
- 未配置公网 HTTPS URL。
- 端口仍为测试端口。

## JupyterHub 配置重点

核心服务包括：

- `hub`：JupyterHub 主服务。
- `proxy`：`configurable-http-proxy` 服务。
- 用户容器：由 DockerSpawner 动态创建，不写死在 Compose 中。

建议配置：

```text
active_server_limit = 3
concurrent_spawn_limit = 2
idle timeout = 3600 秒
memory limit = 1.5 GB/user
cpu limit = 2/user
```

JupyterHub 和用户容器应处于同一个 Docker 网络，使代理服务可以直接访问用户容器。宿主机不对局域网暴露用户容器端口。

## 运维脚本

### `start.sh`

- 检查 Docker Desktop 是否已启动。
- 检查端口占用。
- 检查 `.env` 配置。
- 检查正式模式与测试模式是否匹配。
- 构建或启动 JupyterHub。
- 等待健康检查通过。

### `stop.sh`

- 停止 Hub 和代理服务。
- 默认不删除用户容器卷。

### `status.sh`

- 显示 Compose 服务状态。
- 显示健康检查结果。
- 显示当前用户容器。
- 显示主要资源的占用情况。

### `backup.sh`

- 将每个用户持久化卷打包到 `backups/`。
- 备份文件名包含用户名和时间。
- 不把密码、Cookie 密钥和代理令牌放进用户数据备份。

### `restore.sh`

- 从指定备份恢复用户卷。
- 恢复前要求停止对应用户服务器。
- 恢复前创建当前卷的临时归档。

## 验收标准

- 公网 HTTPS 登录正常。
- JupyterLab 静态资源加载正常。
- 终端和 Kernel 的 WebSocket 连接正常。
- 未审核用户不能启动服务器。
- 审核通过的用户拥有独立容器和空工作区。
- 用户之间无法看到彼此的文件。
- 用户创建的 Conda 环境和 Kernel 在容器重建后仍然存在。
- 最多允许 3 个用户服务器同时运行。
- 第 4 个用户得到明确提示，而不是卡死。
- 闲置服务器能够自动停止并释放并发名额。
- Docker、外部隧道或宿主机重启后可以恢复服务。
- 备份和恢复流程经过实际测试。

## 已知限制

- 该方案适合小规模教学或团队使用，不适合作为高可用生产服务器。
- 宿主机必须保持联网和唤醒，且外部隧道在线。
- 外部隧道不可用时，公网和局域网入口都不可用。
- Docker Desktop 虚拟磁盘会动态增长，但仍需监控实际占用。
- 首次构建基础镜像和安装 Conda 包需要下载依赖。
- 现有课程 Notebook 不会自动进入新用户工作区。

## 实施前提

- 允许在项目根目录创建和写入项目文件。
- 安装并启动 Docker Desktop。
- 准备现有 HTTPS 公网地址。
- 在正式切换前，继续保留当前 `8888` JupyterLab 服务。
