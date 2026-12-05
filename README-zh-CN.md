# Plakta

[English](README.md) | [简体中文](README-zh-CN.md)

Plakta 是一个轻量级、面向终端和 Linux 服务器的交互式帮助工具。程序本身是单文件 Python 脚本，使用 PEP 723 内联依赖，也可以作为普通 `uv tool` 按当前用户安装。

![Plakta 演示](assets/demo.gif)

- 源码只有 `plakta.py`；内置的 `plakta.example.md` 是默认内容来源。
- 无需系统级安装、venv、requirements.txt、fzf 或后台进程。
- 启动时读取配置的 Markdown 文档，之后完全在内存中导航。
- 可以通过 `PLAKTA_FILES` 指定一个或多个自己的 Markdown 文档；每个文件形成独立的顶层目录。
- 当前工作目录下的 `plakta.md` 会被自动发现，并追加在环境变量指定的文件之后。
- `plakta`：curses 双栏浏览。左侧是标题树，右侧实时显示当前分类的 Markdown 内容。
- 在命令上按 Enter 会把该命令打印到标准输出；Ctrl+G Widget 会捕获它并填入 Shell 输入行，**绝不自动执行**。
- `plakta --reset`：清除当前 Shell 会话的浏览位置。

## 安装

Plakta 通过 `uv tool` 安装到当前用户，不需要 `sudo`，不修改系统软件包或系统级 Python 环境。

### 快速安装

从本地仓库安装：

```bash
git clone https://github.com/SolaProject/plakta.git
cd plakta
./install.sh
```

或者直接运行安装脚本：

```bash
curl -fsSL https://raw.githubusercontent.com/SolaProject/plakta/main/install.sh | sh
```

远程方式会用 `git` 把仓库下载到临时目录，安装完成后删除临时目录，不依赖脚本旁边存在其他文件。

安装脚本会：

- 检查 `uv` 是否可用；如果缺失，会给出官方安装文档，不会在未经确认时自动安装；
- 使用 `uv tool install` 安装或升级 Plakta；
- 把 Bash 集成安装到 `$XDG_CONFIG_HOME/plakta/bash.sh`；如果构建中包含 Zsh 集成，也安装到 `$XDG_CONFIG_HOME/plakta/zsh.sh`；
- 在 `~/.bashrc` 或 `~/.zshrc` 中更新带明确标记的配置块，修改前备份原文件，重复执行不会重复追加；
- 当 `~/.local/bin` 不在 `PATH` 中时给出提示和适用于当前 Shell 的配置示例；
- 创建配置和缓存目录，但不会删除已有的用户配置或缓存。

安装脚本只配置当前实际使用的 Shell。如果无法可靠判断，会提示选择 Bash、Zsh 或跳过 Shell 集成。

### 直接用 uv 安装

如果希望自行管理工具：

```bash
uv tool install /path/to/plakta
```

然后从 Shell 配置中加载集成脚本：

```bash
# Bash
source "${XDG_CONFIG_HOME:-$HOME/.config}/plakta/bash.sh"

# Zsh
source "${XDG_CONFIG_HOME:-$HOME/.config}/plakta/zsh.sh"
```

`bash.sh` 和 `zsh.sh` 由 `install.sh` 创建。单独执行 `uv tool install` 只会安装 `plakta` 命令，不会安装 Ctrl+G Shell Widget。

### 没有安装 uv

请使用 uv 官方安装方式或系统包管理器安装：

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

官方文档：<https://docs.astral.sh/uv/getting-started/installation/>

重新打开 Shell 后再执行 `install.sh`。

### PATH

`uv tool` 默认把可执行文件安装到 `~/.local/bin`。如果该目录不在 `PATH` 中，请在当前 Shell 的启动文件中添加一次：

```bash
export PATH="$HOME/.local/bin:$PATH"
```

不要把同一行添加到多个启动文件。安装脚本会给出提示，但不会擅自修改 `PATH`。

### 不安装，直接从仓库试用

```bash
git clone https://github.com/SolaProject/plakta.git
cd plakta
uv run --script plakta.py
# 或者 source 集成脚本后使用 Ctrl+G：
source shell/plakta.bash
```

脚本会根据自身位置找到示例文档，因此可以直接在仓库目录中运行。

### 更新

更新和安装是同一个幂等操作。在仓库目录中执行：

```bash
git pull
./update.sh
```

也可以使用远程更新脚本：

```bash
curl -fsSL https://raw.githubusercontent.com/SolaProject/plakta/main/update.sh | sh
```

