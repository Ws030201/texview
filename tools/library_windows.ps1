# Source for the self-contained Windows launcher. Requires Windows PowerShell 5.1.
# No web request can supply an executable, SSH option or remote command.
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

function New-TexviewSecret {
    $bytes = [byte[]]::new(32)
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($bytes) } finally { $random.Dispose() }
    return [BitConverter]::ToString($bytes).Replace('-','').ToLowerInvariant()
}

function Test-TexviewDestination($Entry) {
    if ($null -eq $Entry -or $Entry -isnot [pscustomobject]) { return $false }
    $keys = @($Entry.PSObject.Properties.Name)
    if ($keys.Count -ne 4) { return $false }
    foreach ($key in @('server','user','port','remember')) {
        if ($keys -cnotcontains $key) { return $false }
    }
    return ($Entry.server -is [string] -and $Entry.server -cmatch '\A[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,199}\z' -and
            $Entry.user -is [string] -and $Entry.user -cmatch '\A(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63})?\z' -and
            $Entry.port -is [string] -and ($Entry.port -ceq '' -or
                ($Entry.port -cmatch '\A[1-9][0-9]{0,4}\z' -and [int]$Entry.port -le 65535)) -and
            $Entry.remember -is [bool])
}

function Get-TexviewDefaults([string]$Folder, [string]$Preset) {
    $blank = [pscustomobject]@{server='';user='';port='';remember=$false}
    $saved = Join-Path $Folder 'library-login.json'
    if ([IO.File]::Exists($saved)) {
        try {
            $entry = [IO.File]::ReadAllText($saved) | ConvertFrom-Json
            if ((Test-TexviewDestination $entry) -and $entry.remember) { return $entry }
        } catch {}
    }
    $dest = $Preset
    if (-not $dest) {
        $hostFile = Join-Path $Folder 'library-host.txt'
        $legacy = Join-Path $Folder 'connection.json'
        try {
            if ([IO.File]::Exists($hostFile)) { $dest = [IO.File]::ReadAllText($hostFile).Trim() }
            elseif ([IO.File]::Exists($legacy)) { $dest = [string](([IO.File]::ReadAllText($legacy) | ConvertFrom-Json).target) }
        } catch { $dest = '' }
    }
    if ($dest -cmatch '\A(?:([a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63})@)?([a-zA-Z0-9_][a-zA-Z0-9_.-]{0,199})\z') {
        $blank.user = [string]$Matches[1]
        $blank.server = [string]$Matches[2]
    }
    return $blank
}

function Save-TexviewDestination([string]$Folder,$Entry,$Previous) {
    $saved = Join-Path $Folder 'library-login.json'
    try {
        if ($Entry.remember) {
            [void][IO.Directory]::CreateDirectory($Folder)
            $record = @{server=$Entry.server;user=$Entry.user;port=$Entry.port;remember=$true}
            [IO.File]::WriteAllText($saved,($record | ConvertTo-Json -Compress))
        } elseif ($Previous.remember -and [IO.File]::Exists($saved)) {
            # Only forget our dedicated profile on an explicit unchecked login.
            [IO.File]::WriteAllText($saved,'{}')
        }
    } catch {
        Write-Host '本次未能更新本机连接偏好。' -ForegroundColor Yellow
    }
}

