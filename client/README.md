# texview 电脑端 SSH 启动器

## Windows quick start

1. Install the full texview skill for the account on your Linux host. On Windows, keep just the universal **texview-library.cmd** file for the library workflow. Use Windows PowerShell 5.1 and the system OpenSSH client.
2. Double-click the launcher. In the browser, enter the SSH server and username. If prompted, check the fingerprint and enter credentials only in the system SSH window. Keep that window open while reading.
3. Ask your agent on the server to add a specific paper to your existing library. An open tab refreshes automatically. Requests for an entire project grant access to future supported files too.
4. Closing the launcher ends the temporary tunnel. Reopen it for the next visit. Remembering the server and username is optional. A direct private LAN site uses its own browser sign-in without this launcher.

Use the globe to change the language on the connection screen. The server and username remain in place. The launcher carries your choice into the library for that visit. The browser stores notes separately for each local address and port.

If the connection fails, verify the SSH destination, host account and installation path. Do not post credentials, private links or screenshots of connection details.

## Windows 多项目库

点连接页右上角的语言按钮可切换中英文，不用重新输入服务器和用户名。连接成功后项目库也会使用所选语言。若使用局域网私人站点，直接在该网页切换即可。

只需要一个文件 **`texview-library.cmd`**。从 `texview-windows.zip` 里解压，或直接复制到 Windows 桌面。已在用旧启动器时，请把桌面上的旧文件换成新版。个人副本会预填服务器，连接步骤相同。

1. 服务器先安装新版 texview 技能到 `~/.agents/skills/texview/`。Windows 需 PowerShell 5.1 和系统 OpenSSH 客户端，无需安装 Python。
2. 双击文件，等默认浏览器打开「连接论文项目库」。填服务器和 Linux 用户名，或将 `author@lab-server` 粘贴进服务器框。OpenSSH 已配置别名和用户名时可只填别名。非默认端口可点「SSH 端口」填写，也可以粘贴 `ssh -p 2222 author@lab-server`。只解析目标字段，不能粘贴转发、密钥或其他命令。
3. 点「连接并打开项目库」。如有提示，切到启动器窗口，首次登录先核对服务器指纹，再按系统 OpenSSH 的提示输入密码或密钥口令。输入不会回显。**登录网页没有 SSH 密码框**。连接成功自动进入首页，出错可以在网页重试。连接过程中可以点「取消连接」。
4. 在写作会话里说「用 texview 把当前整个项目加入我的私人项目库，关联主稿和 PDF」。同一账户下的项目约 3 秒内会出现在首页。只想展示一篇时，请说「只加入这篇论文和引用的图表」。也可点「添加项目」复制对应的指令。整项目会持续展示子目录中的 PDF、图片、Markdown 和 CSV，请先核实目录内没有不宜分享的资料。
5. 点项目名查看文稿、图表、笔记和数据。点文稿在新标签页阅读，可同时打开多篇。首页勾选多个项目或项目内勾选多篇文稿，可打包 PDF 或附带图片与题注。点「…」归档，随时可从「已归档」恢复。项目清单保存在服务器账户下，原项目文件保持只读。阅读位置与审阅意见按浏览器和地址独立保存。

**阅读期间保留启动器窗口。** 关掉这个窗口会断开隧道并结束该次临时服务，下次仍双击同一个文件。只关浏览器标签页不会断开隧道。已连接时可用启动器窗口显示的本机地址在同一浏览器中重新进入。

### 连接信息与端口

- 仅勾选「记住服务器和用户名」并成功连接后才会写入 `%LOCALAPPDATA%\texview\library-login.json`。内容包括主机、用户名、可选端口和记住选项。下次直接确认即可，修改后重连可切换账户。取消勾选并成功连接会清空这份新记录。
- 登录页优先使用上次明确保存的连接，再尝试个人启动器的预填值。通用版没有新记录时会尝试读取旧的 `library-host.txt` 或 `connection.json`。旧文件保持原样。跳板机和指定私钥请使用自己配置的 OpenSSH 别名。
- 登录页临时监听 Windows 本机 `127.0.0.1` 的随机端口，15 分钟未使用会关闭。每次连接最长等待 150 秒，超时可重试。启动器通过 SSH 创建服务器回环服务，转发优先复用 Windows 本机 `127.0.0.1:8767`，占用时另选。核对实例后使用 60 秒内一次有效的票据打开首页。启动器不保存密码、私钥、长期访问口令或票据。
- 看到「打开论文工作区」时，该页面只接受 texview 访问口令。要用 SSH 登录项目库，请双击新版启动器。看到「登录入口已失效」时请重新双击，不要收藏本机临时登录页。
- 如果 SSH 连接失败，请看启动器窗口的 OpenSSH 提示，核对主机、账户和服务器技能安装。无需预先运行 `serve` 或 `open`。首页为空时确认写作 Agent 与 SSH 登录的服务器、账户和 `TEXVIEW_HOME` 一致。可让 Agent 运行 `python3 -B ~/.agents/skills/texview/scripts/texview.py projects --json` 核实。
- 若需个人副本，在服务器源码目录执行 `python3 -B tools/library_launcher.py --target "$SSH_TARGET" --output "$HOME/Open-Texview-Library.cmd"`。目标只填 SSH 别名或用户名和主机。请将预填版本留在公开代码目录之外。

## Windows 按目录启动完整工作台

只需下载 **`texview-windows.zip`**，解压到本地文件夹，保留其中的全部文件。Windows 端使用 PowerShell 5.1 和 OpenSSH 客户端，无需安装 Python。服务器端需已部署与本包配套的新版 texview，包含 `scripts/static/`。