`update.sh` 会使用 `uv tool install --force` 重新安装当前源码，并刷新 Shell 集成配置，不会重复追加配置块。重新执行 `./install.sh` 效果相同。

### 卸载

```bash
./uninstall.sh
```

这会移除 `plakta` 工具、Shell 集成脚本和带标记的 Shell 配置块。Markdown 文档、配置目录和缓存目录都会保留。

`.plakta-backup.*` 只是修改前的快照。卸载脚本**不会**用备份还原整个文件；它会直接编辑当前的 `.bashrc` / `.zshrc`，只移除 Plakta 的标记区块，因此安装后新增的其他配置会被保留。

如需同时清理配置和缓存：

```bash
./uninstall.sh --purge
```

卸载脚本可以重复执行。

## 使用

```bash
plakta                 # 浏览；在命令上按 Enter 会把命令打印到标准输出
plakta --reset         # 重置当前 Shell 的浏览位置
```

顶部快捷键提示栏会按终端宽度自动折叠：空间不足时优先隐藏低优先级项目，并用 `…` 表示还有未显示的快捷键；被隐藏的快捷键仍然有效。

### 配置 Markdown 文档

文档按以下顺序合并加载：

1. `PLAKTA_FILES` 指定的文件，按给出的顺序加载；
2. 启动 Plakta 时当前工作目录下的 `./plakta.md`，如果存在则追加到最后；
3. 只有以上两者都不存在时，才使用内置的 `plakta.example.md`。

```bash
# 全局手册，同时自动加载当前项目的 ./plakta.md
export PLAKTA_FILES="$HOME/docs/server.md"

# 多个文件，使用 Unix 路径分隔符 ":" 分隔
export PLAKTA_FILES="$HOME/docs/server.md:$HOME/docs/mac.md"

# 相对路径按当前工作目录解析
export PLAKTA_FILES="docs/server.md:docs/mac.md"
```

项目文件只检查启动 Plakta 时所在的当前目录，不搜索父目录、子目录、Git 仓库根目录，也不查找其他文件名。

路径会先解析为绝对路径再判重，因此即使通过 `PLAKTA_FILES` 指定了 `./plakta.md`，也不会重复加载；首次出现的位置保持不变。

每个文件都会成为左侧一个独立的顶层目录，内容不会合并。顶层目录名优先使用文件中第一个一级标题（`# 标题`）；没有一级标题时使用去掉 `.md` 扩展名的文件名。文件内部的 `##`、`###` 等层级保持不变。

当前目录没有 `plakta.md` 时会直接跳过。`PLAKTA_FILES` 指定的文件不存在或无法读取，或当前目录的 `plakta.md` 无法读取时，程序会输出明确错误并退出，不会静默回退到示例文档。`--md` 仍是单文件覆盖参数，并会绕过自动发现。

## 外观与快捷键配置

运行时样式和快捷键从以下文件读取：

```text
~/.config/plakta/config.toml
```

设置了 `XDG_CONFIG_HOME` 时使用 `$XDG_CONFIG_HOME/plakta/config.toml`。文件不存在时直接使用内置默认值。仓库中的 `config.example.toml` 是完整示例，复制到上述路径后按需修改即可：

```bash
mkdir -p ~/.config/plakta
cp config.example.toml ~/.config/plakta/config.toml
```

可配置样式按通用、大纲栏和预览栏分组：

### `language` 界面语言

顶层 `language` 选项用于切换界面语言，默认英文：

```toml
language = "en"     # 英文（默认）
# language = "zh-CN"  # 简体中文
```

也接受 `zh`、`zh-Hans`、`en-US` 等写法；无法识别的值会回退到英文。该选项只影响内置界面标签、状态消息和命令行帮助，不会翻译 Markdown 文档内容。

### `[style]` 通用样式

| 字段 | 说明 | 默认值 |
|---|---|---|
| `accent_color` | 强调色：标题、命令、边框、搜索高亮 | `#d79921` |
| `default_fg` | 普通正文前景色 | `default` |
| `default_bg` | 普通正文背景色 | `default` |
| `selected_fg` | 选中行前景色 | `default` |
| `selected_bg` | 选中行背景色 | `#303030` |
| `selection_marker` | 选中行左侧强调符号 | `▍` |
| `search_marker` | 搜索结果前缀 | `▸` |
| `focus_marker` | 焦点面板标题标记 | `●` |
| `unfocused_marker` | 失焦面板标题标记 | `○` |

