@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
title texview - OpenSSH
set "TEXVIEW_WINDOWS_LAUNCHER=%~f0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -Command "$src=[IO.File]::ReadAllText($env:TEXVIEW_WINDOWS_LAUNCHER); $at=$src.IndexOf(('# TEXVIEW '+'SCRIPT START'),[StringComparison]::Ordinal); if ($at -lt 0) { exit 1 }; & ([ScriptBlock]::Create($src.Substring($at)))"
if errorlevel 1 pause
endlocal
exit /b
# TEXVIEW SCRIPT START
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
<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<meta name="referrer" content="no-referrer">
<title>连接项目库 · texview</title>
<link rel="icon" href="data:,">
<script nonce="{{nonce}}">
{
  const url=new URL(location.href);
  if(url.searchParams.has("ticket")||url.searchParams.has("token")){
    url.searchParams.delete("ticket");url.searchParams.delete("token");
    history.replaceState(null,"",url);
  }
  let theme,language;
  try{theme=JSON.parse(localStorage.getItem("texview.2.theme"))}catch{}
  try{language=JSON.parse(localStorage.getItem("texview.2.language"))}catch{}
  const preferred=url.searchParams.get("lang")==="zh"?"zh-CN":url.searchParams.get("lang");
  if(["en","zh-CN"].includes(preferred)){
    language=preferred;
    try{localStorage.setItem("texview.2.language",JSON.stringify(language))}catch{}
    url.searchParams.delete("lang");history.replaceState(null,"",url);
  }
  const locale=(navigator.languages||[navigator.language]).find(name=>/^(zh|en)(-|$)/i.test(name));
  document.documentElement.lang=["en","zh-CN"].includes(language)?language:/^zh/i.test(locale)?"zh-CN":"en";
  document.documentElement.dataset.theme=theme||(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light");
}
</script>
<style nonce="{{nonce}}">
:root{
  color-scheme:light;--bg:#f3f2eb;--paper:#fffefa;--tint:#f7f7f0;--text:#20342b;--muted:#59695f;
  --line:#d6dcd2;--accent:#245c49;--soft:#e0ece3;--art:#e4ede3;--ink:#295e49;--shadow:#1b36260c;
  --warn:#924332;--error:#fbefe9;--on:#fffefa;--button:#245c49;--focus:#77a48a55
}
:root[data-theme=dark]{
  color-scheme:dark;--bg:#131b17;--paper:#1f2a24;--tint:#28352e;--text:#e4ebe5;--muted:#afbeb3;
  --line:#3f5046;--accent:#a6d6b6;--soft:#2e4638;--art:#273f32;--ink:#b9dac3;--shadow:#10181144;
  --warn:#ffbbab;--error:#4c3029;--button:#a2d5b3;--on:#163327;--focus:#a3d6aa44
}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
  color:var(--text);background:var(--bg);margin:0;min-height:100vh;min-height:100dvh;display:grid;place-items:center;padding:40px 24px}
h1,h2,p{margin:0}
a,button,input{font:inherit;color:inherit}
button,input{border:0;background:none}
button,summary,input[type=checkbox]{cursor:pointer}
button{padding:0;display:inline-flex;align-items:center;justify-content:center;gap:7px;border-radius:8px}
button:hover{color:var(--accent)}
:focus-visible{outline:3px solid var(--focus);outline-offset:2px}
button:disabled{opacity:.62;cursor:default}
button:active:not(:disabled){transform:translateY(1px)}
.ico{width:19px;height:19px;flex-shrink:0;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}
main{display:grid;grid-template-columns:43% 57%;max-width:965px;width:100%;min-height:574px;background:var(--paper);
  box-shadow:0 2px 5px var(--shadow),0 24px 80px var(--shadow);border:1px solid var(--line);border-radius:23px;overflow:hidden;position:relative}
aside{padding:40px clamp(28px,4vw,50px) 45px;background:var(--art);display:flex;flex-direction:column;justify-content:space-between;
  color:var(--ink);position:relative;isolation:isolate;overflow:hidden}
aside::before{content:"";position:absolute;inset:-80px -140px -100px -70px;z-index:-1;opacity:.11;
  transform:rotate(-26deg);background:repeating-radial-gradient(ellipse 47% 34% at 92% 39%,transparent 1px 11px,currentColor 12px,transparent 13px 15px);
  mask-image:linear-gradient(70deg,transparent 26%,black 85%)}