1. 双击 **`texview-papers.cmd`**。第一次填写下表中的信息，之后双击左侧常用项目即可打开。
2. 先选「只读」，点击「打开论文」。启动器自动选择端口、启动服务器回环服务、建立 SSH 转发并打开默认浏览器。无需另开终端或提前运行 `serve`。
3. 第一次连接请核实 SSH 主机指纹。看到 `password:` 时输入服务器账户的 SSH 密码，输入时不会回显。启动器不保存密码、私钥、长期口令或阅读票据。
4. 阅读期间保留连接窗口。默认关闭窗口或按 `Ctrl+C` 后，隧道和临时服务一起结束。只关闭浏览器标签页不会结束连接。

| 字段 | 如何填写 |
| --- | --- |
| 项目名称 | 自己容易辨认的名字，留空会使用文件夹名 |
| SSH 目标 | `用户名@主机` 或系统 SSH 配置中的别名。自定义 SSH 端口、密钥和跳板机用别名配置 |
| 论文目录 | Linux 上包含 TeX 或 PDF 的具体文件夹，例如 `~/papers/article`。支持中文和空格，不加引号 |
| 服务端脚本 | 服务器端新版 `texview.py` 的绝对路径或 `~/` 路径。在 Linux 的新版目录中执行 `realpath texview.py` 可查看。使用解压版时请更新原设置里的旧路径 |

项目目录通过 SSH 标准输入发送。不要填写 Windows 盘符、整块磁盘、整个主目录、单个 `.tex` 文件或单个 PDF 路径。只选择自己有权阅读的目录。

### 选择运行方式

| 选择 | 服务器行为 |
| --- | --- |
| **只读**，默认 | 读取目录和外部生成的 PDF。保存后自动刷新，不创建历史 |
| 跟踪外部 PDF | 适合由 Agent、编辑器或流水线编译。把稳定的 PDF 快照写到论文目录的 `.texview/history/`，不启动编译器 |
| 自动编译 | 只用于可信的论文。调用 TeX，成功后更新同名 PDF 并写入快照 |
| 仅查看 PDF | 隐藏源码和日志，仍可查看可发现的其他 PDF 与 PDF 历史 |
| 服务器后台常驻 | 保存当前项目的服务及 PID。断开 SSH 后继续运行。想在关窗后跟踪改动，要同时选择「跟踪外部 PDF」或「自动编译」 |

要停止常驻服务，重新双击 `texview-papers.cmd`，选中同一项目，点击「停止后台」。启动器会核对原实例 ID。停止后可修改路径、模式或移除本机记录。「从列表移除」保留服务器文件。

常用项目位于 `%LOCALAPPDATA%\texview\projects.json`。首次启动会选取端口，之后尽量复用。若本地端口已占用，本次临时换端口，原地址的审阅记录仍在原浏览器中。确认版本、勾选、意见和书签按浏览器及访问地址分别保存，换设备、浏览器或端口后相互独立。

### 第一次审阅

在侧栏「审阅」里点击「确认此版」。等 Agent 连改几次后，仍可一次查看相对确认版的累计变化。点击变化页跳转，或点「并排审阅」。按 `J` 和 `K` 切换变化页。勾选希望处理的页面，点笔形图标写意见，在「构建与诊断」用加号附上错误，最后点「复制清单」，粘贴给 Agent。确认版的 PDF 没有快照时，覆盖后可能只能找回意见。需要长期对比时，先启用外部跟踪。

## 其他入口

| 入口 | 适用情形 |
| --- | --- |
| `texview-example.cmd` | 自动选择端口，临时编译配套的英文示例。关闭窗口后示例 PDF 和历史会保留 |
| `texview.cmd` | 连接已运行的 texview，需先确认远端服务的端口和启动账户 |
| `texview-setup.cmd` | 修改普通连接的目标、脚本和端口，配置位于 `%LOCALAPPDATA%\texview\connection.json` |
| macOS `texview.command` | 连接已有服务。重新设置用 `./texview.command --setup` |
| Linux `texview.desktop` | 连接已有服务。也可用 `bash texview.sh`，重新设置用 `bash texview.sh --setup` |

macOS 和 Linux 入口在跨平台包 `texview-client.zip` 中。使用普通连接时，先在服务器新版目录启动实例，例如以下命令会分配空闲端口。

```bash
python3 texview.py serve "$PAPER_DIR" --bind 127.0.0.1 --port 0 --detach
```

把终端 URL 的端口填入启动器的远端端口。连接已有服务时，关闭窗口只会关闭本次隧道，服务器原实例继续运行。所有启动器都使用短时单次票据，打开页面前会核对隧道另一端的实例，避免把票据交给错误的服务。

## 排查问题

- **Permission denied** 表示 SSH 登录未成功。检查用户名、密码、密钥或 SSH 别名。后续若出现 texview 自己的提示，说明该次 SSH 登录已成功。
- **没有当前用户的实例** 和 **端口已被占用** 可以同时出现。这个端口可能被其他应用或账户占用。打开自己的项目时直接使用 `texview-papers.cmd`，不必释放 8766。请保留未知进程。
- **不识别 --project-stdin** 表示服务端脚本版本较旧。更新 Linux 包，并在项目中选择新版脚本。
- **没有 PDF** 时请先让 Agent 完成编译，或确认项目可信后选择「自动编译」。外部跟踪本身不会产生初稿。
- **无法建立转发** 时请检查 OpenSSH 客户端、服务器转发权限和用户名。手动指定服务时，服务必须能从远端 `127.0.0.1` 访问。
- **脚本运行受限** 时请使用组织批准的签名或执行环境。不要为此全局关闭执行策略。