### `[style.outline]` 大纲栏

| 字段 | 说明 | 默认值 |
|---|---|---|
| `collapsed` | 折叠图标 | `▶` |
| `expanded` | 展开图标 | `▼` |
| `leaf` | 叶子节点图标 | `￭` |
| `ratio` | 宽度比例，范围 0.1–0.9 | `0.36` |
| `min_width` | 最小宽度，范围 8–80 | `16` |

### `[style.preview]` 预览栏

| 字段 | 说明 | 默认值 |
|---|---|---|
| `bullet` | 普通列表项目符号 | `•` |
| `command` | 可输出命令符号 | `$` |
| `heading` | 子标题符号 | `▎` |
| `code_gutter` | 代码块左侧标线 | `│` |
| `quote_gutter` | 引用块左侧标线 | `│` |
| `rule` | 分隔线字符 | `─` |
| `inline_code_fg` | 行内代码与代码块的前景色 | `#AAAAAA` |
| `command_bold` | 是否加粗 `$` 标记和可插入命令 | `true` |

颜色支持 `#RRGGBB`、`#RGB`、256 色索引（`0`–`255`）或 `default`。终端不支持 256 色时会自动映射到可用的基础颜色。

快捷键在 `[keys]` 表中配置，例如：

```toml
[keys]
edit = "x"
search = "ctrl+f"
up = "k"
down = "j"
quit = "q"
```

支持 `esc`、`tab`、`enter`、`backspace`、`space`、方向键、`home`、`end`、`pageup`、`pagedown`、`delete`、`insert`、`f1`–`f12`、`ctrl+a`–`ctrl+z` 或单个字符。完整字段见 `config.example.toml`。配置项无效时保留该字段的默认值；TOML 格式错误时会在 stderr 提示并使用默认配置继续运行。

左右两栏初始宽度默认约为 36% / 64%，可通过 `style.outline.ratio` 和 `style.outline.min_width` 调整。左侧“大纲”只显示 Markdown 标题（`##`、`###`），分组和命令条目都在右侧内容区展示。初始会展开每个文档标题，显示到二级标题（`##` 分类）；更深的 `###` 分组保持折叠。移动左侧选中项会立即刷新右侧，不需要按 Enter。切换到右侧时保持当前预览位置，不会自动滚动到命令；首次按 `↑/↓` 时才滚动并聚焦到可输出命令。

| 按键 | 左侧大纲栏 | 右侧内容栏 |
|---|---|---|
| ↑ / ↓ | 移动分类选中项 | 在可输出命令之间切换 |
| ← / → | 折叠 / 展开分类；→ 在叶子节点上切到右侧 | ← 返回大纲；→ 不操作 |
| Ctrl+A | 展开全部大纲 | 展开全部大纲 |
| Ctrl+E | 折叠全部大纲 | 折叠全部大纲 |
| Tab | 切换到右侧 | 切换到左侧 |
| e | 编辑当前分类所属的 Markdown 文件 | 编辑当前预览内容所属的 Markdown 文件 |
| Enter | 切换到右侧预览栏 | 输出当前命令到标准输出 |
| Backspace | 返回上级分类 | 返回左侧导航 |
| PageUp / PageDown | 滚动分类列表 | 滚动右侧内容 |
| Home / End | 跳到首个 / 最后一个分类 | 跳到右侧内容开头 / 结尾 |
| Ctrl+S | 搜索全部分类标题 | 搜索当前页面完整内容 |
| Ctrl+R | 重置大纲视图（展开到二级标题） | 重置大纲视图（展开到二级标题） |
| Ctrl+T | 开 / 关鼠标捕获 | 开 / 关鼠标捕获 |
| Esc | 退出（搜索模式下取消） | 退出（搜索模式下取消） |

大纲栏的 Enter 只切换焦点到右侧预览栏，不再展开或进入下级分类。右侧按 `←` 或 `Backspace` 返回大纲栏。右方向键按优先级处理：折叠且可展开时只展开；已经展开时不执行任何操作；没有子级可展开时切换到右侧预览栏。展开/折叠/重置大纲都不会改变右侧当前选中的命令和滚动位置；折叠或重置导致当前选中项隐藏时，会移动到最近的可见父级。

