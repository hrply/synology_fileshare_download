# 项目概览

## 项目名称
群晖 FileStation 分享链接解析器

## 项目目的
这是一个用于解析群晖 NAS FileStation 分享链接并自动生成下载命令的 Python 工具。该工具能够自动处理密码验证、获取 cookie、解析文件列表，并生成带有效认证参数的 wget 下载命令。

## 核心功能
1. **自动登录认证**：通过模拟浏览器行为，自动完成密码验证并获取有效的 `sharing_sid` cookie
2. **多种文件列表获取方式**：
   - 自动尝试多种 API 参数组合
   - 支持从浏览器复制 Response 和 Fetch 进行解析
3. **智能参数生成**：为每个文件生成唯一的 `noCache` 时间戳和正确的 `dlink` 编码
4. **文件过滤**：支持跳过已下载的文件和不需要的文件
5. **后台下载支持**：生成 `wget -b` 后台下载命令，适合 SSH 环境下的长时间下载
6. **手动 Cookie 支持**：支持通过命令行手动传入 cookie，避免重复认证
7. **工作流管理**：支持多轮下载，自动追踪已下载文件

## 技术栈
- **语言**：Python 3.10+
- **主要库**：
  - `requests`：HTTP 请求处理
  - `urllib.parse`：URL 编码和解析
- **外部依赖**：需安装 `requests` 库（见安装说明）

---

## 文件清单

| 文件名 | 描述 |
|--------|------|
| `synology_downloader.py` | 核心下载器 Python 脚本 |
| `download_workflow.sh` | 交互式下载工作流脚本 |
| `download.sh` | 生成的 wget 命令文件（自动生成） |
| `download.sh` | 用户选择文件后生成的下载脚本 |
| `files_all.list` | 所有文件列表（自动生成） |
| `files_downloaded.list` | 已下载文件记录 |
| `files_ignore.list` | 忽略文件列表（用户手动创建） |
| `cookie.txt` | 保存的 cookie |
| `entry.cgi.txt` | 浏览器复制的 API 响应（可选） |
| `wget-log` | 下载日志文件（后台下载时自动生成） |
| `AGENTS.md` | 本文档 |

---

## 安装说明

### 环境要求
- Python 3.10 或更高版本
- wget 命令行工具
- 网络连接（能够访问群晖 NAS）

### 安装依赖
```bash
pip install requests
```

---

## 使用说明

### 推荐工作流（使用 download_workflow.sh）

#### 首次运行
```bash
./download_workflow.sh
```
1. 提示输入分享链接和密码
2. 自动获取文件列表并保存到 `files_all.list`
3. 保存 cookie 到 `cookie.txt`
4. 显示待下载文件列表
5. 用户选择要下载的文件
6. 生成下载命令到 `download.sh`
7. 记录到 `files_downloaded.list`

#### 后续运行
```bash
./download_workflow.sh
```
- 自动读取 `files_all.list`
- 排除 `files_ignore.list` 和 `files_downloaded.list` 中的文件
- 显示待下载文件列表
- 用户选择文件后生成下载命令

#### 执行下载
```bash
chmod +x download.sh
./download.sh
```

---

### 高级用法

#### 方式一：从浏览器复制 API 响应（推荐用于解决参数问题）

当自动获取文件列表失败时，可以从浏览器复制 API 响应：

1. 在浏览器打开分享链接，输入密码进入
2. 按 F12 → Network 标签
3. 刷新页面，找到 `entry.cgi` 请求
4. 右键 → **Copy** → **Copy response**
5. 右键 → **Copy** → **Copy as fetch**
6. 创建 `entry.cgi.txt`，粘贴内容：

```
#Response:
(粘贴 Copy response 的内容)
#Fetch:
(粘贴 Copy as fetch 的内容)
```

7. 运行脚本，会自动解析

#### 方式二：直接使用 Python 脚本
```bash
python3 synology_downloader.py "分享链接" "密码"
```

