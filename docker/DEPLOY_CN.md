# Lingrong Docker 镜像构建与部署手册

本文档用于把当前代码构建成可交付的 Docker 镜像，并交给其他服务器部署。命令默认在项目根目录执行，即 `C:\Users\sz966\bisheng`。

## 1. 交付内容

推荐交付一个发布目录，目录结构如下：

```text
lingrong-YYYYMMDD-HHmm/
  .env
  DEPLOY_CN.md
  灵融部署说明文档.md
  docker-compose.yml
  docker-compose.deploy.yml
  install-offline.sh
  images/
    lingrong-app-images.tar
    lingrong-all-images.tar
    images.txt
    app-images.txt
    all-images.txt
  lingrong/
  mysql/conf/
  nginx/
  redis/
```

`lingrong-app-images.tar` 只包含前端和后端镜像，适合已有基础组件的版本升级。`lingrong-all-images.tar` 包含前端、后端以及 MySQL、Redis、Elasticsearch、Milvus、MinIO、etcd 等基础组件镜像，只在首次离线部署时需要。`install-offline.sh` 也兼容旧文件名 `bisheng-all-images.tar`。

## 2. 构建完整镜像包

先确认本机已安装 Docker Desktop，并能正常执行 `docker compose version`。

后续版本升级默认只构建并导出应用镜像：

```powershell
.\docker\build-release.ps1
```

脚本会完成以下工作：

1. 构建后端镜像 `lingrong-backend:<时间戳>`。
2. 构建前端镜像 `lingrong-frontend:<时间戳>`。
3. 默认只导出前后端应用镜像。
4. 生成 `deploy-package\lingrong-<时间戳>` 发布目录。
5. 导出应用升级包 `images\lingrong-app-images.tar`。

首次离线部署需要连同基础组件镜像一起交付，执行：

```powershell
.\docker\build-release.ps1 -IncludeBaseImages
```

此时会额外导出完整镜像包 `images\lingrong-all-images.tar`，其中包含 MySQL、Redis、Elasticsearch、Milvus、MinIO、etcd 等基础组件镜像。

如需指定镜像标签：

```powershell
.\docker\build-release.ps1 `
  -Version 20260525 `
  -BackendImage registry.example.com/lingrong-backend:20260525 `
  -FrontendImage registry.example.com/lingrong-frontend:20260525
```

如果只想生成发布目录和镜像清单，不重新构建、不导出镜像：

```powershell
.\docker\build-release.ps1 -SkipBuild -SkipSave
```

## 3. 在线部署方式

如果目标服务器可以访问镜像仓库，推荐把前后端镜像推送到仓库：

```powershell
docker login registry.example.com
docker push registry.example.com/lingrong-backend:20260525
docker push registry.example.com/lingrong-frontend:20260525
```

将发布目录上传到服务器：

```powershell
scp -r deploy-package\lingrong-20260525 user@server:/opt/
```

在服务器上修改 `/opt/lingrong-20260525/.env`，确保镜像名与仓库地址一致：

```dotenv
LINGRONG_BACKEND_IMAGE=registry.example.com/lingrong-backend:20260525
LINGRONG_FRONTEND_IMAGE=registry.example.com/lingrong-frontend:20260525
LINGRONG_CONFIG_DIRECTORY=lingrong
LINGRONG_DATA_DIRECTORY=data/lingrong
DOCKER_VOLUME_DIRECTORY=.
```

启动：

```bash
cd /opt/lingrong-20260525
docker compose --env-file .env \
  -f docker-compose.yml \
  -f docker-compose.deploy.yml \
  -p lingrong up -d
```

## 4. 离线部署方式

如果目标服务器不能访问外网或镜像仓库，直接上传完整发布目录：

```powershell
scp -r deploy-package\lingrong-20260525 user@server:/opt/
```

在服务器上执行：

```bash
cd /opt/lingrong-20260525
chmod +x install-offline.sh
./install-offline.sh
```

脚本会自动导入 `images/lingrong-app-images.tar` 或 `images/lingrong-all-images.tar`，再启动 compose 服务。如果用户拿到的是旧文件名 `bisheng-all-images.tar`，把文件放到 `images/` 目录下后同样可以执行 `./install-offline.sh`。

也可以手动执行：

```bash
cd /opt/lingrong-20260525
docker load -i images/lingrong-all-images.tar
mkdir -p data/lingrong data/es data/milvus data/milvus-etcd data/milvus-minio data/redis mysql/data
docker compose --env-file .env \
  -f docker-compose.yml \
  -f docker-compose.deploy.yml \
  -p lingrong up -d
```

## 5. 服务器要求

最低建议配置：

- Linux x86_64
- Docker Engine 24 或更新版本
- Docker Compose v2
- CPU 8 核或以上
- 内存 24 GB 或以上
- 磁盘 100 GB 或以上，生产环境按数据量扩容

端口：

- `3001`：前端访问入口，必须开放
- `7860`：后端 API，调试时可开放，生产建议只在内网或网关后访问
- `3307`、`6379`、`9200`、`19530`、`9100`、`9101`：数据库、中间件和对象存储端口，生产环境建议不对公网开放

访问地址：

```text
http://服务器IP:3001
```

## 6. 日常运维命令

查看服务状态：

```bash
docker compose --env-file .env \
  -f docker-compose.yml \
  -f docker-compose.deploy.yml \
  -p lingrong ps
```

查看日志：

```bash
docker compose --env-file .env \
  -f docker-compose.yml \
  -f docker-compose.deploy.yml \
  -p lingrong logs -f backend
```

停止服务：

```bash
docker compose --env-file .env \
  -f docker-compose.yml \
  -f docker-compose.deploy.yml \
  -p lingrong down
```

升级版本：

1. 上传新的发布目录或新的镜像包。
2. 更新 `.env` 中的前后端镜像标签。
3. 离线环境执行 `docker load -i images/lingrong-app-images.tar`；首次部署才需要 `lingrong-all-images.tar`。
4. 执行 `docker compose ... up -d`。

## 7. 注意事项

- 不要把本机 `docker\data` 或 `docker\mysql\data` 目录直接交付给别人部署，这些目录是运行数据，不是安装包。
- 首次离线部署使用 `.\docker\build-release.ps1 -IncludeBaseImages` 生成完整包；后续升级使用默认命令生成应用包即可。
- 如需迁移已有数据，应分别做 MySQL dump、MinIO 数据迁移、Milvus/Elasticsearch 数据迁移。
- 修改 MySQL root 密码时，需要同步修改 `lingrong/config/config.yaml` 中的数据库连接配置。
- 生产环境建议把 `.env`、`config.yaml` 中的默认密码替换为强密码。
