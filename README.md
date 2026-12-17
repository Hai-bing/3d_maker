# 3D Maker

这是一个"文字生成 2D 图片，再由图片生成 3D 模型"的 Flask + Three.js 工程。

当前图片生成使用本地 ComfyUI + SDXL，3D 生成使用本地 Hunyuan3D 2.0。

## 项目结构

- `start.bat` 启动本机服务并打开页面。可选的 `register_protocol.bat` 注册当前用户的 `maker3d://start` 协议，供直接打开 HTML 时唤起服务。
- `platform/frontend/index.html` 保留单文件界面、Three.js 预览和模型下载。
- `platform/backend/app.py` 是 Flask 入口。`launch_backend.py` 管理后台启动，日志位于根目录 `work/`。
- `platform/backend/maker/` 中，`api.py` 处理请求和单进程 GPU 排队，`config.py` 读取配置，`storage.py` 管理生成文件和旧链接。
- `workflow.py` 构建 SDXL 节点图，`images.py` 提交和轮询任务，`comfyui_service.py` 负责本地服务就绪检查。
- `models.py` 释放显存并调度独立的 `hunyuan3d_worker.py` 进程。按北京时间日期、英文主体归档 PNG、工作流 JSON、GLB 和 STL。
- `platform/.venv/` 是启动器使用的 Python 环境。环境、权重和用户输出不随 Git 分发。

从根目录运行离线接口测试（模拟推理服务）：

```powershell
platform\.venv\Scripts\python.exe -m unittest discover -s platform/backend/tests -t platform/backend -v
```

## 1. 安装 ComfyUI 和 SDXL

先在本机安装 ComfyUI，并下载 SDXL Base 模型。将模型文件放到 ComfyUI 的 `models/checkpoints` 目录，例如：

```text
ComfyUI/models/checkpoints/sd_xl_base_1.0.safetensors
```

启动 ComfyUI，默认地址为：

```text
http://127.0.0.1:8188
```

启动后可以打开 `http://127.0.0.1:8188` 检查是否正常。

## 2. 配置后端

进入 `platform/backend`，复制 `.env.example` 为 `.env`。

重点配置：

```env
COMFYUI_URL=http://127.0.0.1:8188
COMFYUI_CHECKPOINT=sd_xl_base_1.0.safetensors
COMFYUI_WIDTH=1024
COMFYUI_HEIGHT=1024
HUNYUAN3D_MODEL=tencent/Hunyuan3D-2mini
HUNYUAN3D_STEPS=30
HUNYUAN3D_TEX=true
HUNYUAN3D_OCTREE_RES=256
```

Hunyuan3D 模型首次运行时会自动从 HuggingFace 下载权重（`tencent/Hunyuan3D-2mini`），也可配置本地路径。

## 3. 安装 Python 依赖并启动

