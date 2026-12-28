param([switch] $Setup, [switch] $Example, [string] $ProfileId, [switch] $StopProject)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'texview-profiles.ps1')
$directory = Join-Path $env:LOCALAPPDATA 'texview'
$file = Join-Path $directory 'connection.json'

function Read-TexviewSetting([string] $label, [string] $default) {
    $answer = Read-Host "$label [$default]"
    if ([string]::IsNullOrWhiteSpace($answer)) { return $default }
    return $answer.Trim()
}
function Test-TexviewInstance([int] $port, [string] $expected) {
    $client = [System.Net.Sockets.TcpClient]::new()
    try {
        if (-not $client.ConnectAsync('127.0.0.1',$port).Wait(5000)) { return $false }
        $stream = $client.GetStream()
        $stream.ReadTimeout = 5000
        $stream.WriteTimeout = 5000
        $request = "HEAD /api/state HTTP/1.1`r`nHost: 127.0.0.1:$port`r`nConnection: close`r`n`r`n"
        $bytes = [System.Text.Encoding]::ASCII.GetBytes($request)
        $stream.Write($bytes,0,$bytes.Length)
        $reader = [System.IO.StreamReader]::new($stream)
        for ($n = 0; $n -lt 100; $n++) {
            $line = $reader.ReadLine()
            if ([string]::IsNullOrEmpty($line)) { break }
            if ($line -ceq "X-Texview-Instance: $expected") { return $true }
        }
        return $false
    } finally {
        $client.Dispose()
    }
}

