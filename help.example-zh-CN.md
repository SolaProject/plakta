# 服务器帮助

> `helpme` 打开双栏浏览（左侧大纲、右侧内容）；在命令上按 Enter 会输出命令，在 Shell 中按 Ctrl+G 可将其填入输入行，不会自动执行。

## 服务器维护

### Docker

**运行维护**

- 查看运行状态（实时）：`docker stats` <!-- cmd -->
- 查看单次资源占用快照：`docker stats --no-stream` <!-- cmd -->
- 查看运行中容器：`docker ps` <!-- cmd -->
- 查看所有容器：`docker ps -a` <!-- cmd -->
- 进入运行中容器（镜像含 bash）：`docker exec -it <container> /bin/bash` <!-- cmd -->
- 进入运行中容器（镜像不含 bash）：`docker exec -it <container> /bin/sh` <!-- cmd -->
- 实时查看最近 100 行容器日志：`docker logs -f --tail 100 <container>` <!-- cmd -->

**系统清理**

- 删除镜像：`docker rmi <image>` <!-- cmd -->
- 删除容器：`docker rm <container>` <!-- cmd -->
- 清理无用容器、网络、镜像：`docker system prune` <!-- cmd -->
- **风险提示**：`docker system prune` 会删除未使用的容器、网络和悬空镜像；执行前确认影响，不要在未理解后果时运行。

### Nginx（Linux）

**服务管理**

- 启动服务：`sudo systemctl start nginx` <!-- cmd -->
- 重启服务：`sudo systemctl restart nginx` <!-- cmd -->

**常用路径**

- 日志目录：`/var/log/nginx`
- 配置目录：`/etc/nginx`

### Nginx（MacOS）

**服务管理**

- 启动服务：`brew services start nginx` <!-- cmd -->
- 重启服务：`brew services restart nginx` <!-- cmd -->

**常用路径**

- 日志目录：`/opt/homebrew/var/log/nginx`
- 配置目录：`/opt/homebrew/etc/nginx`

## 终端操作

- 搜索历史命令：Ctrl+r，继续检索上一个命令 Ctrl+r
- 前往行首：Ctrl+a
- 前往行尾：Ctrl+e
- 使用上一行命令末尾参数：Esc + .

## 虚拟终端

### tmux

**日常工作流**

- 新建具名会话：`tmux new -s <name>` <!-- cmd -->
- 分离会话（任务继续在后台运行）：Ctrl+b 后 d
- 恢复会话：`tmux attach -t <name>` <!-- cmd -->
- 会话外关闭会话：`tmux kill-session -t <name>` <!-- cmd -->

**其他快捷键**

- 显示现有会话：`tmux ls` <!-- cmd -->
- 切换会话：Ctrl+b 后 s
- 重命名会话：Ctrl+b 后 $
- 进入复制/滚屏模式：Ctrl+b 后 [，进入滚屏模式后 / 查找、q 或 Esc 退出

**配置文件**

```conf
# ~/.tmux.conf
set -g mouse on
set -g history-limit 10000
```

### screen

**日常工作流**

- 新建具名会话：`screen -S <name>` <!-- cmd -->
- 分离会话（任务继续在后台运行）：Ctrl+a 后 d
- 恢复会话：`screen -r <name/id>` <!-- cmd -->
- 会话外关闭会话：`screen -S <name> -X quit` <!-- cmd -->
- 会话内关闭会话：`exit` 或 Ctrl+d <!-- cmd -->

**其他快捷键**

- 显示现有会话：`screen -ls` <!-- cmd -->
- 重命名会话：Ctrl+a 后 `:sessionname <name>`
- 进入复制/滚屏模式：Ctrl+a 后 [

## Git

- 取消单个文件追踪（保留本地文件）：`git rm --cached 文件名` <!-- cmd -->
- 取消整个文件夹追踪（保留本地文件）：`git rm -r --cached 文件夹名` <!-- cmd -->

## Markdown 渲染测试

> 这一整块用于检查右侧内容栏对 GitHub Markdown 元素的显示效果，可以随时删除。

### 基础语法

**文字样式**

- 粗体：**这是粗体文字**
- 斜体：*这是斜体文字*
- 粗斜体：***这是粗斜体文字***
- 删除线：~~这段文字已经被删除~~
- 行内代码：`systemctl status nginx`
- 链接：[GitHub](https://github.com)
- 自动链接：<https://example.com>
- 图片：![示例图片替代文字](https://example.com/image.png)
- 转义字符：\*这不是斜体\*

普通段落可以同时包含 **粗体**、*斜体*、~~删除线~~、`行内代码` 和 [链接](https://example.com)，用来观察同一行内多种样式的组合效果。

> 这是一段引用文字。
>
> 引用中也可以包含 **粗体**、`行内代码` 和 [链接](https://example.com)。
>
> > 这是嵌套引用，用来检查引用层级是否仍然可读。

---

### 列表与任务

**无序列表**

- 第一项
- 第二项
  - 嵌套项 A
  - 嵌套项 B
    - 更深一层的条目
- 第三项

**有序列表**

1. 第一步
2. 第二步
   1. 子步骤一
   2. 子步骤二
3. 第三步

**任务列表**

- [x] 已经完成的任务
- [ ] 尚未完成的任务
- [ ] 带行内代码的任务：`docker ps`

### 表格

| 命令 | 说明 | 示例 |
|:---|:---:|---:|
| `docker ps` | 查看容器 | `docker ps` |
| `docker logs` | 查看日志 | `docker logs -f <c>` |
| `git status` | Git 状态 | `git status` |

### 代码块

```bash
# 多行命令示例
docker ps --format 'table {{.Names}}\t{{.Status}}'
docker logs -f --tail 100 <container>
```

```python
for i in range(3):
    print(i)
```

### 长文本与折行

这是一段比较长的普通文本，用来测试右侧内容栏在终端宽度较窄时的自动折行效果。程序会按照终端单元格宽度换行，并尽量保持中文、英文和行内代码 `docker exec -it <container> /bin/sh` 的可读性。

- 长条目：这是一条很长的帮助说明，用来验证右侧内容栏在换行后仍然保持正确的缩进和可读性，同时不会影响命令选择状态。
- 命令条目：`docker run --rm -it --name demo alpine /bin/sh` <!-- cmd -->
