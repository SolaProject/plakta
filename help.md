# 服务器帮助

> `help` 打开树形导航；在 Shell 中按 Ctrl+G 可呼出命令选择器，命令只会填入输入行，不会自动执行。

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