try {
    $ssh = (Get-Command 'ssh.exe' -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    $paper = $null
    if ($StopProject -and -not $ProfileId) { throw '请选择要停止的常驻项目。' }
    $configure = -not $ProfileId -and ($Setup -or (-not (Test-Path -LiteralPath $file)))
    if ($ProfileId) {
        if ($Example -or $Setup) { throw '项目启动不能同时选择示例或设置。' }
        $paper = Get-TexviewPaper $ProfileId
        $target = $paper.target
        $remotePath = $paper.remotePath
        $remotePort = [int]$paper.remotePort
        $localPort = [int]$paper.localPort
        if (-not $remotePort) { $remotePort = Get-Random -Minimum 49152 -Maximum 65536 }
    } elseif ($configure) {
        Write-Host '首次设置。SSH 认证由 Windows OpenSSH 处理。'
        $target = (Read-Host 'SSH 用户与主机或 SSH 别名').Trim()
        if ($Example) {
            $remotePort = '8766'
            $localPort = '8766'
        } else {
            $remotePort = Read-TexviewSetting '远端 texview 端口' '8766'
            $localPort = Read-TexviewSetting '本地端口' $remotePort
        }
        $remotePath = Read-TexviewSetting '远端脚本' '~/.agents/skills/texview/scripts/texview.py'
    } else {
        $settings = Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json
        $target = [string] $settings.target
        $remotePort = [string] $settings.remotePort
        $localPort = [string] $settings.localPort
        $remotePath = [string] $settings.remotePath
    }
    Test-TexviewConnection $target $remotePath
    if (-not $paper) {
        foreach ($number in @($localPort,$remotePort)) {
            if ($number -cnotmatch '\A[1-9][0-9]{0,4}\z' -or [int]$number -gt 65535) {
                throw '端口范围为 1 到 65535。'
            }
        }
    }
    if ($configure) {
        [void][System.IO.Directory]::CreateDirectory($directory)
        @{ target=$target; remotePort=$remotePort; localPort=$localPort; remotePath=$remotePath } |
            ConvertTo-Json | Set-Content -LiteralPath $file -Encoding UTF8
    }
    $remoteFile = Get-TexviewRemoteScript $remotePath
    if ($StopProject) {
        if (-not $paper.keepRunning -or -not $paper.instance) { throw '当前项目没有已记录的后台实例。' }
        $stopCommand = "exec python3 -B $remoteFile stop --port $remotePort --if-id " + $paper.instance
        $reply = @(& $ssh -T -o ConnectTimeout=12 -o ForwardAgent=no -o ForwardX11=no -o ControlPath=none -o ClearAllForwardings=yes $target $stopCommand)
        if ($LASTEXITCODE -eq 0) {
            Write-Host '已通知指定的后台实例退出。'
        } elseif ($reply -ccontains 'TEXVIEW_NOT_RUNNING') {
            Write-Host '原实例已不在该端口。没有停止其他服务。'
        } else {
            throw '未能确认后台实例已停止，已保留原记录。'
        }
        $paper.instance = ''
        Save-TexviewPaper $paper
        exit 0
    }
    if ($paper) {
        $modeName = @{read='只读';track='跟踪外部 PDF';build='自动编译'}[$paper.mode]
        Write-Host ('正在打开 ' + $paper.name + ' · ' + $modeName)
        if ($paper.keepRunning) {
            Write-Host '服务器后台常驻已开启。需要停止时，在常用项目列表中选择“停止后台”。'
        } else {
            Write-Host '本次为临时服务。关闭此窗口将结束 SSH 隧道和远端临时服务。'
        }
    }
    if ($Example) {
        Write-Host '临时编译英文示例。自动选取端口，关闭窗口后结束此次服务。'
    }
    $busy = $false
    for ($attempt = 0; $attempt -le 3; $attempt++) {
        if ($attempt -gt 0) {
            if ($busy) {
                Write-Host '本次选择的远端端口已占用，正在换一个端口…'
            } else {
                Write-Host "连接已断开，第 $attempt 次重连…"
                Start-Sleep -Seconds ($attempt*2)
            }
        }
        if ($attempt -gt 0 -and $paper -and $paper.instance) {
            $latestPaper = Get-TexviewPaper $paper.id
            if ($latestPaper.instance -cne $paper.instance) {
                Write-Host '后台服务已由其他窗口停止或更换，结束此次连接。'
                exit 0
            }
        }
        if ($busy -and $paper) { $remotePort = Get-Random -Minimum 49152 -Maximum 65536 }
        $busy = $false
        if (-not $Example) {
            $preferred = [int]$localPort
            $localPort = Get-TexviewLocalPort $preferred
            if ($preferred -and $preferred -ne $localPort) {
                Write-Host "本地端口 $preferred 已被占用，临时改用 $localPort 。此地址的审阅记录和阅读位置独立保存。" -ForegroundColor Yellow
            }
        }
        if ($Example) {
            # Keep the ordinary connection settings unchanged. The server binds
            # before issuing a ticket, so a collision never selects another app.
            $localPort = Get-TexviewLocalPort
            $remotePort = Get-Random -Minimum 49152 -Maximum 65536
            $command = "exec python3 -B $remoteFile serve --example minimal --build --bind 127.0.0.1 --port $remotePort --ssh-session"
        } elseif ($paper) {
            $command = Get-TexviewPaperCommand $paper $remotePort
            if (-not $paper.localPort) { $paper.localPort = $localPort }
            if (-not $paper.instance) {
                $paper.remotePort = $remotePort
                Save-TexviewPaper $paper
            }
        } else {
            $command = "exec python3 -B $remoteFile open --port $remotePort --ssh-session"
        }
        $forward = "127.0.0.1:${localPort}:127.0.0.1:${remotePort}"
        $url = "http://127.0.0.1:$localPort/"
        $start = [System.Diagnostics.ProcessStartInfo]::new()
        $start.FileName = $ssh
        $start.UseShellExecute = $false
        $start.RedirectStandardInput = $true
        $start.RedirectStandardOutput = $true
        $start.Arguments = "-T -o ExitOnForwardFailure=yes -o ConnectTimeout=12 -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o ControlPath=none -o ForwardAgent=no -o ForwardX11=no -L $forward $target `"$command`""
        Write-Host "正在连接 $target · 远端端口 $remotePort · 本机 $url"
        $tunnel = [System.Diagnostics.Process]::Start($start)
        $connected = $false
        try {
            if ($paper) { Write-TexviewPaperPacket $tunnel.StandardInput.BaseStream $paper }
            for ($banner = 0; $banner -lt 32; $banner++) {
                $read = $tunnel.StandardOutput.ReadLineAsync()
                if (-not $read.Wait(150000)) { break }
                if ($null -eq $read.Result) { break }
                if (($paper -or $Example) -and $read.Result -ceq 'TEXVIEW_PORT_BUSY') {
                    $busy = $true
                    break
                }
                if ($read.Result -cmatch '\ATEXVIEW1 ([a-f0-9]{32}) ([A-Za-z0-9_-]{32})\z') {
                    $instance = $Matches[1]
                    $ticket = $Matches[2]
                    if (-not (Test-TexviewInstance ([int]$localPort) $instance)) {
                        throw '隧道未连接到预期的 texview，请检查回环监听和端口。'
                    }
                    if ($paper) {
                        $paper.remotePort = $remotePort
                        if ($paper.keepRunning) { $paper.instance = $instance }
                        $paper.lastUsed = [DateTime]::UtcNow.ToString('o')
                        Save-TexviewPaper $paper
                    }
                    Start-Process -FilePath ($url + '?ticket=' + $ticket)
                    $ticket = $null
                    $connected = $true
                    Write-Host "已打开 $url 保持窗口打开，按 Ctrl+C 结束。"
                    break
                }
            }
            if (-not $connected) {
                if ($busy) { continue }
                if ($attempt -eq 0) {
                    if ($paper) { throw '未取得票据。请查看上方 SSH 提示，核对服务器脚本是否已更新、路径是否正确，以及论文目录是否可读。' }
                    if ($Example) { throw '临时服务启动失败。请检查上方 SSH 信息及服务器脚本路径，确认使用了含示例的新版 texview。' }
                    throw '未取得票据。请检查 SSH 登录和远端实例端口。双击 texview-setup.cmd 可重新设置，双击 texview-example.cmd 可临时启动英文示例。'
                }
                continue
            }
            while (-not $tunnel.WaitForExit(500)) { }
            if ($tunnel.ExitCode -eq 0) { exit 0 }
        } finally {
            if (-not $tunnel.HasExited) {
                $tunnel.StandardInput.Close()
                if (-not $tunnel.WaitForExit(3000)) { $tunnel.Kill() }
            }
            $tunnel.Dispose()
        }
    }
    throw '重连未成功，请检查网络和远端服务。'
} catch {
    [Console]::Error.WriteLine("texview · " + $_.Exception.Message)
    exit 1
}