ComfyUI 和混元推理各自使用独立环境。将 `COMFYUI_DIR`、`COMFYUI_PYTHON` 设为实际安装位置。另按 [Hunyuan3D-2](https://github.com/Tencent-Hunyuan/Hunyuan3D-2) 安装 hy3dgen 和对应的 CUDA 依赖，用 `HUNYUAN3D_PYTHON` 指向该环境。显存有限时先设 `HUNYUAN3D_TEX=false`。本地服务仅建议在可信设备上运行。

完成环境配置后可双击根目录 `start.bat`。手动安装及前台运行方式如下。

```powershell
cd platform
py -3.10 -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd backend
..\.venv\Scripts\python.exe app.py
```

浏览器打开：

```text
http://localhost:5000/
```

## 4. 接口

- `GET /api/health`：检查 Flask、ComfyUI 状态并返回混元模型配置。
- `POST /api/start-backend`：检查并在需要时启动本地 ComfyUI。
- `POST /api/generate-image`：提交文字，后端调用 ComfyUI SDXL 并返回本地图片 URL。
- `POST /api/generate-3d`：提交图片 URL，后端调用本地 Hunyuan3D 2.0 推理并返回 GLB 模型文件（同时导出 STL 供 3D 打印）。

### iOS 文字转 STL（移动 API v2）

启动 `start.bat`。App 可通过 SSH 隧道访问电脑的 `127.0.0.1:5000`，项目路径填写 Windows 上的仓库根目录。直连时使用 `http://电脑的局域网或Tailscale地址:5000`，需要 Flask 监听对应网卡，且手机能访问该端口。接口没有身份验证，请仅在可信网络使用，避免公网映射。

1. `GET /api/health` 检查 `mobile_api_version: 2` 和 `pure_stl_fast_mode: true`，`GET /api/system/gpu` 获取显卡信息。
2. `POST /api/jobs` 发送如下 JSON。每次新创作生成新 UUID，网络重试沿用原 UUID 和输入。参数值使用字符串，seed 用于 SDXL，steps 和 octree_resolution 用于混元。

```json
{"id":"518254fb-c09c-447e-a09e-dcb609cb02e8","kind":"stl","input":{"prompt":"一把木制椅子","steps":"30","octree_resolution":"256","seed":"42"}}
```

3. 新建返回 202，重复返回 200，ID 冲突返回 409，队列已满返回 429。每 2 秒轮询 `GET /api/jobs/<id>`，读取 `job.status`、`job.stage_label`。状态依次为 queued、running、succeeded，failed 时显示 `job.error` 并使用新 ID 重试。
4. 成功后用服务根地址拼接 `job.result.stl_url` 下载二进制 STL，交给 App 的 SceneKit 解析器。SSH 客户端可从 `platform/backend/static/generated/<文件名>.stl` 获取同一文件。`bounds` 记录网格原始跨度及三角面数，不代表实际打印尺寸。
5. 也可分别提交 `kind=image`（prompt 或 subject，可附 adjective）和 `kind=model`（prompt、image_url），后者保留网页的 GLB 和 STL 输出。

单进程模式下，网页与移动端共用 GPU 锁，移动任务上限为 8。任务记录位于 `work/mobile_jobs/jobs.sqlite3`。重启后中断的任务标为失败。当前未提供打印控制。

## 5. 当前图片工作流

后端自动提交标准 ComfyUI 工作流：

```text
CheckpointLoaderSimple
        ↓
CLIPTextEncode（正向提示词）
CLIPTextEncode（负向提示词）
        ↓
KSampler → VAEDecode → SaveImage
```

主体和修饰词权重分别为 1.4 和 1.1。角色类修饰词会解除对人脸和手的抑制。

## 6. 当前 3D 工作流

后端使用本地 Hunyuan3D 2.0 进行单图 3D 重建：

```text
输入图片 → rembg 去背景
    ↓
Hunyuan3D DiT Flow Matching → 形状生成
    ↓
Hunyuan3D Paint Pipeline → 纹理贴图（可选）
    ↓
导出 GLB + STL → 返回本地文件 URL
```

模型默认使用 `tencent/Hunyuan3D-2mini`（适合 8GB 显存），在 CUDA GPU 上推理。生成前会自动释放 ComfyUI 显存以避免 OOM。

## 7. 本地翻译模型（离线中译英）

中文提示词通过本地 `Helsinki-NLP/opus-mt-zh-en` 模型离线翻译，不依赖任何外部翻译 API，
避免网络波动导致语义错乱（如「椅子」生成「摩托车」）。

模型权重未入库（约 555MB），首次部署需手动下载到 `platform/backend/models/opus-mt-zh-en/`：

```bash
mkdir -p platform/backend/models
cd platform/backend/models
mkdir -p opus-mt-zh-en && cd opus-mt-zh-en
# 通过国内镜像下载（国内环境推荐；海外可把 hf-mirror.com 换成 huggingface.co）
BASE="https://hf-mirror.com/Helsinki-NLP/opus-mt-zh-en/resolve/main"
for f in config.json generation_config.json tokenizer_config.json vocab.json source.spm target.spm pytorch_model.bin; do
  curl -sL "$BASE/$f" -o "$f"
done
```

原模型是旧格式 `pytorch_model.bin`，需转成 `safetensors` 才能被新版 transformers + torch<2.6 安全加载：

```bash
cd platform/backend
../.venv/Scripts/python.exe -c "import torch; from safetensors.torch import save_file; s=torch.load('models/opus-mt-zh-en/pytorch_model.bin', map_location='cpu', weights_only=True); save_file({k:v.clone() for k,v in s.items()}, 'models/opus-mt-zh-en/model.safetensors')"

```

下载并转换完成后，`models/opus-mt-zh-en/` 下应包含：`config.json`、`model.safetensors`、`source.spm`、`target.spm`、`vocab.json`、`tokenizer_config.json`、`generation_config.json`。