鼠标：左栏滚轮滚动大纲，单击左栏任意位置聚焦左栏；如果点中分类则同时选中该分类。单击目录前的三角图标或双击目录项可展开/折叠。右栏滚轮滚动内容，单击右栏任意位置聚焦右栏；如果点中命令则同时选中该命令，双击命令等同于选中后按 Enter（输出或由 Ctrl+G 插入）。右侧 ↑/↓ 只在可插入命令之间移动，包括带标记的行内命令和整个 `bash:cmd` 代码块；说明文字、分组标题、普通代码块和未标记的行内代码不会被选中；PageUp/PageDown、Home/End 和滚轮只改变滚动位置，不会改变当前命令。程序同时兼容 X10 和 SGR 扩展鼠标协议；无法识别的终端转义序列会被忽略，不会误判为 Esc 而退出。

焦点面板使用强调色边框和 `●` 标题标记；失焦面板使用暗色边框和 `○`。选中的分类和命令都使用整行 `#303030` 背景与左侧 `▍` 强调色块，正文统一使用终端默认前景色。彩色终端使用 256 色近似，不支持 256 色时回退为反色显示。

左侧图标：`▶` 可展开但未展开，`▼` 已展开，`￭` 不可展开的标题。右侧命令行以 `$` 开头，普通条目以 `•` 开头，代码块以 `│` 作为左侧标线。

`Ctrl+S` 会把最下方的状态栏切换为搜索框，并根据按下时获得焦点的面板决定搜索范围：

- **左侧大纲栏有焦点**：搜索整个文档的分类标题，结果显示在左侧面板中，并带有分类路径；终端较窄时会保留路径尾部，确保标题仍然可见。匹配使用大小写不敏感的模糊匹配。
- **右侧内容栏有焦点**：搜索当前分类的完整 Markdown 内容（命令、注释、普通文本、行内代码和代码块），结果显示在右侧面板中，包含位置提示和匹配片段。匹配使用大小写不敏感的关键字包含。

输入时实时更新结果；`↑/↓` 选择结果，`Enter` 跳转，`Esc` 取消并恢复搜索前的分类、展开状态、面板焦点、命令选择和滚动位置。右侧内容搜索定位到命令时只会选中该命令，不会直接输出；需要输出时退出搜索后再按 Enter。`Backspace` 删除字符，`Ctrl+U` 清空关键词。

鼠标捕获开启时，部分终端会拦截原生拖选。可以按住 Shift 拖选（终端支持时），或按 `Ctrl+T` 关闭鼠标捕获后再用终端原生方式选择复制。如果某些终端下鼠标仍然异常，可以用 `PLAKTA_DEBUG_INPUT=/tmp/plakta-input.log plakta` 记录原始键鼠输入，便于排查终端协议差异。

`plakta` 是独立子进程，**无法直接修改父 Shell 的输入缓冲区**。直接运行 `plakta` 时，在右侧选中命令后按 Enter 只会把命令打印到终端；如果希望填入输入行，请使用 `Ctrl+G` 的 Bash 或 Zsh Widget。Widget 会捕获 `plakta` 的标准输出并插入到光标位置，保留光标两侧已有内容。多行 `bash:cmd` 内容会保留内部换行和缩进，命令不会自动执行。

## 命令标记

### 行内命令

`<!-- cmd -->` 只作用于**同一行中位于它之前的最后一个行内代码**。只有这个行内代码是可插入命令，同一行的其他行内代码都按普通文本处理：

```markdown
- 进入容器：使用 `docker exec`，镜像为 `nginx`。<!-- cmd -->
```

这里只有 `nginx` 可插入，`docker exec` 仍是普通行内代码。没有标记的行内代码一律不可插入，也不会自动把一行中的第一个行内代码识别为命令。

如果标记前没有行内代码，会记录格式警告并忽略该标记，不生成无效命令项。标记之后的代码也不会被当作命令。

```markdown
- 查看运行中容器：`docker ps` <!-- cmd -->
- 配置目录：`/etc/nginx`
```

### 多行命令

使用带 `bash:cmd` 标识的围栏代码块。整个代码块是一个可选择命令，并作为一个整体插入：

````markdown
```bash:cmd
docker exec -it nginx /bin/bash
```
````

块内换行和缩进会保留，不支持逐行选择。普通的 `bash`、`shell`、`python` 等代码块不可插入，也不能用 `<!-- cmd -->` 标记围栏代码块。

标记在右侧内容、搜索和状态中均不可见。

