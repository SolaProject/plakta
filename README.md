# helpme

轻量级 Linux 服务器终端交互式帮助工具。使用单个 Markdown 文件维护帮助内容，通过 `fzf` 浏览和搜索，通过 Rich 阅读正文。

- `help`：树形浏览、展开/折叠、全文搜索、Rich 阅读。
- `help --pick`：供 Bash Readline Widget 调用，只把选中命令写入输入缓冲区，**绝不自动执行**。
- `help --reset`：清除当前 Shell 会话的浏览位置。

## 安装（Ubuntu 24.04）

```bash
sudo apt update
sudo apt install fzf python3 python3-venv

sudo mkdir -p /opt/server-help
sudo chown "$USER":"$USER" /opt/server-help
# 将本仓库文件放到 /opt/server-help

cd /opt/server-help
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

在 `~/.bashrc` 中加入：

```bash
source /opt/server-help/shell/help.bash
```

重新登录或执行 `source ~/.bashrc` 后即可使用。`help` 是 Shell 函数，会覆盖 Bash 内置的 `help`；如需内置帮助可用 `builtin help`。

### 不安装，直接在仓库目录试用

```bash
cd /path/to/helpme
.venv/bin/pip install -r requirements.txt   # 已有 .venv 时按需执行
source shell/help.bash
```

脚本会根据自身位置自动推导 `SERVER_HELP_HOME`，不需要先复制到 `/opt/server-help`。然后：

```bash
help        # 浏览
# 按 Ctrl+G  # 命令选择器；选中后命令进入当前输入行，不自动执行
```

试用 `--pick` 只能看到命令被打印，这是正常的；要“填入输入行”必须通过 Ctrl+G 这个 Readline Widget。Ctrl+G 插入需要 Bash 4+；Ubuntu 24.04 自带 Bash 5。macOS 自带的 Bash 3.2 不支持刷新 Readline 行，请改用 Bash 5（如 `/opt/homebrew/bin/bash`）或在 Ubuntu 上测试。

## 使用

```bash
help                 # 浏览
help --pick          # 命令选择模式（通常由 Ctrl+G 调用）
help --reset         # 重置当前 Shell 的浏览位置
help --legacy        # 强制使用重启 fzf 的兼容模式
```

快捷键：

初始只显示顶级分类，所有分类都是折叠状态。

| 按键 | 行为 |
|---|---|
| Enter | 进入当前节点内部（聚焦视图，只显示它的直接子项）；命令条目：`--pick` 模式插入命令；普通浏览模式提示使用 Ctrl+G；非命令条目：阅读 |
| → | 在当前树中展开分类/分区，光标不动 |
| ← | 折叠当前节点；无法折叠时返回上一级聚焦视图 |
| Ctrl+O | 用 Rich 阅读当前节点的完整内容 |
| Ctrl+S | 搜索全部帮助内容（含未展开节点）；Enter 定位到对应位置 |
| Ctrl+R | 返回根目录（全部折叠） |
| Esc | 退出（搜索模式下返回导航） |
| Ctrl+G | 在 Shell 中呼出命令选择器 |

顶部 `位置:` 显示当前聚焦路径，例如 `服务器维护 / Docker / 运行维护`。

- 搜索忽略大小写：输入 `docker`、`Docker` 或 `DOCKER` 都能匹配。
- 阅读页面显示“按任意键返回导航”，按 Enter、Esc 或方向键都可以返回。
- 搜索词没有匹配项时，按 ← / → 不会再退出程序；会保留在导航界面。
- `--pick` 模式下，配置类节点（没有可插入命令）只显示提示，不会进入阅读页；需要阅读时按 Ctrl+O。

普通 `help` 是独立子进程，**无法修改父 Shell 的 Readline 输入缓冲区**。因此“选择命令并填入输入行”必须通过 `Ctrl+G` 的 Bash Widget 完成；在 `--pick` 模式中按 Enter 会直接返回命令给 Widget，不会打开详情页。已在 Bash 5 上验证：选择后命令会替换当前输入行，等待编辑/执行，不会自动执行。浏览模式下选择命令条目会提示使用 Ctrl+G，需要查看内容时按 Ctrl+O。

> 注意：Ctrl+G 插入依赖 `~/.bashrc` 中 `source .../shell/help.bash`，且需要 Bash 4+（Ubuntu 24.04 为 Bash 5）。直接运行 `help --pick` 只会把命令打印到 stdout，这是正常行为。

正文通过 Rich 直接打印到终端，而不是 fzf 预览区，因此可以用终端原生鼠标选择复制。在 tmux 中如被鼠标模式接管，按住 Shift 拖选。

### fzf 版本与刷新模式

程序启动时检测 `fzf --version`：

- **fzf ≥ 0.45**：使用单进程模式。启动时会拉起一个**会话级常驻 helper**（只监听 `127.0.0.1`，带随机 token），并缓存解析后的内容树；按键通过 Bash `/dev/tcp` 发给 helper，再执行 `reload-sync + pos` 原地刷新。进入分类、展开/折叠、返回上级都不会退出 fzf，也没有每键 Python 启动开销。
  - helper 内部处理一次按键通常小于 1ms。剩余的可感知延迟主要来自 fzf 的 `reload-sync`、列表重绘和 SSH 往返。
  - 解析缓存位于 `~/.cache/server-help/tree-v1-<hash>.pickle`，`help.md` 变化时自动失效；常驻 helper 在父进程退出后自动结束。
- **fzf < 0.45**（例如 Ubuntu 24.04 apt 的 0.44.1）：自动回退到“每次操作重新启动 fzf”的兼容模式。使用 `--height=95%` 避免 alternate screen 闪回，但列表仍会重绘一次。
- 可用 `help --legacy` 强制使用兼容模式。

阅读正文和 Ctrl+S 搜索仍会退出 fzf，这是为了让正文显示在正常终端区域、支持原生鼠标复制；阅读/搜索返回导航时会重新进入 fzf。

## 命令标记

只有带 `<!-- cmd -->` 标记的条目才会被识别为可插入命令：

```markdown
- 查看运行中容器：`docker ps` <!-- cmd -->
- 配置目录：`/etc/nginx`
```

命令取条目中**最后一个**行内代码。这样路径、快捷键、参数以及描述中的其他行内代码不会被误识别。标记在 Rich 渲染时不可见。

## 内容维护

直接编辑 `help.md`，无需重启或生成菜单文件：

- `##`：一级分类
- `###`：二级分区
- `**粗体**`：分区内的分组标题
- `-`：帮助条目
- 围栏代码块：配置或多行示例

分组可省略；`##` 下可以直接写条目。导航结构在每次启动时从 Markdown AST 重建。

## 浏览状态

状态保存在 `~/.cache/server-help/state-<shell-pid>.json`，按 Shell 会话隔离。不同 SSH 窗口互不影响；Markdown 内容变更导致节点失效时会自动回退到根目录。

## 开发与测试

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
```

测试覆盖 Markdown 解析树、命令标记提取、展开/折叠、全文搜索、状态恢复和 `--pick` 的 stdout 纯净性。

## 结构

```text
help.py                 # 入口
help.md                 # 唯一内容源
server_help/
  cli.py                # 参数解析、fzf 循环
  parser.py             # Markdown AST -> 内容树
  navigation.py         # 可见节点、展开/折叠
  search.py             # 全量搜索
  renderer.py           # Rich 阅读视图
  state.py              # 按 Shell 会话保存状态
shell/help.bash         # help 函数与 Ctrl+G Widget
tests/                  # unittest
```