function Read-TexviewRequest($Stream,[string]$Authority,[string]$Key) {
    # Loopback only. A single bounded HTTP/1.x request per connection, no proxying.
    $buffer = [byte[]]::new(20480)
    $used = 0
    $ascii = [Text.Encoding]::ASCII
    $elapsed = [Diagnostics.Stopwatch]::StartNew()
    do {
        if ($used -ge 16384 -or $elapsed.ElapsedMilliseconds -gt 2500) { return $null }
        $count = $Stream.Read($buffer,$used,$buffer.Length-$used)
        if ($count -eq 0) { return $null }
        $used += $count
        $raw = $ascii.GetString($buffer,0,$used)
        $end = $raw.IndexOf("`r`n`r`n",[StringComparison]::Ordinal)
    } while ($end -lt 0)
    if ($end -gt 16384) { return $null }
    $lines = $raw.Substring(0,$end).Split([string[]]@("`r`n"),[StringSplitOptions]::None)
    $headers = @{}
    for ($n=1;$n -lt $lines.Count;$n++) {
        $at = $lines[$n].IndexOf(':')
        if ($at -le 0) { return $null }
        $name = $lines[$n].Substring(0,$at)
        if ($name -cnotmatch '\A[A-Za-z0-9-]+\z' -or $headers.ContainsKey($name)) { return $null }
        $headers[$name] = $lines[$n].Substring($at+1).Trim()
    }
    if ($headers['Host'] -cne $Authority -or $headers.ContainsKey('Transfer-Encoding')) { return $null }
    if ($lines[0] -cmatch '\AGET / HTTP/1\.[01]\z') {
        return @{action='page';body=''}
    }
    if ($lines[0] -cnotmatch '\APOST /api/(info|connect|status|cancel) HTTP/1\.[01]\z') { return $null }
    $action = $Matches[1]
    if ($headers['Origin'] -cne ('http://'+$Authority) -or $headers['X-Texview-Launch'] -cne $Key -or
        ($headers.ContainsKey('Sec-Fetch-Site') -and $headers['Sec-Fetch-Site'] -cne 'same-origin') -or
        $headers['Content-Type'] -cne 'application/json' -or
        $headers['Content-Length'] -cnotmatch '\A[1-9][0-9]{0,3}\z') { return $null }
    $length = [int]$headers['Content-Length']
    $offset = $end+4
    if ($length -gt 1024 -or $used -gt $offset+$length) { return $null }
    while ($used -lt $offset+$length) {
        if ($elapsed.ElapsedMilliseconds -gt 2500) { return $null }
        $count = $Stream.Read($buffer,$used,$offset+$length-$used)
        if ($count -eq 0) { return $null }
        $used += $count
    }
    return @{action=$action;body=$ascii.GetString($buffer,$offset,$length)}
}

function Send-TexviewResponse($Stream,[int]$Code,[string]$Mime,[string]$Body,[string]$Nonce) {
    $bytes = [Text.Encoding]::UTF8.GetBytes($Body)
    $reason = if ($Code -eq 200) { 'OK' } else { 'Forbidden' }
    $headers = @(
        "HTTP/1.1 $Code $reason",
        "Content-Type: $Mime; charset=utf-8",
        "Content-Length: $($bytes.Length)",
        'Connection: close',
        'Cache-Control: no-store',
        'X-Content-Type-Options: nosniff',
        'X-Frame-Options: DENY',
        'Referrer-Policy: no-referrer',
        'Cross-Origin-Resource-Policy: same-origin',
        "Content-Security-Policy: default-src 'none'; script-src 'nonce-$Nonce'; style-src 'nonce-$Nonce'; img-src data:; connect-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'",
        '',''
    ) -join "`r`n"
    $head = [Text.Encoding]::ASCII.GetBytes($headers)
    $Stream.Write($head,0,$head.Length)
    $Stream.Write($bytes,0,$bytes.Length)
    $Stream.Flush()
}
function Test-TexviewForward([int]$Port,[string]$Instance) {
    $client = [Net.Sockets.TcpClient]::new()
    try {
        if (-not $client.ConnectAsync('127.0.0.1',$Port).Wait(4000)) { return $false }
        $stream = $client.GetStream()
        $stream.ReadTimeout = 5000
        $stream.WriteTimeout = 5000
        $request = "HEAD /api/state HTTP/1.1`r`nHost: 127.0.0.1:$Port`r`nConnection: close`r`n`r`n"
        $bytes = [Text.Encoding]::ASCII.GetBytes($request)
        $stream.Write($bytes,0,$bytes.Length)
        $reader = [IO.StreamReader]::new($stream)
        if ($reader.ReadLine() -cnotmatch '\AHTTP/1\.[01] 401 ') { return $false }
        for ($n=0;$n -lt 70;$n++) {
            $line = $reader.ReadLine()
            if (-not $line) { break }
            if ($line -ceq ('X-Texview-Instance: '+$Instance)) { return $true }
        }
        return $false
    } catch { return $false }
    finally { $client.Dispose() }
}

function Stop-TexviewAttempt($Session) {
    $child = $Session.child
    $Session.child = $null
    if ($null -eq $child) { return }
    try {
        if (-not $child.HasExited) {
            try { $child.StandardInput.Close() } catch {}
            # Only the child started by this launcher, never a PID from a file.
            if (-not $child.WaitForExit(1600)) { $child.Kill();[void]$child.WaitForExit(2000) }
        }
    } catch {} finally { $child.Dispose() }
}

