# helpme

轻量级 Linux 服务器终端交互式帮助工具。单文件 Python 程序，使用 PEP 723 内联依赖，通过 `uv run --script` 运行。

- 只需要 `help.py`、`help.md` 和可选的 `shell/help.bash`。
- 不需要 venv、requirements.txt、fzf 或后台进程。
- 启动时读取一次 `help.md`，之后完全在内存中导航。
- `help`：curses 树形浏览、展开/折叠、模糊搜索、Rich 阅读。
- `help --pick`：供 Bash Readline Widget 调用，只把选中命令写入输入行，**绝不自动执行**。
- `help --reset`：清除当前 Shell 会话的浏览位置。

## 安装 uv

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
# 或使用发行版/包管理器安装 uv
```

## 安装帮助工具（Ubuntu 24.04）

```bash
sudo mkdir -p /opt/server-help
sudo chown "$USER":"$USER" /opt/server-help
# 将 help.py、help.md、shell/ 放到 /opt/server-help

chmod +x /opt/server-help/help.py
```

在 `~/.bashrc` 中加入：

```bash
source /opt/server-help/shell/help.bash
```

重新登录或执行 `source ~/.bashrc`。`help` 是 Shell 函数，会覆盖 Bash 内置的 `help`；如需内置帮助可用 `builtin help`。

首次运行 `uv` 会根据 `help.py` 顶部的 PEP 723 元数据安装 `rich` 和 `markdown-it-py` 到 uv 缓存，不需要手动创建虚拟环境。

### 不安装，直接在仓库目录试用

```bash
cd /path/to/helpme
source shell/help.bash
help
# 或直接：uv run --script help.py
```

脚本会根据自身位置自动推导 `SERVER_HELP_HOME`。如果 `uv` 不在 PATH，可设置：

```bash
export SERVER_HELP_UV=/path/to/uv
```

## 使用

```bash
help                 # 浏览
help --pick          # 命令选择模式（通常由 Ctrl+G 调用）
help --reset         # 重置当前 Shell 的浏览位置
```

初始只显示顶级分类，所有分类都是折叠状态。

| 按键 | 行为 |
|---|---|
| Enter | 分类/分区/分组：进入内部（聚焦视图，只显示其直接子项）；命令条目：`--pick` 模式插入命令，普通浏览模式显示全文；非命令条目：阅读 |
| ↑ / ↓ | 在当前列表中移动 |
| → | 在当前树中展开分类/分区，光标不动 |
| ← | 折叠当前节点；无法折叠时返回上一级聚焦视图 |
| Backspace | 返回上一级聚焦视图（搜索模式下删除一个字符） |
| Ctrl+O | 用 Rich 阅读当前节点的完整内容 |
| Ctrl+S | 进入模糊搜索；输入关键字，Enter 定位，Esc 返回 |
| Ctrl+R | 返回根目录（全部折叠） |
| Esc | 退出（搜索模式下返回导航） |
| Ctrl+G | 在 Shell 中呼出命令选择器 |

顶部 `位置:` 显示当前聚焦路径，例如 `服务器维护 / Docker / 运行维护`。

选中行使用整行 `#303030` 背景，最左侧显示 `▍` 强调色块；正文统一使用终端默认前景色。彩色终端会使用 256 色近似（`#303030` 为精确颜色，强调色取最接近 `#d79921` 的色号），不支持 256 色时回退为反色显示。

图标：`▶` 可展开但未展开，`▼` 已展开，`￭` 非命令项（包括加粗分组标题），`$` 可插入命令项。没有子项的分组/容器也显示为 `￭`。

搜索是**大小写不敏感的模糊匹配**，覆盖标题和正文内容；搜索结果保留分类路径。输入 Backspace 删除，Ctrl+U 清空。

阅读正文时会暂时退出 curses，由 Rich 打印到正常终端区域，因此可以使用终端原生鼠标选择复制。在 tmux 中如被鼠标模式接管，按住 Shift 拖选。阅读页显示“按任意键返回导航”。

普通 `help` 是独立子进程，**无法修改父 Shell 的 Readline 输入缓冲区**。因此“选择命令并填入输入行”必须通过 `Ctrl+G` 的 Bash Widget 完成。在 `--pick` 模式中按 Enter 会直接返回命令给 Widget，不会打开详情页。

## 命令标记

只有带 `<!-- cmd -->` 标记的条目才会被识别为可插入命令：

```markdown
- 查看运行中容器：`docker ps` <!-- cmd -->
- 配置目录：`/etc/nginx`
```

命令取条目中**最后一个**行内代码。这样路径、快捷键、参数以及描述中的其他行内代码不会被误识别。标记在 Rich 渲染时不可见。

## 内容维护

直接编辑 `help.md`，无需额外菜单文件：

- `##`：一级分类
- `###`：二级分区
- `**粗体**`：分区内的可选分组标题
- `-`：帮助条目
- 围栏代码块：配置或多行示例

程序启动时读取并解析一次 Markdown；同一次运行中切换界面不会重新读取文件。解析结果还会缓存到：

```text
~/.cache/server-help/tree-v2-<help.md 的 sha1>.pickle
```

`help.md` 变化时缓存自动失效；缓存损坏时回退到正常解析。缓存只影响启动速度，不影响运行中的导航。

## 浏览状态

状态保存在 `~/.cache/server-help/state-<shell-pid>.json`，按 Shell 会话隔离。不同 SSH 窗口互不影响；Markdown 内容变更导致节点失效时会自动回退。

## 开发与测试

```bash
# 使用 uv 临时提供测试依赖
uv run --with rich --with markdown-it-py \
  python -m unittest discover -s tests -v
```

测试覆盖 Markdown 解析树、命令标记提取、聚焦导航、模糊搜索、状态恢复、缓存、TUI 动作和命令行输出。

## 结构

```text
help.py                 # 单文件程序（PEP 723 内联依赖）
help.md                 # 唯一内容源
shell/help.bash         # help 函数与 Ctrl+G Widget
tests/                  # unittest
```