右侧渲染不显示反引号。非命令行内代码使用 `style.preview.inline_code_fg` 指定较暗的灰色文字，默认 `#AAAAAA`，不添加额外背景；代码块文字也使用同一颜色。被标记的行内代码或整个 `bash:cmd` 块使用强调色，`style.preview.command_bold` 控制是否同时加粗命令前缀 `$` 和命令文本，默认开启；其他行内代码仍使用灰色文字。渲染层不会为行内代码额外添加或修改空白，命令原始内容保持不变。选中行时，普通行内代码和代码块文字使用 `selected_fg`，实际命令继续使用强调色和配置的加粗效果。

## 内容维护

内置示例是 `plakta.example.md`（英文），中文版本是 `plakta.example-zh-CN.md`。可以直接参照它们编写自己的文档，再通过 `PLAKTA_FILES` 加载，无需额外菜单文件：

- `#`：文件顶层目录名（优先使用第一个一级标题）
- `##`：一级分类
- `###`：二级分区
- `**粗体**`：分区内的可选分组标题
- `-`：帮助条目
- 围栏代码块：配置或多行示例
- 右侧内容栏还支持 GFM 的删除线、链接、图片占位、有序列表、嵌套列表、任务列表和表格；表格在窄终端会切换为字段式布局，避免单元格被截断

内置示例按实际任务组织，包括磁盘空间、rsync、HTTP 检查、I/O 统计、磁盘设备、端口、后台会话和 SSH 密钥等。

程序启动时读取并解析一次 Markdown；同一次运行中切换界面不会重新读取文件，只有按 `e` 完成外部编辑后才会重新读取并解析。解析结果还会缓存到：

```text
~/.cache/plakta/parsed/tree-v6-<文档路径与内容的 sha1>.pickle
```

文档内容或路径顺序变化时缓存自动失效；缓存损坏时回退到正常解析。缓存只影响启动速度，不影响运行中的导航。

## 编辑文档

在大纲栏或预览栏按 `e`，会根据当前选中分类/预览内容找到它所属的 Markdown 文件，并暂停 curses、恢复终端后启动外部编辑器：

- 优先使用 `$EDITOR`；未设置或为空时使用 `vim`。
- 使用 `vim`、`vi`、`nvim` 等 Vim 系编辑器时，会追加 `+行号` 参数，直接打开到当前分类或右侧选中命令所在行。其他编辑器只接收文件路径。
- `$EDITOR` 可以包含参数，例如 `export EDITOR="vim -u NONE"`。
- 编辑器退出后重新读取并解析所有已配置文档，刷新大纲和预览，而不是继续使用旧树。
- 尽量恢复原焦点、展开状态、选中节点、右侧滚动位置和选中命令。标题被修改导致无法按路径匹配时，回退到该文件对应的顶层目录。
- 编辑器启动失败或非零退出时会恢复 curses 界面并显示提示；命令不会自动执行，Markdown 也不会被自动格式化。

```bash
export EDITOR=vim
plakta
```

## 浏览状态

状态保存在 `~/.cache/plakta/sessions/state-<shell-pid>.json`，按 Shell 会话隔离，记录左侧展开/选中、当前面板、右侧选中命令和滚动位置。不同 SSH 窗口互不影响；Markdown 内容变更导致节点或命令失效时会自动回退。

## 开发与测试

```bash
# 使用 uv 临时提供测试依赖
uv run --with markdown-it-py \
  python -m unittest discover -s tests -v
```

测试覆盖 Markdown 解析树、命令标记提取、多文件加载、外部编辑器调用与重新加载、样式/快捷键配置加载、双栏内容渲染、命令选择与滚动分离、分类/页面搜索、搜索状态恢复、缓存、TUI 动作和命令行输出。

## 结构

```text
plakta.py                 # 单文件程序（PEP 723 内联依赖）
plakta.example.md         # 内置英文示例文档（未配置时的默认内容源）
plakta.example-zh-CN.md   # 中文示例文档
README.md                 # 英文 README
README-zh-CN.md           # 中文 README（本文件）
LICENSE                   # GPL-3.0-or-later 许可证文本
config.example.toml       # 样式与快捷键配置示例
pyproject.toml            # 打包配置与 `plakta` 命令入口
install.sh                # 当前用户安装脚本
update.sh                 # 重新安装/更新包装脚本
uninstall.sh              # 当前用户卸载脚本
shell/plakta.bash         # Bash Ctrl+G Widget
shell/plakta.zsh          # Zsh Ctrl+G Widget
tests/                    # unittest
```

## 许可证

本项目采用 GNU 通用公共许可证第 3 版或（由你选择）任何更新版本（GPL-3.0-or-later）授权。完整文本见 [LICENSE](LICENSE)。

版权所有 (C) 2026 SolaProject。
