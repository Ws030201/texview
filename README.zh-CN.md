# texview · 私人论文项目库

[English overview](README.md) · [技能安装](docs/agents.md) · [隐私边界](SECURITY.md) · [版本变化](CHANGELOG.md)

## 第一次使用

[下载源码 ZIP](https://github.com/Ws030201/texview/archive/refs/heads/main.zip) 并解压后，进入 texview 目录，在 Linux 上用 Python 3.11 或更高版本执行。无需 pip、网络字体或 LaTeX 环境。

```bash
python3 -I -B texview.py doctor
python3 -I -B texview.py demo
```

在同一台电脑上打开终端给出的私密网址。演示仅监听本机随机端口，生成三个临时项目。试着打开 Urban rivers，查看图表或对照两篇文稿。按 Ctrl+C 退出会清理演示目录。远程服务器上的回环地址不能在另一台设备直接打开，跨设备请看下方的 Windows 启动器与私人网站说明。

| 想让 Agent 做什么 | 在源码目录安装一次 |
| --- | --- |
| 打开论文、加入已有网站、查看插图、检查稿件 | `python3 -I -B tools/install.py --skill-only --apply` |
| 只检查文件与指定日志，完全不启动网站 | `python3 -I -B tools/install.py --paper-check --apply` |

完整技能已包含检查器，通常只装第一项。去掉 `--apply` 可以先预览安装位置。登录页、Windows 连接页、项目库、双稿对照和阅读器右上角都有语言按钮。点击 **English / 中文** 即可切换，窄屏上可能显示 **EN**。所选语言保存在当前浏览器。切换时保留输入内容、搜索、所选文稿、当前页和缩放。文件名、论文正文、审阅意见和编译器原始日志保持原文。

### 交付前查稿

在下载的源码目录中可以先试一次。样稿特意缺少 PDF、章节和图片，报告会标出第 5、6 行。无需安装或改动任何论文。

```bash
python3 -I -B texview.py check skills/texview-paper-check/examples --main trial.tex --lang zh
```

安装技能后，从真实论文目录执行以下命令，换成实际的文件相对路径。省略 `--log` 就不会分析日志。把 `--json` 换成 `--lang zh` 会输出中文 Markdown 清单。

```bash
TV="$HOME/.agents/skills/texview/scripts/texview.py"
python3 -I -B "$TV" check . --main main.tex --pdf build/main.pdf --log build/main.log --json
```

检查器不启动服务、不编译、不登记文件、不联网。它检查 PDF 头尾标记、文件时间、常见的章节、图片与参考文献引用。多个输出无法确定时返回候选。只有 PDF 时无法确认源码新旧。遇到宏、动态路径或扫描上限时应人工核实。时间戳相符不能证明正文已更新。

## 日常阅读

**一个写作项目占一张卡片。** 点击项目，查看其中的正文、补充材料、实验图、表格、Markdown 笔记和 CSV 数据。项目继续使用自己的文件和编译方式。原文件更新后网页自动同步，所有前端资源均可离线使用。

在写作项目里对 Agent 说一句话即可。

> 用 texview 把当前整个写作项目加入我的私人项目库，关联主稿和最新版 PDF，把项目页链接发给我。

如果目录还包含不想公开给库内读者的资料，可以改为「只把这篇论文和引用的图表加入 texview」。已有单篇登记会自动按原登记目录归组，保留旧链接和阅读位置，读取范围不会随升级扩大。

![项目卡片和上次读过的文稿](docs/library-grid.png)

- **继续阅读**。首页显示这台设备上最后读过的文稿，点击「继续读第 N 页」就能接着读。浏览其他项目不会更换续读目标。读过的文稿被新 PDF 覆盖后，首页会显示「有更新」。在单篇阅读器中查看新版后标记消失。浏览器只为这项功能保存文稿标识、版本、总页数和阅读进度，服务器不记录已读状态。
- **快速打开**。按 `/` 筛选当前列表。点击[快速打开](docs/library-search.png)或按 `Ctrl K`（Mac 为 `⌘ K`），可跨项目查找文稿或执行操作。输入多个词，按上下键选择，回车打开，`Esc` 关闭。在项目内也能查找当前项目的图表题注、笔记名和数据文件名。
- **项目导航**。首页点项目名进入概览，点数量直达对应分类。支持按更新时间、加入时间、最近打开或名称排序，切换[列表](docs/library.png)、[深色模式](docs/library-dark.png)和[手机视图](docs/library-mobile.png)。桌面端可收起侧栏。
- **项目资料**。在[项目页](docs/project.png)用「全部文稿」选择主稿、译稿或附录，单看它的图表。目录筛选可进一步缩小范围。打开[插图预览](docs/project-figure.png)后，用缩略图、方向键或[手机左右滑动](docs/project-figure-mobile.png)切换。可下载原图、回到文中查看、预览 Markdown 或[筛选 CSV 数据](docs/project-csv.png)。
- **链接**。项目页的链接按钮会保留当前分类及所选文稿，不含搜索词或子目录条件。从更多菜单可复制项目首页地址，从文稿卡片可复制单篇直达链接。单篇阅读器的「复制本页链接」可直达页码及页内位置，窄屏上点右上角「更多操作」。链接指向当前可用版本，不附带登录口令，也不会赋予新权限。
- **项目管理**支持收藏、改项目名称、归档和恢复。归档不会移动文件或冻结版本，更新会继续同步。网页整理权限单独控制，书签、阅读位置和审阅意见保存在各自的浏览器中。
- **下载**支持单份 PDF、在项目中勾选部分文稿或在首页勾选多个项目。可打包可用的 PDF，或附带插图和题注。ZIP 最多 30 个项目、30 篇论文、128 MiB。整项目打包可额外包含最多 1,000 张独立插图，未生成的 PDF 会跳过。笔记、CSV、Word 和 LaTeX 源文件不收入 ZIP。单篇 PDF 直接下载不受打包限制。

打包 ZIP 前先[核对下载清单](docs/download-review.png)。勾选下载按选择顺序生成，跨筛选保留已选稿，点已选数量可核对并移除。选择「打包整个项目」时会显示当前筛选外的文稿。确认前文件发生变化，需重新核对。待重新编译时，只能下载现有 PDF。

[桌面项目页](docs/project.png) · [手机项目页](docs/project-mobile.png)

### 对照阅读主稿、译稿或附录

当前结果恰好有两份可读 PDF 时，点「对照这两篇」。更多稿件时点「选择两篇对照」，或依次勾选 A、B 两篇，点底部的「对照阅读」，也可以用两栏上方的下拉框换稿。在单篇阅读器中，点标题旁的下拉箭头或从「更多操作」选择同一项目下的对照文稿。

![主稿和附录的并排阅读](docs/project-parallel.png)

- 两侧按纵向阅读进度同步滚动。篇幅或排版相差较大时，可点「已同步」切换到「独立滚动」，分别找到对应段落，再打开同步以保留两边的相对偏移。这里没有按语义对齐译文。
- [手机竖屏](docs/project-parallel-mobile.png)通过 A / B 切换文稿，两份位置分别保留。每栏有独立的页码输入框，也可以从当前页打开完整阅读器。
- 对照期间出现新版，点击「载入新版」更新变化的一侧。对照阅读不会覆盖单篇的阅读位置。要比较同一篇的历史版本，使用阅读器里的「审阅」，可恢复的版本取决于可用快照。

**已启用私人网站**时，直接在同一局域网打开固定网址并登录。可以收藏不含口令的首页或某个项目页。**使用 Windows 临时隧道**时，双击 `texview-library.cmd`，填写服务器和用户名，点击「连接并打开项目库」。SSH 密码在启动器窗口输入。保留该窗口即可查看同一账户的所有项目，关闭后项目清单仍保留。

## 开始使用项目库

### 在可信局域网常驻私人网站

同一台服务器上，写作 Agent 和网站使用同一个 Linux 账户。客户端只需要浏览器，网站直接读取原项目中的 PDF 和图表。服务器使用 Linux、Python 3.11+ 和 systemd 用户服务。

![私人论文库登录页](docs/private-site.png)

1. 在源码根目录运行下面的命令，把示例 IPv4 和子网改为实际值。建议使用路由器的地址保留功能，避免服务器地址变化。首次配置才需要 `--apply`。

```bash
python3 -B tools/install.py --skill-only --apply
python3 -B tools/configure_site.py --bind 192.168.50.20 --network 192.168.50.0/24 \
    --port 8767 --allow-organize --apply
```

2. 在自己的私人终端查看 `~/.texview/site.toml`。文件仅当前用户可读写，保存在源码目录之外。用密码管理器保存 `token`（阅读口令）和可选的 `organizer_token`（整理口令）。不要将配置文件、口令或含口令的网址提交到仓库或截图里。
3. 先确认目标端口空闲。首次安装时把 [站点服务模板](texview-library.service.example) 复制到用户单元目录，再启动。模板使用默认技能路径、默认 `~/.texview` 目录，运行 `library --site`，出错后自动重试。无需同时运行 `serve` 或 `--detach`。

```bash
mkdir -p ~/.config/systemd/user
cp -i texview-library.service.example ~/.config/systemd/user/texview-library.service
systemctl --user daemon-reload
systemctl --user enable --now texview-library.service
systemctl --user is-active texview-library.service
loginctl show-user "$USER" -p Linger
```

4. 如需开机后自动运行且退出 SSH 不影响网站，检查 `Linger=yes`。如显示 `no` 且你有权限，可运行 `loginctl enable-linger "$USER"`，详见 [loginctl 说明](https://man7.org/linux/man-pages/man1/loginctl.1.html)。
5. 在同一局域网打开固定地址，以上示例是 `http://192.168.50.20:8767/`。网站只接受指定网段的来源与配置的主机地址。HTTP 没有传输加密，适合可信网络。不要在路由器配置公网端口转发。若外部设备超时，先核对服务器监听地址、网络隔离和防火墙。需要放行时仅授权可信来源访问对应的 TCP 端口，参考 [Ubuntu 防火墙说明](https://ubuntu.com/server/docs/how-to/security/firewalls/)。

**权限与使用**

- 阅读口令可阅读并下载所有已登记项目，包括已归档的论文。只想分享一篇时请使用单篇预览。
- `--allow-organize` 额外生成独立整理口令。省略该选项则整站只读。可直接用整理口令登录，或点右上角用户图标[临时开启整理权限](docs/private-organize.png)，完成后点「切回只读」。切换会更新浏览器会话和请求校验值。同一浏览器的其他标签页会自动同步权限。
- 整理权限只允许收藏、改显示名、归档和恢复项目。两种口令都不能改论文、查看源码、编译、添加服务器路径或从库中永久移除项目。新增论文继续交给项目里的 Agent。
- 网站重启后地址、口令和项目清单不变，原登录会话失效，需要重新登录。`systemctl --user restart texview-library.service` 可使私有配置变更生效。`systemctl --user disable --now texview-library.service` 可停止网站并取消自动启动，论文和清单保持原状。
- 如从已有的只读后台库迁移，先执行 `python3 -B texview.py status --port 8767 --json` 核对绑定地址、端口、账户与完整的实例 ID。仅当这些都符合预期，才在首次配置时追加 `--adopt-id "$ID"` 保留原口令。配置工具不会覆盖已有文件，也不会替你结束进程。新配置完成后，用 `python3 -B texview.py stop --port 8767 --if-id "$ID"` 正常退出已确认的临时实例，再启动用户服务。

### Windows 临时隧道

1. 在服务器安装本技能。源码目录中执行 `python3 -B tools/install.py --skill-only --apply`。已有的技能会完整备份。写作 Agent 和 Windows SSH 使用同一服务器账户。
2. 把 [通用启动器](client/texview-library.cmd) 单独复制到 Windows 桌面，或从发行包 `texview-windows.zip` 中解压这个文件。电脑只需要 Windows PowerShell 5.1 和 OpenSSH 客户端。
3. 双击，填主机地址和用户名。也可在服务器框粘贴 `author@lab-server` 或 `ssh -p 2222 author@lab-server`。预览行显示登录目标，转发端口由启动器选择。首次连接先在启动器窗口核对服务器指纹。勾选「记住服务器和用户名」才会在连接成功后保存这组连接信息。
4. 在写作项目里让 Agent 登记论文。将来更新同一份 PDF，直接在原来的页面继续阅读。无需给每篇论文建隧道或手动启动服务。

![Windows 打开的本机网页登录页](docs/login-ssh.png)

[深色登录页](docs/login-dark.png) · [窄屏排版](docs/login-mobile.png) · [直接访问服务器时的口令页](docs/login-token.png) · [启动说明与故障排查](client/README.md)

登录页由 Windows 启动器临时提供，只监听本机回环地址。页面不会读取 SSH 密码或私钥。认证通过后，启动器核对项目库实例，使用 60 秒内一次有效的票据进入首页并关闭本机登录端口。阅读窗口通过 SSH 隧道访问服务器。关闭启动器窗口即可断开连接。直接访问服务器的口令页只接受 texview 访问口令。

### 把别的项目加入同一首页

打开「添加项目」，选择「整个项目」或单篇的 LaTeX、Word、仅 PDF，复制指令给该项目里的写作 Agent。可选的文件名或路径只用于在本地生成指令，网页没有添加任意服务器路径的权限。服务器上同一账户、同一 `TEXVIEW_HOME` 的网站约每 3 秒同步一次。看不到新项目时，检查搜索条件、已归档分类和登录账户。

![选择整个项目或只登记一篇文稿](docs/library-add.png)

### 在写作项目里登记

进入写作项目的根目录。只在用户明确授权整目录时使用 `--project`。该模式会持续展示目录及子目录里可识别的文件，包括以后新建的内容。不要登记多项目的公共父目录或混有私人资料的目录。

```bash
TV="$HOME/.agents/skills/texview/scripts/texview.py"

# 整个项目，有主稿时一并指定，保留题注、表格及文中插图的对应关系
python3 -B "$TV" add . --project --name "河流监测" --main manuscript/main.tex --pdf build/main.pdf --json

# 仅开启目录发现，适用于没有主稿的实验产物目录
python3 -B "$TV" add . --project --json

# 以下命令单独登记文稿，也能在同一项目中补充主稿关联
python3 -B "$TV" add . --main manuscript/main.tex --pdf build/main.pdf --name "正文" --json
python3 -B "$TV" add . --docx manuscript.docx --pdf manuscript.pdf --json
python3 -B "$TV" add . --pdf delivery/supplement.pdf --json
```

- 每个项目根目录对应一张卡。已登记主稿和它的子目录里单独登记的译稿、附录会自动归组，分组本身不授予目录读取权限。并列的两个目录不会因为名字相似而合并。多篇稿件分散在子目录时，从同一根目录传各自的相对路径。直接传 `add ./final.pdf` 时使用文件所在目录。若上级目录已明确登记为完整项目，该文件会归入最近的整项目。再次把某个子目录独立登记为项目，父项目会跳过它。只有 `--project` 才会增加目录发现权限，普通 `add` 不会取消之前单独授予的权限。
- 目录发现支持 PDF、PNG、JPEG、WebP、`.md`、`.csv`。显式指定主稿后，该文稿及已引用插图优先展示，避免和自动发现的文件重复显示。只登记目录时不自动读取 Word 或 TeX 源稿。纯文本和表格以安全的文本节点预览，页面不会加载 Markdown 中的远端图片或运行 HTML。
- 授权目录后台扫描最多遍历 12,000 项，检查最多 1,000 个候选文件和 120 份完整 PDF，超限在项目页提示。目录发现跳过隐藏文件、常见缓存、符号链接、硬链接及部分敏感文件名。此过滤不能保证排除所有保密资料。Markdown、CSV 最多预览前 512 KiB。Markdown 最多显示 4,000 行，CSV 按首行表头显示最多 200 行数据、50 列、每格 512 个字符。
- `add .` 自动选取唯一主稿，识别项目的 `.texview.toml` 主稿和输出目录。多篇稿件共用目录时，分别指定 `--main` 和实际 PDF。限定主稿后，可在尚未编译时加入，之后等待产物。仅传 PDF 会跳过同目录其他文件。
- Word 项目明确传 `--docx`，读取标准题注样式和嵌入的 PNG、JPEG。页面来自同名或 `--pdf` 指定的导出文件。不会调用 Office、跟随外部链接或共享 DOCX。不带标准题注的图表可能只在 PDF 里显示。
- 配置常驻站点后，`add --json` 返回 `site_url`、`project_url` 和本次登记的 `page_url`。整项目同时指定主稿时另有 `paper_url`。均不含口令，可用于书签。离线登记也能返回地址，是否在线需另外检查。
- 同一实际目录和主稿重复登记会更新原条目，保留收藏并恢复归档。若只改论文内容，不用再登记。若原目录被替换或移走，条目显示不可用，确认新目录后再让 Agent 登记。
- 默认清单 `~/.texview/library.json` 仅当前用户可读写，采用文件锁和原子替换，最多 300 条。独立环境可设置 `TEXVIEW_HOME`。登记、更名、归档均不写论文目录。网页不能传任意服务器路径添加项目，也不提供源码、提交、日志或编译权限。
- SSH 启动器显式使用 `library --organize --ssh-session`。直接在服务器使用 `library` 默认只读、随机生成访问口令、监听 `127.0.0.1:8767`。本机启动时加 `--organize` 才允许网页整理清单。两者都不导入 `config.toml` 中的其他项目和管理凭据。

```bash
python3 -B "$TV" projects --project --json
python3 -B "$TV" archive "$PROJECT_ID" --project --json
python3 -B "$TV" restore "$PROJECT_ID" --project --json
python3 -B "$TV" projects --json
python3 -B "$TV" remove "$ENTRY_ID" --json
```

`projects --project` 按项目列出，取 `id` 作为 `PROJECT_ID`，同样支持 `star`、`unstar`。旧的 `projects` 逐条列出授权，取 `id` 作为 `ENTRY_ID`。撤销目录发现时只移除 `directory=true` 的登记，原有的单篇登记仍保留。只移除单篇时，若目录发现仍开启，符合条件的 PDF 仍可见。移出整个项目时需核对并移除同一 `project_id` 下的所有授权。`remove` 不删除文件，也不会收回已下载的副本。独立 `preview` 另有自己的权限与生命周期。

### 可信局域网只读访问

需要从手机或其他电脑访问**整个项目库**时，可显式绑定服务器的私网 IPv4。将 `LAN_IP` 设为服务器实际私网地址，运行 `python3 -B "$TV" library --bind "$LAN_IP" --port 0 --detach --json`。返回的 URL 带保密口令，持有者能下载**所有登记项目，包括已归档论文**。HTTP 无传输加密，临时局域网入口禁用网页整理。只分享一篇论文时请用下面的独立预览。管理命令 `open`、`status`、`stop` 使用返回的实际端口，关闭时配合 `--if-id` 核对实例。防火墙限制直连时优先用 SSH 入口。

## 单篇分享与图表直达

在论文项目里对 Agent 说一句话。

> 用 texview 打开当前论文和图表，给我局域网链接。以后每次改完按项目原来的方式编译，我在同一个页面看。

Agent 会把阅读链接直接发给你。电脑、手机或平板连到同一局域网，点开即可。电脑上点「手机扫码」，手机能接着读当前页和栏位。打开某张图后也能扫码看大图。**阅读设备无需安装任何东西。**

![局域网单篇预览](docs/paper.png)

想核对具体改动时，可以直接说「把刚改的那张结果图发我」，或「让我看第 8 页」。Agent 发回的链接会直接打开对应内容。正文和图表仍随原论文项目更新。

## 给写作 Agent 的技能

在 Linux 服务器安装一次即可供不同论文项目使用。已安装新版 `texview` 的 Agent 可直接调用。给其他 Agent 分发时，使用 `dist/texview-skill.zip`，将其中完整的 `texview/` 放到其技能目录，或让 Agent 直接读取解压目录的 `SKILL.md`。完整技能包包含调用说明、操作参考、入口脚本、查稿、临时演示与离线阅读器。论文项目继续管理自己的源稿、插图、编译配置和输出文件。

使用源码版时，从本仓库目录执行 `python3 -B tools/install.py --skill-only --apply` 即可安装到 `~/.agents/skills/texview/`，现有技能会完整备份。已打开的 Agent 如果仍使用旧指令，可让它重新读取 `SKILL.md`。

### Agent 如何启动单篇预览

在正在编辑的论文目录运行以下命令。`TV` 指向实际技能入口。

```bash
TV="$HOME/.agents/skills/texview/scripts/texview.py"
python3 -B "$TV" preview . --detach --json
```

- 直接把返回的 `url` 给用户。只想看图时，使用 `figures_url` 直达图表。自动识别单一主稿、同名 PDF 和引用的图表。主稿在子目录、有多份草稿或使用自定义构建时，Agent 可加 `--main paper/main.tex --pdf out/paper-final.pdf`，路径相对于当前项目。文件在项目中原位读取。
- 仅访问一个项目。默认只发布选中的 PDF 和文中引用的图表。保持源码、日志、其他 PDF 和历史快照私有。忽略全局项目列表与全局管理口令。每个预览有独立的随机阅读口令，链接应保密。只在可信局域网使用，HTTP 传输没有加密。
- 自动选择局域网 IPv4 和可用端口。同一用户、目录、主稿、输出约定、监听参数、模式与脚本版本相同的重复调用会复用原服务。默认在 24000 至 31999 之间尝试空闲端口。支持 `--bind` 指定本机私网地址和 `--port` 指定端口。只有回环地址时不能直接用手机访问。
- `preview` 不执行项目命令。Agent 使用项目已有编译流程，生成或覆盖 PDF 后，页面约每 3 秒检查一次更新，保留页码与缩放。写入不完整时，已打开页面尽量保留上一版。后台服务仅在用户管理目录记录 PID。需要永久保留版本时，显式添加 `--track-pdf`，它会在该项目写快照，并允许查看此文稿的历史。
- 关闭时让 Agent 把同一命令里的 `--detach` 改为 `--close`。也可以用 `stop --port "$PORT" --if-id "$ID"` 关闭确定的实例，其他预览继续运行。

| 返回的状态 | 含义 |
| --- | --- |
| `ready` | 已识别到完整 PDF，已跟踪的输入比它早或时间相同 |
| `stale` | 主稿、引用的章节或插图比 PDF 新，需按项目流程重新编译 |
| `missing` / `pending` | 等待产物，或文件尚未写入完整、结构不符合要求 |
| `ambiguous` | 同名文件不能可靠区分，需指定 `--pdf` |

### 直达某页、图表或正文

在同一条 `preview . --detach --json` 命令后最多加一个定位选项。定位信息仅用于当前链接，其他设备保留各自的阅读位置。

| 选项 | 点击返回的 `url` 后 |
| --- | --- |
| `--page 8` | 打开 PDF 的第 8 页。超出当前总页数时显示末页并提示 |
| `--figure 'fig:results'` | 直接看这张图。也接受表格标签、图像相对路径、唯一文件名或图表列表中的序号 |
| `--find 'sampling intervals'` | 搜索正文，定位并高亮首个匹配。适用于有可搜索文字层的 PDF |

图表序号按图和表的混合引用顺序从 1 开始，可能与论文印刷编号不同。优先用 LaTeX 标签。同名或缺失时会回到图表列表。返回的 `paper_url` 始终打开普通正文，`figures_url` 可打开全部图表。

定位字符串最多 180 字符。浏览器读完会清除地址栏中的定位片段。检索短句不随 HTTP 请求发送，也不会留在后台服务命令行中，但启动命令、共享链接和对话记录都可能包含该短句。保密内容建议在阅读器内搜索。扫码交接使用 60 秒内一次有效的票据。阅读设备需要能访问服务器的局域网地址。

### 在手机上阅读与写意见

- 首次在窄屏打开单篇论文时，默认按「正文」适宽。阅读器抽样测量 PDF 两侧空白。双栏论文可选「分栏」，翻页箭头依次进入左栏、右栏和下一页。点底部的「左栏」或「右栏」在同一高度切换。分栏适合宽度接近的两栏，遇到通栏图、复杂排版或扫描件可切回「适宽」。显示方式不会改动原 PDF。
- 拖动页底进度条跳页，金色标记表示变化页。刷新后可点上方变化页标签直接检查，或点「对比上一版」「对比确认版」。对比需要旧稿仍在当前标签页中，或可读取匹配的历史快照。
- 带文内链接的图号、文献和章节可直接点击。跳转后点「返回第 N 页」回到原处。PDF 内的网页链接、外部文档和脚本不会作为阅读器跳转执行。
- 点「写意见」或按 `N` 标记当前页。也可选中文字后点「批注选段」，或从图表详情按标签写意见。原文默认不保存，勾选时最多保留 300 个字符。写意见时检测到新版会先提示，保存或关闭后再刷新。意见始终关联打开编辑框时的版本。
- 在「审阅」点意见可回到对应位置，点笔形图标可修改或删除。勾选后点「复制清单」即可交给 Agent。此前版本可在「本机记录」找回。同一浏览器、同一地址的多个标签页可以合并各自新写的意见，同时编辑同一条意见时以最后保存的内容为准。手机扫码只传递目标位置，不同步本机意见、书签或确认状态。

[变化页导航](docs/changes.png) · [手机分栏](docs/column-mobile.png) · [选段批注](docs/note-mobile.png)

### 给 Agent 指出具体位置

![保留原图，在低点框出希望修改的范围](docs/demo-annotation.png)

1. **围着图表写意见**　在项目预览或正文的「图表」中打开一张图，点「写意见」。拖动框住图例、曲线或数字，点一下可标一个位置。点加号放大，点手掌可平移，再点一次继续标记。点百分比恢复适应窗口。关联主稿的插图与正文共用记录，独立图片的清单保存在自己的预览里。
2. **直接在 PDF 上标记**　点底部的框选图标或按 `R`，在页面拖动或点按。`Esc` 取消。按 `N` 可给当前页写意见。编辑框内可重新框选，或聚焦图片后用方向键移动、按住 Shift 调整大小、按 Delete 清除标记。
3. **一张图连续改几处**　按需添加「标注」「配色」「数据」等类别或勾选「优先处理」。点「保存并继续」就在原图上接着标，前一个框会变淡。`Ctrl Enter` 保存，`Ctrl Shift Enter` 保存并继续。关闭后重开同一位置可恢复本标签页的未完成草稿，刷新后草稿消失。
4. **交给 Agent**　点「审阅」或「写意见」旁的数量，点一条可回到标记处。可筛选、编辑、标为已处理或重新打开。单条复制用该行的复制图标。「复制清单」按勾选状态汇总，筛选仅改变列表显示，隐藏行仍可能在清单里。已处理的意见、已替换图片的旧标记自动排除。复制后自行粘贴给 Agent。
5. **需要图片时**　点「标记图」下载局部 PNG。图片包含标记周围的一小片内容，发送前请核对。保存意见和复制文字都不会自动生成图片或上传文件。

坐标以左上角为原点，向右、向下为正方向。原图标记相对于图文件本身，正文或表格节选中的位置换算到整张 PDF 页面。插图文件本身的页码和论文页码会分开标注。若图文件已更新，旧标记会隐藏，原意见保留供回看。

[中文深色编辑器](docs/demo-annotation-zh.png) · [手机标记图表](docs/demo-figure-mobile.png) · [意见清单](docs/demo-feedback.png)

### 论文图表

工具栏的「插图」或「图表」按论文引用顺序展示。可以按图注、标签、文件名筛选，按最近更新时间排序，放大、前后切换、下载原图。点击「在文中定位」，会在当前 PDF 中查找图注并跳页。更新原图无需重启，早于插图的 PDF 会提示「待重新编译」。

![图表浏览器](docs/gallery.png)

支持常见的 `\input`、`\include`、`\subfile`、`\graphicspath` 和 `\includegraphics` 字面路径。可单独查看 PDF、PNG、JPEG、WebP。LaTeX 排版的表格和没有独立图片的图形按图注定位。短文稿可在图表页直接查看图注附近的 PDF 节选，超过 36 页的文稿（窄屏为 18 页）点「在文中定位」后再查找。宏展开、条件分支、复杂排版、数学图注、外部路径和扫描件可能无法完整识别。不会执行 TeX 来推算路径。正文以项目 PDF 为准。每篇最多索引 256 项，受限时会提示。图表中的源文件有可能比已编译正文更新。

[手机阅读](docs/paper-mobile.png) · [手机图表](docs/gallery-mobile.png) · [手机大图](docs/figure-mobile.png)

## 可选的完整工作台

需要在同一个端口管理多篇论文、查看源文件、构建诊断或自动编译时，可使用 `serve`。阅读权限范围比单篇 `preview` 更大。可用完整的 `texview-linux.tar.gz` 或直接运行本目录副本。Windows 和跨平台 SSH 客户端仅供需要隧道的场景使用，详见 [客户端指南](client/README.md)。

需要 Linux 和 Python 3.11+。前端资源均在 `scripts/static/`，无需 pip、npm、CDN 或浏览器扩展。从本仓库或完整发行版的 `texview/` 目录运行以下命令。

```bash
# 查看已有论文，不启动任何编译器
python3 texview.py serve "$PAPER_DIR"

# 运行自带的英文三页示例，需要本机的 pdfLaTeX 或 latexmk
python3 texview.py serve examples/minimal --build

# 同端口提供中英文两个项目，后台运行
python3 texview.py serve examples/minimal examples/chinese --build --detach --port 8767
python3 texview.py status --port 8767
python3 texview.py open --port 8767
python3 texview.py stop --port 8767
```

上面两条前台启动命令是独立示例。按 `Ctrl+C` 退出前台实例。默认端口为 **8766**，默认监听 IPv4 的所有网卡。每次启动生成随机查看口令。通过 `list --all --json` 预查全部发现的 PDF、文本、历史和扫描是否受限。终端打印局域网登录链接和文本二维码，手机连接同一网络后扫码。需要固定口令时可用私有配置或 `--token`。端口占用会直接报错，可另选 `--port`。

**完整工作台的查看链接属于访问凭据。** `serve` 默认可看项目中的 PDF、源码、文本、构建记录和日志。分享前检查整个目录，图表、草稿和历史 PDF 也可能可见。仅共享 PDF 时加 `--pdf-only`。只想分享定稿时，请使用仅包含目标 PDF 的发布目录。`--main` 只选择主稿，不限制可访问的 PDF。各个项目应分开传入根目录，避免同名主稿回退到其他稿件的 PDF。显式 `--no-token` 才启用匿名阅读。不要将服务直接暴露到公网。

## Agent 改稿后的审阅流程

**先选择谁负责编译。** 如果 PDF 由 Agent、编辑器或自己的构建脚本更新，直接只读预览即可。想在覆盖后对比旧 PDF，须提前开启外部跟踪。想让 texview 负责编译时，选择自动构建。

| 使用方式 | Linux 命令 | 项目目录写入 |
| --- | --- | --- |
| 默认只读 | `python3 texview.py serve "$PAPER_DIR"` | 无 |
| 跟踪外部 PDF | `python3 texview.py serve "$PAPER_DIR" --track-pdf` | 只保存 PDF 快照和元数据 |
| 自动编译 | `python3 texview.py serve "$PAPER_DIR" --build` | 更新 PDF，保存快照和元数据 |

1. 确认当前版本适合作为起点后，在「审阅」点 **确认此版**。只有主动确认才会移动基线。即使连续编译多次，默认对比的仍是上次确认版与当前版。
2. 继续阅读。页面每 3 秒检查状态，打开新版时尽量保留页码、页内位置和缩放。点击变化提示栏可以直接对比，也可在「审阅」里切到「上一版」或「自选两版」。对比时收到新版会保留原来的两栏，点击「打开最新版」后再切换。
3. 点击变化页或按 `J`、`K` 逐个检查。「只看变化」可切换为全部页面。左右两栏按匹配的页码和页内位置同步滚动，可关闭同步。开启「像素差异」后，旧版用红色、新版用绿色标记。窄屏可在同一位置切换新旧版本。删页和插页会提示哪一侧没有对应内容。
4. 勾选交给 Agent 处理的页面，点笔形图标输入简短意见。可在诊断行点加号附上问题，点 **复制清单** 后将生成的 Markdown 粘贴给 Agent。清单包含项目、文稿、版本、页码、意见和所选诊断。复制前仍应检查敏感内容。浏览器禁止剪贴板写入时，可从文本框手动复制。
5. 在「本机记录」可回看、复制、修改或删除以前的意见。确认版本、勾选、意见、书签以文稿和版本标识关联，保存在当前浏览器的 IndexedDB 中。不会上传审阅信息或把 PDF 存入浏览器数据库。不同设备、浏览器、主机名或端口的记录相互独立。清理站点数据会移除本地记录。

**历史能恢复到什么程度**　完整工作台的只读模式能读取已有快照。单篇预览默认不开放项目历史。未归档的 PDF 被覆盖后，如果旧内容仍在当前标签页的内存里，可临时对比上一版。重载后只能凭记录寻找可用快照，找不到会提示旧版缺失，仍可查阅保存的意见。每次确认不会触发服务器写入。

**外部跟踪范围**　有主稿时只跟踪匹配明确的 PDF，避免把图表当成文稿。没有主稿、没有指定 `main` 且扫描完整的纯 PDF 项目会跟踪其中的独立 PDF。每秒观察一次，连续两次稳定后校验文件头、交叉引用位置、结束标记及复制前后文件身份。相邻内容相同的版本复用快照。每份最多 512 MiB，不会调用编译器。写入尚未完成时保留上次可读版本。短暂出现后即被覆盖的中间产物可能不会留存。历史需要自行管理，时间线显示 PDF 合计用量，不计元数据与可选源码副本。

**变化页识别**　先匹配规范化正文和图像，再检查低分辨率页面像素，尽量忽略插页引起的页脚数字变化。连续大段改写、重复页、扫描件、字体替换和很细小的图形变动会影响判断。标为「需核对」的页码请人工复查。桌面超过 48 页或窄屏超过 18 页的文档可手动开始或取消检查，阅读时不会自动扫描整份长文稿。

## 阅读、源码与诊断

- 左栏分「文稿」「导航」「审阅」，可以收起、拖动宽度、双击分隔条复原。文件多时可按路径筛选。导航支持 PDF 内置目录、缩略图和本机页码书签。没有内置目录的论文可直接用缩略图。
- 工具栏支持翻页、页码跳转、适宽、适页、缩放和下载。手机竖屏在底部操作，支持双指缩放、双击放大和轻点留白进入专注阅读。亮暗主题只改变界面，另可在「更多操作」选暖色阅读。
- `Ctrl/⌘ + K` 打开快速操作，`Ctrl/⌘ + F` 搜索 PDF 并显示上下文。结果有高亮，最多保留 5,000 条。只有图片的扫描件无法做文本搜索。`F` 进入专注阅读，`B` 切换本页书签，`Esc` 退出当前视图。
- 「审阅」中的时间线可点击时间预览单版，勾选两版后点「对比所选」。点「源码对比」可选择工作区文本、源码快照或 Git 提交，支持并排、统一和按章节折叠。先用「读取最近提交」获取 Git 历史。勾选两份含源码的快照会优先比较这两份，点击 Git 提交则默认与工作区比较。旧版 `/diff?p=项目标识&a=文件A&b=文件B` 链接继续可用，参数应做 URL 编码。
- 点「构建与诊断」查看实时日志、暂停跟随或复制。错误优先显示，支持 Error、Overfull、Underfull、引用未定义、缺少引文、缺少字体等分类。点问题跳到只读源码，点击行号或用 `Ctrl/⌘ + G` 定位，可复制 `相对路径:行号`。超长源码分段预览。
- 允许查看源码且当前没有服务内构建记录时，诊断面板也会读取主稿或匹配 PDF 旁边最新的同名 `.log`，只读取末尾 512 KiB，标出时间及过期风险。外部日志只能反映工具留下的内容，无法保证与最新 PDF 对应。

### 实际界面

截图由 Firefox 通过本机 HTTP 服务直接渲染临时示例生成。测试配置阻断外部网页资源，手机图使用 390 像素宽的浏览器视口。

| 桌面阅读与手机阅读 | 版本和诊断 |
| --- | --- |
| [桌面阅读器](docs/reader.png) · [手机搜索](docs/mobile.png) · [中文暗色界面](docs/chinese.png) | [双栏版本与差异高亮](docs/versions.png) · [定位源码错误](docs/diagnostics.png) · [源码对比](docs/diff.png) |

![texview 双栏历史版本对比](docs/versions.png)

## 用 SSH 打开私密文稿

普通局域网访问采用 HTTP，口令不能加密传输。私密场景建议仅监听回环，电脑端用系统 OpenSSH 建立加密通道。

### Windows 按目录启动完整工作台

`texview-papers.cmd` 会读取已有的普通连接设置作为初值。服务器脚本填新版 `texview.py` 的绝对路径，可在服务器的新版目录运行 `realpath texview.py` 确认。论文目录填服务器上的某个文件夹，无需加引号。目录经 SSH 标准输入传递，支持中文和空格。选定模式后点「打开论文」，不要求另行启动 `serve`。

默认只读，服务随 SSH 窗口关闭。可为指定项目单独启用外部跟踪或自动编译。勾选「服务器后台常驻」会在 Linux 上写入 PID 文件，关窗后继续运行，在项目列表使用「停止后台」结束。重连需要匹配同一账户、项目、模式和实例，停止前会校验实例 ID。更改常驻项目的配置前请先停止该实例。

本机的项目列表为 `%LOCALAPPDATA%\texview\projects.json`。优先复用原来的本地端口，若已占用会提示并临时换端口，原地址的审阅记录保留。远端冲突会改用其他端口。仅关闭浏览器标签页不会结束 SSH 进程。

### 连接已有服务

以下命令适用于手动启动后通过 SSH 连接的场景。

```bash
# 在服务器上运行
python3 texview.py serve "$PAPER_DIR" --bind 127.0.0.1 --detach
```

将整个 `client/` 目录复制到阅读电脑。电脑不需要安装 Python。

| 平台 | 打开方式 | 重新设置 |
| --- | --- | --- |
| Windows | 双击 `texview.cmd`，使用系统 PowerShell 和 OpenSSH | 双击 `texview-setup.cmd` |
| macOS | 双击 `texview.command` | `./texview.command --setup` |
| Linux | 双击 `texview.desktop`，桌面环境可能要求允许启动此文件 | `bash texview.sh --setup` |

**Windows 一键试读**　双击 `texview-example.cmd` 可以直接启动英文示例，无需预先执行服务器启动命令。它会复用本机保存的 SSH 目标和脚本路径，临时为两端选择端口，在服务器回环地址启动带 `--build` 的示例。远端端口冲突时自动重试，普通连接配置不变。关闭窗口后临时服务随 SSH 退出，示例的 PDF 和历史保留。需使用配套的新版脚本和示例目录。

普通连接首次输入 `用户@服务器` 或 SSH 别名、远端和本地端口、服务器上本脚本的路径。若直接运行工作区副本，请输入它的绝对路径。默认路径适用于下方的技能安装。若 SSH 端口、密钥或跳板机有特殊设置，先在系统 SSH 配置中定义别名，然后输入该别名。

启动器会在本机 `127.0.0.1` 建立转发，向服务器上的同用户 texview 领取 **60 秒内有效且只能使用一次** 的阅读票据，核对实例后打开浏览器。首次连接须核实主机指纹，SSH 密码、密钥口令由系统处理。保留窗口，关闭窗口或按 `Ctrl+C` 结束隧道。网络中断时最多重连三次。

服务器 SSH 账户应与服务运行账户一致，允许本地转发及运行远端 `python3 ... open --ssh-session`。默认局域网模式也可以同时使用启动器。若显式绑定某个非回环网卡，回环转发将不可达。手机无法通过扫码直连服务器的回环地址。

连接信息位于 Windows 的 `%LOCALAPPDATA%\texview\connection.json` 或 macOS/Linux 的 `$XDG_CONFIG_HOME/texview/connection`（默认 `~/.config/texview/connection`）。不存储口令。Windows 若组织策略限制脚本，请使用获准的签名或执行环境。

## 编译与权限

默认只读，不运行 Git、TeX、latexdiff 等项目命令，也不在项目目录生成文件。请仅为可信项目启用下列功能。

| 开关 | 效果 |
| --- | --- |
| `--track-pdf` | 跟踪外部编译结果并保存稳定快照，与 `--build` 互斥 |
| `--build` | 初次构建缺失或过期 PDF，监听 TeX 和记录到的项目输入，成功后写入 PDF 与历史 |
| `--allow-build-button` | 允许管理会话点击构建，可独立于自动编译开启 |
| `--allow-git` | 允许查看根目录内普通 Git 仓库的提交，使用 `git show` 获取 TeX，不切换工作区 |
| `--snapshot-source` | 成功构建时另存实际使用的 TeX 输入，仅在启用构建时生效 |
| `--allow-latexdiff` | 允许管理员从选定的两份 TeX 文本生成修订 PDF，结果单独出现在历史里 |
| `--allow-projects-under DIR` | 允许管理员增删 DIR 下的实际子目录，可重复。移出项目保留磁盘内容 |
| `--admin-token` | 独立管理口令，不能与查看口令相同。管理开关开启且未配置时生成并在启动终端显示一次 |
| `--verbose` | 打印已去掉 URL 查询串的访问日志 |

扫码默认仅有阅读权限。点击右上角用户图标输入管理口令。管理按钮和接口都检查独立授权。登录使用 HttpOnly、SameSite 会话，首次登录后清理地址栏。服务重启后旧会话和旧随机口令失效，重新执行 `open` 获取当前链接。

### 编译策略

检测到 ctex、xeCJK、fontspec 或 XeLaTeX 指示时优先使用 XeLaTeX，其余使用 pdfLaTeX。若安装了 latexmk，自动模式由它调度。直接引擎作为后备，复杂参考文献、索引和交叉引用建议安装 latexmk 及相应工具。中文示例需 ctex、XeTeX 和 Fandol 字体。

默认 800ms 防抖，一个主稿同一时间只运行一次。构建途中继续编辑会合并为后续一次构建。超时默认 600 秒，可用 `--build-timeout 120` 和 `--debounce 1` 调整。失败时保留上次成功的 PDF。

构建在临时副本中进行。执行子进程需要 Linux Landlock ABI 3+，当前支持 x86_64、aarch64 和 riscv64。工具链只获得必要的系统运行资源和项目副本权限，禁用 shell escape 和自动加载 latexmk 初始化脚本。隔离不可用时构建失败，阅读仍可用。依赖项目外路径、自定义用户目录字体、特殊工具链或 shell escape 的论文，可用已有构建流程生成 PDF，再由 texview 只读查看。

成功后默认在主稿旁发布同名 PDF，并在项目 `.texview/history/` 保存快照和元数据。历史保留至手动归档或清理，旧版 `主稿名_日期_时间.pdf` 仍可读。修订稿使用选定源码替换临时副本中的右侧文件，其余资源来自当前项目。单独对比章节时，程序会借用当前主稿的导言区，并校验该章节参与了此次编译。它不重建历史版本的全部依赖。

### 项目配置

在项目根目录放置可选的 `.texview.toml`，修改后重启实例。省略 `main` 时自动发现包含 `\documentclass` 的主稿。各编译选项可用 `--engine`、`--main`、`--extra-arg=-synctex=1`、`--output-dir` 覆盖。

```toml
[build]
engine = "auto"
main = "main.tex"
extra_args = ["-synctex=1"]
output_dir = "out"
```

支持 `auto`、`pdflatex`、`xelatex`、`latexmk`、`latexmk-xelatex`。额外参数只接受受支持的单项选项。路径相对于项目根目录，不能通过符号链接逃逸。显式输出目录优先，其次匹配主稿同目录的 PDF，再回退到项目内最新的同名 PDF。

### 全局配置

可选文件为 `~/.texview/config.toml`。建议目录权限 700、配置文件权限 600。CLI 参数优先，显式传入目录时替换配置中的常用目录列表。可以用 `TEXVIEW_HOME` 改变配置和后台 PID 目录。

```toml
port = 8766
bind = "0.0.0.0"
projects = ["~/papers/first", "~/papers/second"]
# token = "填写私密的固定阅读口令，省略时自动生成"
# admin_token = "独立管理口令"
```

## 管理与部署

```bash
python3 texview.py list "$PAPER_DIR" --all --json
python3 texview.py serve "$PAPER_DIR" --build --allow-build-button --snapshot-source --detach
python3 texview.py status --port 8766 --json
python3 texview.py open --port 8766
python3 texview.py stop --port 8766
```

自动化中可用 `status --json` 读取 `id`，在 `stop` 后加 `--if-id "$INSTANCE_ID"` 限定只停止该实例。

前台服务通过 Linux 本地抽象套接字提供同用户控制，后台模式另写 `~/.texview/texview-端口.pid`。停止命令通过控制通道请求服务正常退出，不读取 PID 后直接杀进程。局域网没有 HTTP 停服入口。

在管理会话中，顶部加号可动态增删已授权的子目录，仅影响当前实例。程序化管理支持 `POST /api/projects`，使用管理口令的 Bearer 认证和 JSON 请求体。添加请求为 `{"action":"add","root":0,"path":"子目录"}`，其中 root 为授权父目录的零基序号。移出请求为 `{"action":"remove","p":"项目标识"}`。浏览器会话还应携带 `/api/state` 提供的 `X-Texview-CSRF`。

### 技能安装与回滚

可直接在当前目录运行。迁移到 Linux 服务器时，建议使用完整的 `texview-skill.zip`，保留入口脚本、检查器、演示与离线资源的相对位置。作为技能安装时，可先预览目标目录和备份位置。

```bash
python3 tools/install.py
python3 tools/install.py --skill-only --apply
```

省略 `--skill-only` 可安装含示例、文档、客户端与开发工具的完整版。默认安装到 `~/.agents/skills/texview/`，也可用 `--target` 指定其他技能目录。安装器会校验离线 PDF.js 资源，将原技能保留为带时间戳的备份，不重启进程。回滚前停掉自己要替换的实例，将新版移至另一目录，再把安装器打印的备份目录改回原名。

### 完整工作台的 systemd 用户服务

这里只适用于 `serve` 工作台。常驻私人论文库另用 [texview-library.service.example](texview-library.service.example)，两个单元不能共用同一端口。

先安装技能并在全局配置中填写非空的 `projects`。模板默认只读，启动日志不包含口令或二维码。若需编译，在单元的 `ExecStart` 追加对应开关，并按需配置 TeX Live 的 `PATH`。

```bash
mkdir -p ~/.config/systemd/user
cp texview.service.example ~/.config/systemd/user/texview.service
systemctl --user daemon-reload
systemctl --user enable --now texview.service
python3 ~/.agents/skills/texview/scripts/texview.py open
```

用 `systemctl --user stop texview.service` 停止，日志用 `journalctl --user -u texview.service` 查看。若使用自定义安装路径或 Python 解释器，请同步更新单元。

## 常见问题

- **端口被占用**　单篇 `preview` 不指定端口时会自动避开占用。Windows 常用项目入口会自动换端口。手动启动时改用 `--port 8767`，管理命令和 SSH 启动器同步调整。不要停止不明进程。
- **手机访问超时**　确认同一局域网、服务器监听地址、路由器的客户端隔离、防火墙入站规则及多网卡地址。只向可信子网开放所选 TCP 端口，避免关闭整个防火墙。
- **中文编译失败**　确认 `xelatex`、`kpsewhich ctexart.cls` 和字体。用自带中文示例区分工具链问题与论文特有问题。
- **只看到指定文稿和题注**　项目页右上角「指定文稿」表示此前只登记了这几篇。若想连同子目录中的实验图、笔记和 CSV 一起查看，确认目录适合整库展示后，让 Agent 在该项目根目录执行 `add . --project --json`。
- **旧版 PDF 或没有 PDF**　检查当前主稿和输出目录。没有 `--build` 时不会触发自动编译。只读模式能发现外部编译产生的文件。
- **没有 Git 或修订功能**　检查显式开关、管理角色、程序是否在 PATH 内。外部 Git 工作树、指向项目外的 `.git` 和缺失的历史源码不会自动加载。
- **大项目扫描受限**　索引按目录和文件时间戳更新，默认最多扫描 12,000 个条目、32 层目录。构建输入总量上限 512 MiB，文本预览上限 2 MiB。可缩小项目根目录或指定主稿。临时文件、隐藏目录和历史目录不会被当作新项目扫描。
- **二维码被截断**　加宽终端，使用支持 Unicode 方块的等宽字体，再执行 `open`。口令很长时可直接复制登录链接。
- **端口被占用，同时提示当前用户没有实例**　占用的可能是其他服务。需要普通连接时可执行 `python3 texview.py serve examples/minimal --build --bind 127.0.0.1 --port 0 --detach`，把终端 URL 中系统分配的端口填入启动器的远端端口栏。Windows 本地端口若可用可以保留。管理命令也应使用实际分配的端口。
- **无法建立 SSH**　核实同一用户、实际脚本路径、主机指纹、端口转发权限和本地端口。电脑端口可以与服务器端口不同。使用普通连接入口时，远端服务须已启动。
- **浏览器离线阅读问题**　使用近期版本的 Firefox、Chromium 或 Safari，确保完整复制静态目录及 Worker，勿直接打开 HTML 文件。断外网时仍需有到服务器的局域网或隧道连接。

## 验证与打包

升级时保留整个 `scripts/` 目录。`scripts/texview.py` 负责启动，`scripts/texview_core/` 保存服务端模块，`scripts/static/` 包含离线阅读器。原有命令、项目清单、阅读进度和备注无需迁移。若复制后无法启动，运行 `python3 -I -B texview.py doctor --json` 查看缺失或异常的文件。

首页每 3 秒查询一次精简状态，有变化时再获取完整项目列表。阅读中的文稿单独判断更新，同项目的其他 PDF 变化时不会打断当前备注。详见[模块说明与性能实测](docs/architecture.md)。运行 `python3 -I -B tools/benchmark.py --rounds 15` 可以用临时样本复测，不会读取私人项目库。

```bash
python3 -m unittest discover tests
python3 tools/check_preview.py
python3 tools/check_library.py --screenshots /tmp/texview-library-captures
python3 tools/check_library_ssh.py
python3 tools/check_login.py --screenshots /tmp/texview-login
python3 tools/check_login.py --powershell pwsh
python3 tools/check_login.py --browser chromium --powershell pwsh
python3 tools/check_library.py --browser chromium
python3 tools/check_live.py --build
python3 tools/check_browser.py --screenshots /tmp/texview-captures
python3 tools/check_browser.py --browser chromium
node tools/check_ui.mjs
python3 -B tools/package.py --build
(cd dist && sha256sum -c SHA256SUMS)
```

- `check_login.py` 验证口令、过期票据、原页码、私人站点整理权限切换、重启后保留口令和收藏。可选 `--powershell pwsh` 用 Linux PowerShell、浏览器和临时回环 OpenSSH 服务运行生成的脚本，覆盖字段校验、取消、失败重试、自动隧道、记住连接和跳转。原生 Windows 双击与密码交互需另在 Windows 验证。
- `check_library.py` 与 `check_login.py` 默认使用 Firefox 和 geckodriver，也接受 `--browser chromium`。项目库测试使用临时示例和本机端口，验证目录归组、增量发现、按文稿筛选、快捷搜索、续读和更新标识、题注与缩略图、笔记和 CSV、双稿联动与独立定位、热更新、项目与文稿两级 ZIP 下载、归档恢复和窄屏显示。可选 `check_library_ssh.py` 使用临时目录、临时密钥与只监听回环的 OpenSSH 服务，要求本机有 ssh、sshd 和 ssh-keygen。两者都不需要用户的 SSH 密码。
- 标准库单元测试覆盖发现与缓存、过期判断、路径和口令、Range、构建调度、日志、版本、外部跟踪、SSH 身份校验和安装回滚。真实编译和 Git 用例需要相应系统程序。可选的 `latexdiff` 实测需要 `pdflatex` 和 `latexdiff` 都在 PATH 中。
- `check_preview.py` 在临时目录验证复用、端口冲突及隐私边界。显式加 `--lan` 可短暂启动带随机口令的英文示例，通过本机局域网地址请求后自动关闭。`check_browser.py --preview-only` 单独测试单篇预览、定向链接、文内引用、图表、手机分栏、扫码票据、选段批注和外部编译更新。
- `check_live.py` 在临时示例副本和随机回环端口运行，验证英文示例一行启动、二维码、端口冲突、票据、分段传输、自动更新、错误定位和常驻服务重连。该测试直接使用启动器协议，无需登录服务器。
- `check_browser.py` 默认使用 Firefox 和 geckodriver。也可以用 `--browser chromium` 配合 Chrome 或 Chromium 与同版本的 ChromeDriver，额外测试设备仿真和双指缩放。可用 `FIREFOX`、`GECKODRIVER` 或 `CHROME_BIN`、`CHROMEDRIVER` 指定可执行文件。测试需要可用的浏览器环境、TeX 工具和回环端口权限。它会运行临时副本，检查多次更新、短时断线、书签、意见、对比、搜索、外部版本、插页与删页。模拟触控无法覆盖真实手机的所有行为。
- 可选客户端测试分别为 `node tools/check_ui.mjs` 和 PowerShell 中的 `./tools/check_launcher.ps1 -TestPort`。它们测试页面配对、Markdown 输出、搜索偏移和启动器项目配置。运行查看器无需安装这些测试工具。
- `tools/package.py` 默认只预览。加 `--build` 时在临时目录按明确的文件清单组装，核对通用启动器、离线资源和文档链接。源码包和 Linux 完整包会分别解压、启动命令行并跑完单元测试，通过后才更新 `dist/` 与校验值。

### 选择分发文件

| 文件 | 内容 |
| --- | --- |
| `texview-source.zip` | 可用于公开代码仓库的源码目录，含演示截图、三个示例源文件、测试、通用客户端、Git 忽略规则和 PDF.js 许可说明。根目录的 Python 入口为普通文件 |
| `texview-skill.zip` | 供写作 Agent 安装，含离线阅读器和检查器 |
| `texview-paper-check.zip` | 独立查稿技能，只含文本文件，供不需要网站的工作流使用 |
| `texview-windows.zip` | Windows 项目库启动器和可选的单项目工具 |
| `texview-client.zip` | 包含 Windows、macOS、Linux 入口的电脑端合集 |
| `texview-linux.tar.gz` | 完整 Linux 目录，保留命令入口的相对符号链接 |

准备公开仓库时，解压 `texview-source.zip` 到空目录，检查其中的 `texview/` 内容和截图，仅使用这个目录。不要把论文工作区、服务器账户配置、个人启动器或带口令的阅读链接提交到仓库。打包脚本只在本机生成文件，不会连接或发布到 GitHub。部署和阅读仍由自己的服务器与本地客户端完成。

修改登录页、`tools/connect.html` 或 `tools/library_windows.ps1` 后执行 `python3 -B tools/library_launcher.py` 重新生成通用启动器。新增服务端模块和网页资源时更新 `scripts/texview_core/installation.py`，新增示例、文档或测试时更新 `tools/public_source.py`。第三方资源升级后需重新审阅清单、许可证和校验值。

## 离线资源

[Mozilla PDF.js](https://github.com/mozilla/pdf.js) 采用 Apache-2.0。此包使用 Firefox 162.0 中的 PDF.js 7.0.182 核心、Worker 及相配套的字体、字符映射和解码器，HTTP 传输由本地代码接入 `PDFDataRangeTransport`。来源、许可证和校验清单见 `scripts/static/vendor/pdfjs/`。终端二维码由标准库实现，参照 [QR Code 容量表](https://www.qrcode.com/en/about/version.html) 和 [纠错分块参数](https://www.thonky.com/qr-code-tutorial/error-correction-table)。