function Get-TexviewOpenSSH {
    $ssh = Join-Path $env:WINDIR 'System32\OpenSSH\ssh.exe'
    if (Test-Path -LiteralPath $ssh -PathType Leaf) { return $ssh }
    return (Get-Command 'ssh.exe' -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
}

function Start-TexviewAttempt($Session) {
    $entry = $Session.entry
    if (-not (Test-TexviewDestination $entry)) { throw 'texview: 请检查服务器、用户名和 SSH 端口。' }
    try { $ssh = Get-TexviewOpenSSH } catch { throw 'texview: 未找到系统 OpenSSH 客户端，请先在 Windows 中启用它。' }
    $Session.attempt++
    $dest = $entry.server
    if ($entry.user) { $dest = $entry.user+'@'+$dest }
    $sshPort = if ($entry.port) { ' -p '+$entry.port } else { '' }
    $remote = Get-Random -Minimum 49152 -Maximum 65536
    $ip = [Net.IPAddress]::Loopback
    $probe = [Net.Sockets.TcpListener]::new($ip,8767)
    try {
        try { $probe.Start() } catch {
            $probe.Stop()
            $probe = [Net.Sockets.TcpListener]::new($ip,0)
            $probe.Start()
        }
        $Session.localPort = $probe.LocalEndpoint.Port
    } finally { $probe.Stop() }
    $si = [Diagnostics.ProcessStartInfo]::new()
    $si.FileName = $ssh
    $si.UseShellExecute = $false
    $si.RedirectStandardOutput = $true
    $si.RedirectStandardInput = $true
    # OpenSSH owns the console, all authentication prompts and host-key checks.
    $si.Arguments = '-T -o ConnectTimeout=12 -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o ControlPath=none -o ForwardAgent=no -o ForwardX11=no' + $sshPort +
        ' -L 127.0.0.1:'+$Session.localPort+':127.0.0.1:'+$remote+' '+$dest+
        ' python3 -B ~/.agents/skills/texview/scripts/texview.py library --organize --ssh-session --port '+$remote
    Write-Host ("正在连接 "+$dest+"。如有提示，请在此输入 SSH 密码，输入时不会回显。") -ForegroundColor Cyan
    try {
        $Session.child = [Diagnostics.Process]::Start($si)
        $Session.read = $Session.child.StandardOutput.ReadLineAsync()
        $Session.lines = 0
        $Session.elapsed = [Diagnostics.Stopwatch]::StartNew()
    } catch { throw 'texview: 系统 OpenSSH 启动失败，请检查客户端安装。' }
}

function Get-TexviewProgress($Session) {
    if ($null -eq $Session.child) { return @{state='idle'} }
    if ($Session.elapsed.Elapsed.TotalSeconds -gt 150) { throw 'texview: 认证等待超时，请重新连接。' }
    while ($Session.read.IsCompleted) {
        if ($Session.read.IsFaulted -or $Session.read.IsCanceled) { throw 'texview: SSH 连接中断，请重试。' }
        $line = $Session.read.Result
        if ($null -eq $line) {
            throw 'texview: 请查看启动器窗口中的 SSH 提示，检查用户名、地址、端口和密码，并确认该账户已安装 texview 技能。'
        }
        if ($line -ceq 'TEXVIEW_PORT_BUSY') {
            Stop-TexviewAttempt $Session
            if ($Session.attempt -ge 3) { throw 'texview: 服务端暂时无法分配端口，请重试。' }
            Start-TexviewAttempt $Session
            return @{state='connecting'}
        }
        if ($line -cmatch '\ATEXVIEW1 ([a-f0-9]{32}) ([A-Za-z0-9_-]{32})\z') {
            $instance = $Matches[1]
            $ticket = $Matches[2]
            if (-not (Test-TexviewForward $Session.localPort $instance)) {
                throw 'texview: 无法确认项目库身份，请检查 SSH 端口转发权限后重试。'
            }
            return @{state='connected';localPort=[int]$Session.localPort;ticket=$ticket}
        }
        $Session.lines++
        if ($Session.lines -gt 32) { throw 'texview: 未收到项目库启动信息，请检查远端技能版本。' }
        $Session.read = $Session.child.StandardOutput.ReadLineAsync()
    }
    return @{state='connecting'}
}

function Invoke-TexviewAction($Session,$Request) {
    try {
        switch ($Request.action) {
            'cancel' {
                Stop-TexviewAttempt $Session
                $Session.error = ''
                return @{state='idle'}
            }
            'connect' {
                if ($null -ne $Session.child) { return @{state='connecting'} }
                try { $entry = $Request.body | ConvertFrom-Json } catch { $entry = $null }
                if (-not (Test-TexviewDestination $entry)) { throw 'texview: 请检查服务器、用户名和 SSH 端口。' }
                $Session.error = ''
                $Session.entry = $entry
                $Session.attempt = 0
                Start-TexviewAttempt $Session
                return @{state='connecting'}
            }
            'info' {
                $entry = if ($null -ne $Session.entry) { $Session.entry } else { $Session.defaults }
                $info = @{server=$entry.server;user=$entry.user;port=$entry.port;remember=$entry.remember}
                if ($Session.error) { return $info + @{state='error';error=$Session.error} }
                return $info + (Get-TexviewProgress $Session)
            }
            'status' {
                if ($Session.error) { return @{state='error';error=$Session.error} }
                return Get-TexviewProgress $Session
            }
        }
    } catch {
        Stop-TexviewAttempt $Session
        $Session.error = if ($_.Exception.Message.StartsWith('texview: ',[StringComparison]::Ordinal)) {
            $_.Exception.Message.Substring(9)
        } else { '本机连接出现错误，请检查启动器窗口后重试。' }
        Write-Host $Session.error -ForegroundColor Yellow
        return @{state='error';error=$Session.error}
    }
    return @{state='error';error='无法识别此操作。'}
}
function Start-TexviewLogin([string]$Page,[string]$Preset) {
    $folder = Join-Path $env:LOCALAPPDATA 'texview'
    $session = @{child=$null;entry=$null;defaults=(Get-TexviewDefaults $folder $Preset);error=''}
    $key = New-TexviewSecret
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,0)
    $listener.ExclusiveAddressUse = $true
    $listener.Start(8)
    $authority = '127.0.0.1:'+$listener.LocalEndpoint.Port
    $connected = $false
    $idle = [Diagnostics.Stopwatch]::StartNew()
    try {
        Write-Host 'texview · 请在浏览器中连接项目库。登录和阅读时请保留此窗口。' -ForegroundColor Green
        Start-Process -FilePath ('http://'+$authority+'/#'+$key)
        while (-not $connected) {
            if ($idle.Elapsed.TotalMinutes -gt 15) { Write-Host '登录页已过期，请重新打开启动器。';return }
            if ($null -ne $session.child -and $session.elapsed.Elapsed.TotalSeconds -gt 150) {
                Stop-TexviewAttempt $session
                $session.error = '认证等待超时，请重新连接。'
            }
            if (-not $listener.Pending()) { Start-Sleep -Milliseconds 65;continue }
            $client = $listener.AcceptTcpClient()
            $delivering = $false
            try {
                $stream = $client.GetStream()
                $stream.ReadTimeout = 1800
                $stream.WriteTimeout = 3000
                $request = Read-TexviewRequest $stream $authority $key
                if ($null -eq $request) {
                    Send-TexviewResponse $stream 403 'text/plain' 'Forbidden' 'none'
                    continue
                }
                if ($request.action -ceq 'page') {
                    $nonce = New-TexviewSecret
                    Send-TexviewResponse $stream 200 'text/html' ($Page.Replace('{{nonce}}',$nonce)) $nonce
                    continue
                }
                $idle.Restart()
                $result = Invoke-TexviewAction $session $request
                $delivering = $result.state -ceq 'connected'
                Send-TexviewResponse $stream 200 'application/json' ($result | ConvertTo-Json -Compress) 'none'
                if ($delivering) {
                    $connected = $true
                    Save-TexviewDestination $folder $session.entry $session.defaults
                }
            } catch [IO.IOException] {
                # A speculative connection or refreshed tab may have gone away.
                if ($delivering) {
                    Stop-TexviewAttempt $session
                    $session.error = '浏览器连接已中断，请重试。'
                }
            } finally { $client.Dispose() }
        }
        $listener.Stop()
        $key = $null
        $result = $null
        Write-Host ('已连接 · http://127.0.0.1:'+$session.localPort+'/') -ForegroundColor Green
        Write-Host '写作 Agent 加入的论文会自动显示。关闭此窗口即可断开隧道。'
        while (-not $session.child.WaitForExit(500)) {}
        if ($session.child.ExitCode -ne 0) { throw 'SSH 连接已断开，请双击启动器重新登录。' }
    } finally {
        $listener.Stop()
        Stop-TexviewAttempt $session
    }
}

# Embedded assets begin here. No shell input comes from the web page.
$texviewPage = @'
@@HTML@@
'@
try {
    Start-TexviewLogin $texviewPage '@@TARGET@@'
} catch {
    Write-Host ('texview · '+$_.Exception.Message) -ForegroundColor Red
    exit 1
}
