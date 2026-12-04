# Plakta 示例手册

> 一份面向 Linux 和 macOS 日常使用的实用操作手册。运行前请把 `<source>`、`<port>`、`/dev/...`、`user@host` 等占位符替换为实际值。带可插入标记的命令可以送入 Shell 输入行，但 Plakta 绝不会自动执行它们。

## 磁盘空间管理

### 查看当前目录下各子目录的大小

`du` 可以显示当前目录下各个一级子目录占用的磁盘空间。

- GNU/Linux：`du -h --max-depth=1 .` <!-- cmd -->
- macOS：`du -h -d 1 .` <!-- cmd -->

输出中也会包含当前目录 `.`。GNU `du` 使用 `--max-depth`，macOS `du` 使用 `-d`。人类可读的大小经过了近似换算，和文件管理器显示的数字可能略有差异。

### 查找大于 1 GB 的文件

- Linux 和 macOS 通用：`find . -type f -size +1G -print` <!-- cmd -->

该命令会搜索当前目录及其子目录。`-type f` 只保留普通文件，`-size +1G` 表示大于约 1 GB。需要跨平台时不要使用 `-printf` 等 GNU 专有选项。

## 文件同步

### 使用 rsync 同步本地目录

`<source>` 和 `<destination>` 是真实目录路径的占位符。请保留引号，避免 Shell 把 `<` 和 `>` 解释为重定向。确认两个路径无误后再替换。

- macOS 安装较新的 rsync：`brew install rsync` <!-- cmd -->

```bash:cmd
rsync -ah --info=progress2 \
  --exclude='.cache/' \
  --exclude='node_modules/' \
  "<source>/" "<destination>/"
```

说明：

- `<source>/` 末尾的 `/` 表示复制源目录中的**内容**到目标目录；不加 `/` 时，rsync 会在目标下创建同名子目录。
- `--exclude='.cache/'` 和 `--exclude='node_modules/'` 会跳过这些目录。
- `--info=progress2` 显示一条整体传输进度。故意不使用 `-v`，避免逐条输出文件名占满终端。
- macOS 自带的 rsync 通常版本较旧，不支持 `--info=progress2`；如果报错，请用 Homebrew 安装新版。

模拟输出（数字会变化）：

```text
      1,234,567,890  42%   12.34MB/s    0:01:23 (xfr#12, to-chk=45/78)
```

该命令可能覆盖或删除目标目录中的文件，执行前请仔细检查源和目标。

## HTTP 请求

### 获取 HTTP 响应状态码

```bash:cmd
curl -sS -o /dev/null \
  -w 'HTTP Status: %{http_code}\n' \
  https://www.google.com/
```

`-sS` 隐藏进度条但保留错误信息；`-o /dev/null` 丢弃响应正文；`-w` 输出状态码。目标网站必须从当前网络可以访问。

模拟输出（实际状态码可能变化）：

```text
HTTP Status: 200
```

## 系统 I/O 与网络流量

### 查看磁盘读写统计

Linux 通常使用 `iostat`，它来自 `sysstat` 软件包：

- Ubuntu/Debian 安装：`sudo apt install sysstat` <!-- cmd -->
- 每秒显示一次扩展磁盘统计：`iostat -dx 1` <!-- cmd -->

macOS 自带 `iostat`：

- `iostat -d 1` <!-- cmd -->

两种工具并不等价。列含义、采样方式和统计口径都不同，应在同一平台上观察趋势，不要直接拿输出逐项比较。

### 查看网络接口流量统计

Linux 也使用 `sysstat` 中的 `sar`：

- `sar -n DEV 1` <!-- cmd -->

macOS 使用系统自带的 `netstat`：

- `netstat -I en0 -w 1` <!-- cmd -->

`en0` 只是示例接口名。Wi-Fi、以太网、VPN 和虚拟接口的实际名称可能不同，请替换为要观察的接口。Linux 与 macOS 的输出格式和计数口径并不相同。

## 磁盘设备管理

### 查看磁盘设备

- Linux：`lsblk -f` <!-- cmd -->
- macOS：`diskutil list` <!-- cmd -->

### 查看挂载点

- Linux：`findmnt` <!-- cmd -->
- macOS：`mount` <!-- cmd -->

### 挂载磁盘

- Linux：`sudo mount /dev/sdb1 /mnt/data` <!-- cmd -->
- macOS：`diskutil mount /dev/disk4s1` <!-- cmd -->

`/dev/sdb1`、`/dev/disk4s1` 和 `/mnt/data` 都是示例值，请根据实际设备与挂载点替换。挂载和卸载通常需要管理员权限。

### 卸载磁盘

- Linux：`sudo umount /mnt/data` <!-- cmd -->
- macOS：`diskutil unmount /dev/disk4s1` <!-- cmd -->

卸载前确认没有进程仍在使用该磁盘上的文件。本手册不包含分区、格式化和磁盘修复操作，因为这些操作可能破坏数据。

## 端口与进程

### 查询指定端口对应的进程

- `lsof -nP -i :8080` <!-- cmd -->
- 权限不足时：`sudo lsof -nP -i :8080` <!-- cmd -->

请把 `8080` 替换为需要检查的端口号。`-n` 不解析 DNS，`-P` 不解析服务名，通常能更快得到结果。Linux 和 macOS 都可以使用该命令；精简安装的 Linux 可能需要先安装 `lsof` 软件包。

## 后台任务与持久会话

### 将前台运行的 Bash 任务转入后台

1. 按 `Ctrl+Z` 暂停当前前台任务。
2. 让任务在后台继续运行：`bg` <!-- cmd -->
3. 将任务从当前 Shell 的作业表中移除：`disown` <!-- cmd -->

`Ctrl+Z` 发送暂停信号，`bg` 让暂停的任务在后台继续，`disown` 把任务从 Bash 作业管理中移除。`disown` **不会**把进程迁移到独立会话，也不能保证任务在终端关闭或 SSH 断开后继续运行。只应在合适的 Bash 作业管理场景中使用。

### 使用 tmux 运行可重新连接的长期会话

tmux 并不是所有 Linux 或 macOS 系统默认安装的工具。

- Ubuntu/Debian：`sudo apt install tmux` <!-- cmd -->
- macOS：`brew install tmux` <!-- cmd -->

创建一个命名会话：

- `tmux new -s mytask` <!-- cmd -->

在 tmux 中按 `Ctrl+B`，再按 `D` 分离会话。会话会继续在后台运行，并保留一个之后可以重新连接的交互式终端。

- 重新连接：`tmux attach -t mytask` <!-- cmd -->
- 查看现有会话：`tmux ls` <!-- cmd -->

和普通后台任务不同，tmux 保留的是可分离、可重新连接的交互式终端会话。

## SSH 密钥管理

### 生成 Ed25519 密钥

- `ssh-keygen -t ed25519` <!-- cmd -->

命令会询问密钥保存位置以及是否设置密码。直接按 Enter 可以使用默认位置。请妥善保护私钥；复制到服务器上的应当只有对应的 `.pub` 公钥文件。

### 将公钥复制到远程服务器

- `ssh-copy-id user@host` <!-- cmd -->

请将 `user@host` 替换为远程用户名和主机地址。部分 macOS 系统默认不包含 `ssh-copy-id`，可以用 Homebrew 安装：

- `brew install ssh-copy-id` <!-- cmd -->