#### 方式三：使用手动 Cookie
```bash
python3 synology_downloader.py "分享链接" "密码" "sharing_sid=YOUR_COOKIE"
```

---

### 文件过滤说明

#### files_ignore.list
手动创建此文件，每行一个文件名，会在显示待下载列表时排除：

```bash
# files_ignore.list 示例
MD5.txt
MD5-win.exe
不需要的文件.pdf
```

#### files_downloaded.list
自动记录已下载的文件，下次运行自动跳过。

---

### 查看下载进度
```bash
# 查看最新的下载日志
tail -f wget-log

# 或者查看所有下载进程
ps aux | grep wget
```

### 停止下载
```bash
# 停止所有下载
pkill wget

# 停止特定进程
kill <PID>
```

---

## 技术细节

### API 使用说明

#### 1. 登录认证 API
- **端点**：`/sharing/webapi/entry.cgi/SYNO.Core.Sharing.Login`
- **方法**：POST
- **参数**：
  - `api=SYNO.Core.Sharing.Login`
  - `method=login`
  - `version=1`
  - `sharing_id="%22{sharing_id}%22"`（需要 URL 编码和引号）
  - `password="%22{password}%22"`（需要 URL 编码和引号）

#### 2. 文件列表 API
- **端点**：`/sharing/webapi/entry.cgi`
- **方法**：POST
- **参数**：
  - `api=SYNO.FolderSharing.List`
  - `method=list`
  - `version=2`
  - `folder_path="%22{path}%22"`（需要 URL 编码）
  - `_sharing_id="%22{sharing_id}%22"`
  - `offset=0`
  - `limit=1000`
  - `sort_by=%22name%22`
  - `sort_direction=%22ASC%22`
  - `action=%22enum%22`
  - `additional`（不同 DSM 版本参数不同，脚本会自动尝试多种组合）

#### 3. 下载 URL 构造
```
{base_url}/fsdownload/webapi/file_download.cgi{path}?dlink="%22{hex_path}%22"&noCache={timestamp}&_sharing_id="%22{sharing_id}%22"&api=SYNO.FolderSharing.Download&version=2&method=download&mode=download&stdhtml=false
```

### Cookie 管理
- 每次登录会生成新的 `sharing_sid` cookie
- Cookie 保存到 `cookie.txt` 文件
- 为每个文件可重新获取 cookie 以避免过期
- 支持通过命令行参数手动传入 cookie

### 文件路径编码
- 文件路径需要先进行 UTF-8 编码，再转换为十六进制
- 最终使用 URL 编码格式传递给服务器

---

## 故障排查

### 密码验证失败（错误码 1001）
- 检查密码是否正确
- 确认分享链接是否仍然有效
- 验证分享链接是否已过期或被撤销

### Cookie 获取失败（错误码 126）
- 确认分享链接有效
- 检查网络连接
- 尝试从浏览器手动访问分享链接

### 文件列表获取失败
- 脚本会自动尝试多种 `additional` 参数组合
- 如果都失败，请按上述"从浏览器复制 API 响应"步骤操作
- 或手动从浏览器开发者工具获取 `additional` 参数值

### 下载中断
- 检查网络连接
- 查看下载日志了解错误信息
- 使用 `--continue` 参数恢复下载

---

## 版本历史

### v1.1 (当前版本)
- 新增工作流管理脚本 `download_workflow.sh`
- 新增文件列表管理：`files_all.list`、`files_downloaded.list`、`files_ignore.list`
- 新增 `entry.cgi.txt` 解析功能
- 新增自动尝试多种 API 参数组合
- 新增 cookie 持久化保存到 `cookie.txt`
- 新增后台下载支持

### v1.0
- 初始版本发布
- 支持自动登录和 cookie 获取
- 支持递归文件列表获取
- 支持后台下载模式
- 支持文件过滤功能
- 支持手动传入 cookie 参数

---

## 贡献者
iFlow CLI

## 许可证
本项目仅供学习和个人使用。