.brand{display:flex;align-items:center;gap:12px;font:600 31px/1 Georgia,"Times New Roman",serif;letter-spacing:-1.5px}
.brand svg{width:38px;height:38px}
#illustration{margin:18px -25px 6px;width:calc(100% + 50px);max-height:292px;filter:drop-shadow(3px 9px 9px #18352515)}
aside h2{font-family:"Songti SC","Noto Serif CJK SC","SimSun",serif;font-size:25px;letter-spacing:.02em;line-height:1.5;font-weight:650}
aside p{color:var(--muted);font-size:14px;margin-top:8px;line-height:1.9}
#theme{position:absolute;right:22px;top:20px;color:var(--muted);width:36px;height:36px;border-radius:50%;z-index:2}
#language{display:inline-flex;gap:6px;align-items:center;position:absolute;right:68px;top:20px;height:40px;padding:0 9px;border-radius:12px;background:transparent;color:var(--accent);z-index:2;font-size:13px;font-weight:650}
#language:hover,#theme:hover{background:var(--soft);color:var(--accent)}
[data-theme=dark] #moon,[data-theme=light] #sun{display:none}
.panel{padding:60px clamp(36px,5.1vw,74px) 50px;display:flex;flex-direction:column;justify-content:center;min-width:0}
h1{font-size:27px;line-height:1.45;letter-spacing:-.02em;margin-bottom:8px;font-weight:650}
.intro{font-size:14px;color:var(--muted);margin-bottom:27px}
.field{display:block;margin:0 0 16px;min-width:0}
.fieldTitle{font-size:13px;font-weight:600;display:flex;align-items:center;justify-content:space-between;margin:0 0 6px}
.fieldTitle small{font-size:12px;color:var(--muted);font-weight:400}
.box{border:1px solid var(--line);border-radius:10px;display:flex;align-items:center;gap:10px;padding:0 13px;color:var(--muted);height:46px;background:var(--paper)}
.box:focus-within{border-color:var(--accent);box-shadow:0 0 0 3px var(--focus)}
.box input{min-width:0;flex:1;width:100%;padding:8px 0;outline:0;color:var(--text);font-size:15px}
.box input::placeholder{color:var(--muted);opacity:.78;font-size:14px}
.box button{flex-shrink:0;min-width:30px;min-height:32px;font-size:13px}
.row{display:flex;align-items:center;gap:12px;justify-content:space-between;flex-wrap:wrap}
.check{display:inline-flex;align-items:center;gap:8px;font-size:13px;cursor:pointer;color:var(--muted)}
.check input{width:16px;height:16px;accent-color:var(--button);margin:0}
.flat{font-size:13px;color:var(--accent);padding:3px 0}
.flat .ico{width:15px;height:15px}
.primary{background:var(--button);color:var(--on);width:100%;min-height:46px;font-weight:600;margin:20px 0 0;gap:10px;border-radius:10px}
.primary:not(:disabled):hover{filter:brightness(1.08);color:var(--on)}
.hint{font-size:13px;line-height:1.75;color:var(--muted);display:flex;align-items:flex-start;gap:9px;margin:17px 0 0}
.hint .ico{width:17px;height:17px;margin-top:3px}
.notice{font-size:13px;padding:10px 13px;border-radius:9px;margin-top:15px;line-height:1.75;overflow-wrap:anywhere;background:var(--soft);color:var(--accent)}
.notice.error{color:var(--warn);background:var(--error)}
.notice strong{display:block;font-size:14px;margin-bottom:4px}
#cancel{margin-top:12px;min-height:35px;width:100%;border:1px solid var(--line);font-size:14px}
fieldset{border:0;padding:0;margin:0;min-inline-size:0}
fieldset:disabled{opacity:.65}
#connection{margin-top:16px;display:flex;align-items:center;gap:9px;min-height:38px;color:var(--muted);border-radius:8px;padding:8px 11px;background:var(--tint)}
#connection code{font:12.5px/1.6 ui-monospace,Consolas,monospace;white-space:nowrap;text-overflow:ellipsis;overflow:hidden;direction:ltr}
#connection .ico{width:16px;height:16px}
#advanced{margin-top:15px}
#advanced .field{margin-bottom:0}
details{font-size:13px;color:var(--muted);margin-top:16px}
summary{color:var(--accent);width:fit-content}
details p{margin:8px 0 0;line-height:1.75}
.spin{width:16px;height:16px;display:inline-block;border-radius:50%;border:2px solid currentColor;border-top-color:transparent;animation:rotate .85s linear infinite}
@keyframes rotate{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){.spin{animation:none}}
@media(max-width:825px){
  body{padding:24px 18px}main{grid-template-columns:39% 61%}
  aside{padding:35px 27px}aside h2{font-size:21px}.panel{padding:58px 32px 42px}
}
@media(max-width:665px){
  body{padding:24px 14px;align-content:center}
  main{max-width:495px;display:block;min-height:0;border-radius:18px}
  aside{padding:25px 28px}.brand{font-size:26px;gap:10px}.brand svg{width:32px;height:32px}
  #illustration,.legend{display:none}
  .panel{display:block;padding:28px}h1{font-size:23px}
  #theme{top:23px;right:19px}
  #language{top:22px;right:62px}
  .intro{margin-bottom:22px}
  .box input{font-size:16px}
}
@media(max-width:370px){
  body{padding:12px 8px}
  aside{padding:19px 20px}.panel{padding:22px 19px}
  #theme{top:17px;right:14px}
  #language{top:16px;right:54px}
  #language svg{display:none}
}
</style>
</head>
<body>
<main>
  <aside>
    <div class="brand">
      <svg viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#245c49"/>
        <path fill="#fffdf3" d="M8 9h24l-.8 6h-1.4c-.2-3-1.4-4-4.9-4h-3.5l-3.1 17c-.2 1.4.4 1.9 3 2v1.2H9.4V30c2.8-.2 3.7-.6 4-2.3L16.5 11h-2.3c-3.7 0-5 1-6.2 4H6.8z"/>
        <path fill="none" stroke="#acd1b6" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" d="m23.7 20 2.4 6.7 6-9.1"/>
      </svg>texview
    </div>
    <svg id="illustration" viewBox="0 0 360 268" aria-hidden="true">
      <g transform="translate(64 48) rotate(-13 70 96)" stroke="#98ae9f" stroke-width="1.2">
        <rect width="146" height="185" rx="5" fill="#f6f4e9"/>
        <path d="M16 20h75M16 29h110M16 38h85M16 81h112M16 90h93M16 99h111M16 108h72M16 156h113" opacity=".5" stroke-width="3"/>
      </g>
      <g transform="translate(151 41) rotate(11 70 96)">
        <rect width="146" height="184" rx="5" fill="#487661" stroke="#426452"/>
        <path stroke="#81a690" fill="none" d="M138 110c-72 1-43 64-111 68M138 100c-87 8-46 60-118 70M138 90c-98 9-53 62-123 72M138 80c-90 8-81 67-129 68M138 70c-85 8-93 64-130 69M138 60C55 76 47 119 7 129M138 50C63 61 34 115 8 117M138 40C82 44 18 109 8 106"/>
      </g>
      <g transform="translate(97 18) rotate(-4 82 106)">
        <rect width="161" height="208" rx="5" fill="#fffef8" stroke="#a8b9aa" stroke-width="1.1"/>
        <path fill="#d3a156" d="M122-1h19v40l-9.5-6L122 39z"/>
        <path stroke="#2b604a" stroke-width="5.2" d="M18 24h86m-86 10h61"/>
        <path d="M18 51h124M18 57h116M18 63h124M18 69h98M18 158h58m9 0h57M18 164h58m9 0h56M18 170h43m24 0h56M18 176h58m9 0h45M18 182h55m12 0h57" stroke="#c0cbc0" stroke-width="2.5"/>
        <rect x="18" y="82" width="124" height="61" rx="3" fill="#f3f6ed"/>
        <path stroke="#d2ddd4" stroke-width=".85" d="M25 93h110M25 106h110M25 119h110M25 132h110M25 87v45m28-45v45m28-45v45m28-45v45"/>
        <path stroke="#739a7f" stroke-width="1.8" fill="none" d="M26 126c16 1 20-15 35-13s18 11 31 3 21-22 42-24"/>
        <path stroke="#ce9853" stroke-width="1.6" fill="none" d="M26 119c18 1 23 7 45-8s30 8 63-6"/>
        <circle r="3" cx="61" cy="113" fill="#44765a"/><circle r="3" cx="110" cy="101" fill="#44765a"/>
        <path d="M72 196h16" stroke="#aec0b1" stroke-width="2"/>
      </g>
    </svg>
    <div class="legend"><h2>让阅读跟上每一次改稿</h2><p>在同一处阅读最新论文、查看图表，<br>按项目整理和下载文稿。</p></div>
  </aside>
  <button id="language" type="button"><svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c5 4.5 5 13.5 0 18-5-4.5-5-13.5 0-18Z"/></svg><span>English</span></button>
  <button id="theme" type="button" aria-label="切换明暗主题" title="切换明暗主题">
    <svg id="moon" class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14A9 9 0 0 1 10 4a9 9 0 1 0 10 10Z"/></svg>
    <svg id="sun" class="ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1"/></svg>
  </button>
  <script nonce="{{nonce}}">
    let english=document.documentElement.lang==="en";
    const loginText={
      "登录 · texview":"Sign in · texview","连接项目库 · texview":"Connect · texview",
      "打开论文工作区":"Open your workspace","输入访问口令，或重新打开 Agent 发给你的阅读链接。":"Enter your reader password or reopen the private link from your agent.",
      "让阅读跟上每一次改稿":"See each draft as it changes","在同一处阅读最新论文、查看图表，":"Read papers, explore figures,",
      "按项目整理和下载文稿。":"and download files by project.",
      "登录私人论文库":"Your private library","输入访问口令，查看最新论文和图表。":"Sign in to read your papers and figures.",
      "仅限局域网访问，请使用 texview 口令。":"On the same LAN, use your texview password.",
      "使用整理口令登录，还可收藏、改名和归档。论文原文件始终只读。":"Use your organizer password to star, rename and archive projects. Original files stay read-only.",
      "访问口令":"Reader password","请输入访问口令":"Enter your password","显示":"Show","隐藏":"Hide","登录":"Sign in",
      "此处只接受 texview 口令。SSH 登录请双击 Windows 项目库启动器。":"Enter your texview password here. Use the Windows launcher for SSH.",
      "访问口令不正确，请重试。":"Incorrect password. Try again.","访问口令无效":"Invalid password","票据已使用或已过期":"This one-time link was used or expired",
      "服务暂不可用，请稍后重试。":"Service unavailable. Try again later.","连接中断，请检查服务是否运行。":"Connection lost. Check that the service is running.",
      "切换明暗主题":"Switch theme",
      "连接论文项目库":"Connect to your library","登录写作 Agent 所在的服务器，即可查看已加入的论文。":"Sign in to the server where your writing agent works.",
      "服务器":"Server","主机地址或 SSH 别名":"Host or SSH alias","例如 lab-server":"e.g. lab-server","用户名":"Username",
      "已配置 SSH 别名可留空":"Optional with a configured alias","服务器上的 Linux 账户":"Linux account",
      "记住服务器和用户名":"Remember host and username","SSH 端口":"SSH port","留空使用系统设置，通常为 22":"Use the system default, usually 22",
      "默认端口":"Default","SSH 登录目标，隧道与项目库端口由启动器自动设置":"SSH target. The launcher selects the tunnel and library ports.",
      "ssh 用户名@服务器":"ssh user@host","连接并打开项目库":"Connect and open library","取消连接":"Cancel connection",
      "系统 OpenSSH 负责认证。如需密码，请在启动器窗口输入。阅读期间请保留该窗口。":"OpenSSH handles sign-in. Enter any password in the launcher window. Keep it open while reading.",
      "如何添加别的项目里的论文？":"How do I add another paper?",
      "在另一篇论文的目录里对 Agent 说「用 texview 把这篇论文和图表加入我的项目库」。同一服务器账户下的项目会自动显示，后续改稿不用重复加入。":"Ask the agent in that project to add the paper and its figures to your texview library. Use the same server and Linux account. Future changes sync automatically.",
      "正在连接…":"Connecting…","正在打开项目库…":"Opening library…","已连接，正在载入论文。":"Connected. Loading papers…",
      "请关闭此页，重新双击 Windows 项目库启动器。":"Close this page and reopen the Windows launcher.","本次登录入口已失效":"Sign-in link expired",
      "正在等待系统 OpenSSH":"Waiting for OpenSSH","如有提示，请切换到启动器窗口确认服务器指纹或输入 SSH 密码。完成后此页会自动打开项目库。":"Check the launcher window for a host fingerprint or password prompt. Your library will open automatically.",
      "连接没有成功":"Connection failed","请核对服务器和用户名后重试。":"Check the host and username, then retry.",
      "已取消，可修改后重新连接。":"Cancelled. You can edit the connection and try again.",
      "填写服务器地址或 SSH 别名，例如 lab-server。":"Enter a server address or SSH alias, such as lab-server.",
      "请检查用户名，不要包含空格或特殊命令。":"Check the username. Do not include spaces or commands.",
      "请检查服务器、用户名和 SSH 端口。":"Check your server, username and SSH port.",
      "未找到系统 OpenSSH 客户端，请先在 Windows 中启用它。":"Enable the Windows OpenSSH client first.",
      "系统 OpenSSH 启动失败，请检查客户端安装。":"OpenSSH could not start. Check the Windows client installation.",
      "认证等待超时，请重新连接。":"Sign-in timed out. Reconnect to retry.",
      "SSH 连接中断，请重试。":"SSH disconnected. Try again.",
      "请查看启动器窗口中的 SSH 提示，检查用户名、地址、端口和密码，并确认该账户已安装 texview 技能。":"Check the SSH prompt, username, address, port and password. Verify that this account has the texview skill installed.",
      "服务端暂时无法分配端口，请重试。":"The server could not assign a port. Try again.",
      "无法确认项目库身份，请检查 SSH 端口转发权限后重试。":"Could not verify the library. Check SSH port forwarding permissions.",
      "未收到项目库启动信息，请检查远端技能版本。":"No library response. Check the installed texview version.",
      "本机连接出现错误，请检查启动器窗口后重试。":"Check the launcher window for connection details and try again.",
      "浏览器连接已中断，请重试。":"Browser disconnected. Try again.",
      "无法识别此操作。":"Unknown action.",
      "SSH 端口需在 1 至 65535 之间。":"Use an SSH port from 1 to 65535.","正在启动本机 OpenSSH…":"Starting local OpenSSH…"
    };
    const L=s=>english&&Object.hasOwn(loginText,s)?loginText[s]:s;
    const switcher=document.getElementById("language");
    document.addEventListener("DOMContentLoaded",()=>{
      const title=document.title,labels=[];
      const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
      while(walker.nextNode()){
        const node=walker.currentNode,source=node.nodeValue,raw=source.trim();
        if(node.parentElement.closest("script,style,#language,#message,#preview,#buttonText,#reveal"))continue;
        if(Object.hasOwn(loginText,raw))labels.push(()=>node.nodeValue=source.replace(raw,()=>L(raw)));
      }
      for(const field of ["title","aria-label","placeholder"]){
        for(const node of document.querySelectorAll("["+field+"]")){
          const source=node.getAttribute(field);
          if(Object.hasOwn(loginText,source))labels.push(()=>node.setAttribute(field,L(source)));
        }
      }
      function apply(lang){
        document.documentElement.lang=lang;english=lang==="en";
        switcher.lang=english?"zh-CN":"en";
        switcher.querySelector("span").textContent=english?"中文":"English";
        switcher.title=english?"切换为简体中文":"Switch to English";
        switcher.setAttribute("aria-label",switcher.title);
        document.title=L(title);
        for(const draw of labels)draw();
        document.dispatchEvent(new Event("texview:language"));
      }
      switcher.onclick=()=>{
        apply(english?"zh-CN":"en");
        try{localStorage.setItem("texview.2.language",JSON.stringify(document.documentElement.lang))}catch{}
      };
      window.addEventListener("storage",event=>{
        if(event.key!=="texview.2.language")return;
        try{
          const value=JSON.parse(event.newValue);
          if(value==="en"||value==="zh-CN")apply(value);
        }catch{}
      });
      apply(document.documentElement.lang);
    });
    document.getElementById("theme").onclick=()=>{
      const root=document.documentElement;
      root.dataset.theme=root.dataset.theme==="dark"?"light":"dark";
      try{localStorage.setItem("texview.2.theme",JSON.stringify(root.dataset.theme))}catch{}
    };
  </script>
  <section class="panel" aria-labelledby="title">
    <h1 id="title">连接论文项目库</h1>
    <p class="intro">登录写作 Agent 所在的服务器，即可查看已加入的论文。</p>
    <form id="connect" autocomplete="off">
      <fieldset id="fields" disabled>
        <label class="field" for="server">
          <span class="fieldTitle">服务器 <small>主机地址或 SSH 别名</small></span>
          <span class="box">
            <svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.1M7 16.5h.1"/></svg>
            <input id="server" type="text" required placeholder="例如 lab-server" maxlength="200" spellcheck="false" autocapitalize="off" inputmode="url" dir="ltr">
          </span>
        </label>
        <label class="field" for="loginName">
          <span class="fieldTitle">用户名 <small>已配置 SSH 别名可留空</small></span>
          <span class="box">
            <svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-8 16-8 16 0"/></svg>
            <input id="loginName" type="text" placeholder="服务器上的 Linux 账户" maxlength="64" spellcheck="false" autocapitalize="off" dir="ltr">
          </span>
        </label>
        <div class="row">
          <label class="check"><input id="remember" type="checkbox">记住服务器和用户名</label>
          <button id="portToggle" type="button" class="flat" aria-expanded="false" aria-controls="advanced">
            SSH 端口 <svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
          </button>
        </div>
        <div id="advanced" hidden>
          <label class="field" for="sshPort">
            <span class="fieldTitle">SSH 端口 <small>留空使用系统设置，通常为 22</small></span>
            <span class="box"><input id="sshPort" type="text" inputmode="numeric" placeholder="默认端口" maxlength="5" dir="ltr"></span>
          </label>
        </div>
        <div id="connection" title="SSH 登录目标，隧道与项目库端口由启动器自动设置">
          <svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5l7 7-7 7m9 0h7"/></svg>
          <code id="preview" dir="ltr">ssh 用户名@服务器</code>
        </div>
      </fieldset>
      <div id="message" class="notice" role="status" aria-live="polite" hidden></div>
      <button class="primary" id="enter" type="submit" disabled><span id="busy" class="spin" hidden></span><span id="buttonText">连接并打开项目库</span>
        <svg class="ico" id="arrow" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12h16m-6-6 6 6-6 6"/></svg>
      </button>
      <button id="cancel" type="button" hidden>取消连接</button>
    </form>
    <p class="hint">
      <svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l8 3v5c0 5-3 8-8 10-5-2-8-5-8-10V6zM8.5 11.5l2.5 2.5 4.5-5"/></svg>
      <span>系统 OpenSSH 负责认证。如需密码，请在启动器窗口输入。阅读期间请保留该窗口。</span>
    </p>
    <details><summary>如何添加别的项目里的论文？</summary>
      <p>在另一篇论文的目录里对 Agent 说「用 texview 把这篇论文和图表加入我的项目库」。同一服务器账户下的项目会自动显示，后续改稿不用重复加入。</p>
    </details>
    <script nonce="{{nonce}}">
    {
      const $=id=>document.getElementById(id);
      const server=$("server"),user=$("loginName"),port=$("sshPort"),notice=$("message");
      const session="texview.connect.key";
      let key=location.hash.slice(1),timer,sequence=0;
      if(location.hash)history.replaceState(null,"",location.pathname);
      try{
        if(key)sessionStorage.setItem(session,key);
        else key=sessionStorage.getItem(session)||"";
      }catch{}
      const part=/^[a-zA-Z0-9_][a-zA-Z0-9._-]*$/;
      function preview(){
        const host=server.value.trim(),login=user.value.trim(),p=port.value.trim();
        const valid=part.test(host)&&(!login||part.test(login))&&(!p||/^[1-9][0-9]{0,4}$/.test(p)&&+p<=65535);
        $("preview").textContent=valid?"ssh "+(p?"-p "+p+" ":"")+(login?login+"@":"")+host:L("ssh 用户名@服务器");
      }
      function advanced(show){
        $("advanced").hidden=!show;$("portToggle").setAttribute("aria-expanded",String(show));
      }
      $("portToggle").onclick=()=>{advanced($("advanced").hidden);if(!$("advanced").hidden)port.focus()};
      for(const field of [server,user,port])field.oninput=()=>{notice.hidden=true;preview()};
      server.addEventListener("paste",e=>{
        const input=e.clipboardData.getData("text/plain").trim();
        // Extract fields only. Neither pasted text nor arbitrary SSH flags are executed.
        const m=input.match(/^(?:ssh\s+(?:-p\s+([1-9]\d{0,4})\s+)?)?([a-zA-Z0-9_][\w.-]{0,63})@([a-zA-Z0-9_][\w.-]{0,199})$/);
        if(!m)return;
        e.preventDefault();user.value=m[2];server.value=m[3];port.value=m[1]||"";
        advanced(!!m[1]);notice.hidden=true;preview();
      });
      let lastNotice,connecting=false,opening=false;
      document.addEventListener("texview:language",()=>{
        preview();
        $("buttonText").textContent=L(opening?"正在打开项目库…":connecting?"正在连接…":"连接并打开项目库");
        if(lastNotice&&!notice.hidden)message(...lastNotice);
      });
      function message(text,error=false,title=""){
        lastNotice=[text,error,title];
        notice.hidden=!text;notice.className="notice"+(error?" error":"");
        notice.textContent="";
        if(title){const h=document.createElement("strong");h.textContent=L(title);notice.append(h)}
        notice.append(L(text));
      }
      function pending(active){
        connecting=active;
        $("fields").disabled=$("enter").disabled=active;
        $("cancel").hidden=$("busy").hidden=!active;
        $("arrow").hidden=active;$("buttonText").textContent=L(active?"正在连接…":"连接并打开项目库");
      }
      function invalid(field,text){message(text,true);field.focus()}
      function stop(){
        clearTimeout(timer);sequence++;pending(false);
      }
      function unavailable(){
        stop();$("fields").disabled=$("enter").disabled=true;
        message("请关闭此页，重新双击 Windows 项目库启动器。",true,"本次登录入口已失效");
      }
      async function request(action,data={}){
        const controller=new AbortController(),limit=setTimeout(()=>controller.abort(),17000);
        try{
          const response=await fetch("/api/"+action,{method:"POST",cache:"no-store",signal:controller.signal,
            headers:{"Content-Type":"application/json","X-Texview-Launch":key},body:JSON.stringify(data)});
          if(!response.ok)throw new Error();
          return await response.json();
        }finally{clearTimeout(limit)}
      }
      async function update(action,data={}){
        clearTimeout(timer);
        const id=++sequence;
        try{
          const s=await request(action,data);
          if(id!==sequence)return;
          if(action==="info"){
            server.value=s.server||"";user.value=s.user||"";port.value=s.port||"";$("remember").checked=!!s.remember;
            advanced(!!port.value);preview();
          }
          if(s.state==="connected"){
            if(!Number.isInteger(s.localPort)||s.localPort<1024||s.localPort>65535||!/^[A-Za-z0-9_-]{32}$/.test(s.ticket))return unavailable();
            try{sessionStorage.removeItem(session)}catch{}
            opening=true;$("cancel").hidden=true;$("buttonText").textContent=L("正在打开项目库…");
            message(s.warning||"已连接，正在载入论文。");
            location.replace("http://127.0.0.1:"+s.localPort+"/?ticket="+s.ticket+"&lang="+document.documentElement.lang);
            return;
          }
          if(s.state==="connecting"){
            pending(true);
            message("如有提示，请切换到启动器窗口确认服务器指纹或输入 SSH 密码。完成后此页会自动打开项目库。",false,"正在等待系统 OpenSSH");
            timer=setTimeout(()=>update("status"),650);
            return;
          }
          pending(false);
          if(s.state==="error")message(s.error||"请核对服务器和用户名后重试。",true,"连接没有成功");
          else message(action==="cancel"?"已取消，可修改后重新连接。":"");
          if(action==="info")(server.value?user.value?$("enter"):user:server).focus();
        }catch{if(id===sequence)unavailable()}
      }
      $("connect").onsubmit=e=>{
        e.preventDefault();if($("enter").disabled)return;
        const host=server.value.trim(),login=user.value.trim(),p=port.value.trim();
        if(!part.test(host)||host.length>200)return invalid(server,"填写服务器地址或 SSH 别名，例如 lab-server。");
        if(login&&(!part.test(login)||login.length>64))return invalid(user,"请检查用户名，不要包含空格或特殊命令。");
        if(p&&(!/^[1-9]\d{0,4}$/.test(p)||+p>65535)){
          advanced(true);return invalid(port,"SSH 端口需在 1 至 65535 之间。");
        }
        pending(true);message("正在启动本机 OpenSSH…");
        update("connect",{server:host,user:login,port:p,remember:$("remember").checked});
      };
      $("cancel").onclick=()=>update("cancel");
      if(/^[a-f0-9]{64}$/.test(key))update("info");else unavailable();
    }
    </script>

  </section>
</main>
</body>
</html>
'@
try {
    Start-TexviewLogin $texviewPage ''
} catch {
    Write-Host ('texview · '+$_.Exception.Message) -ForegroundColor Red
    exit 1
}
