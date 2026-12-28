# Optional PowerShell tests with an isolated LOCALAPPDATA and no SSH credentials.
param([switch]$TestPort)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$dir = Join-Path ([System.IO.Path]::GetTempPath()) ('tv-ps-test-' + [guid]::NewGuid().ToString('N'))
$existingDirectory = $env:LOCALAPPDATA
try {
    $env:LOCALAPPDATA = $dir
    $client = Join-Path (Split-Path $PSScriptRoot -Parent) 'client'
    foreach ($source in (Get-ChildItem -LiteralPath $client -Filter '*.ps1')) {
        $tokens = $null
        $errors = $null
        $null = [System.Management.Automation.Language.Parser]::ParseFile($source.FullName,[ref]$tokens,[ref]$errors)
        if ($errors) { throw ($errors | Out-String) }
    }
    $launcher = Get-Content -LiteralPath (Join-Path $client 'texview-library.cmd') -Raw -Encoding UTF8
    if ($launcher -cnotmatch ' -Command "([^"\r\n]+)"') { throw 'Missing standalone launcher' }
    $command = $Matches[1]
    $tokens = $null
    $errors = $null
    $null = [System.Management.Automation.Language.Parser]::ParseInput($command,[ref]$tokens,[ref]$errors)
    if ($errors) { throw ($errors | Out-String) }
    $at = $launcher.IndexOf('# TEXVIEW SCRIPT START',[StringComparison]::Ordinal)
    if ($at -lt 0) { throw 'Missing launcher entry marker' }
    $embedded = $launcher.Substring($at)
    $null = [System.Management.Automation.Language.Parser]::ParseInput($embedded,[ref]$tokens,[ref]$errors)
    if ($errors) { throw ($errors | Out-String) }
    if ($embedded -notlike '*library --organize --ssh-session --port*') { throw 'Missing library mode' }
    $end = $embedded.IndexOf('# Embedded assets begin here.',[StringComparison]::Ordinal)
    if ($end -lt 0) { throw 'Missing launcher functions' }
    . ([ScriptBlock]::Create($embedded.Substring(0,$end)))
    $firstKey = New-TexviewSecret
    if ($firstKey -cnotmatch '^[0-9a-f]{64}$' -or $firstKey -ceq (New-TexviewSecret)) { throw 'Invalid launcher nonce' }
    $profiles = Join-Path $dir 'login'
    $guest = Get-TexviewDefaults $profiles ''
    if ($guest.server -or $guest.user -or $guest.remember) { throw 'No default host expected' }
    $alias = Get-TexviewDefaults $profiles 'lab-host'
    if ($alias.server -cne 'lab-host' -or $alias.user) { throw 'SSH alias lookup' }
    $preset = Get-TexviewDefaults $profiles 'researcher@lab-host'
    if ($preset.server -cne 'lab-host' -or $preset.user -cne 'researcher') { throw 'Personal preset lookup' }
    Save-TexviewDestination $profiles $preset $guest
    if ([IO.Directory]::Exists($profiles)) { throw 'No settings may be saved without an explicit opt-in' }
    [void][IO.Directory]::CreateDirectory($profiles)
    [IO.File]::WriteAllText((Join-Path $profiles 'library-host.txt'),'old@previous-host')
    if ((Get-TexviewDefaults $profiles '').server -cne 'previous-host') { throw 'Legacy preference' }
    if ((Get-TexviewDefaults $profiles 'new-host').server -cne 'new-host') { throw 'Preset precedence' }
    $chosen = [pscustomobject]@{server='chosen-host';user='author';port='2222';remember=$true}
    Save-TexviewDestination $profiles $chosen $guest
    $after = Get-TexviewDefaults $profiles 'new-host'
    if ($after.server -cne 'chosen-host' -or $after.port -cne '2222' -or !$after.remember) { throw 'Login settings persistence' }
    $chosen.remember = $false
    Save-TexviewDestination $profiles $chosen $after
    if ((Get-TexviewDefaults $profiles 'new-host').server -cne 'new-host') { throw 'Forget saved login' }
    foreach ($bad in @('bad server','-o','a;cd','folder/path','user@host')) {
        $chosen.server = $bad
        if (Test-TexviewDestination $chosen) { throw 'Invalid host accepted' }
    }
    $chosen.server = 'valid-host'
    $chosen | Add-Member -MemberType NoteProperty -Name extra -Value 'ignore'
    if (Test-TexviewDestination $chosen) { throw 'Unexpected field accepted' }

    . (Join-Path $client 'texview-profiles.ps1')
    $paper = [pscustomobject][ordered]@{
        id=[guid]::NewGuid().ToString('N');name='论文 甲';target='ssh-test'
        path='/tmp/论文 空格 '' & $(echo) "a"';remotePath='~/tools 目录/texview.py';mode='read'
        keepRunning=$false;pdfOnly=$false;localPort=0;remotePort=0;instance='';lastUsed=''
    }
    if (@(Read-TexviewPapers).Count) { throw 'Expected empty settings' }
    Save-TexviewPaper $paper
    $second = Get-TexviewPaper $paper.id
    $second.id = [guid]::NewGuid().ToString('N')
    $second.mode = 'track'
    $second.keepRunning = $true
    $second.pdfOnly = $true
    $second.remotePort = 58290
    $second.instance = '7'*32
    $second.name = '论文 乙'
    Save-TexviewPaper $second
    if (@(Read-TexviewPapers).Count -ne 2 -or @(Read-TexviewPapers)[0].name -cne '论文 乙') { throw 'Project list order' }
    Save-TexviewPaper $paper
    if (@(Read-TexviewPapers)[0].id -cne $paper.id) { throw 'Recent project order' }
    $first = Get-TexviewPaper $paper.id
    if ($first.path -cne $paper.path) { throw 'UTF-8 round trip' }
    $cmd = Get-TexviewPaperCommand $first 58115
    if ($cmd.Contains($paper.path) -or $cmd -match 'build|track-pdf|keep-running|pdf-only') { throw 'Read-only mode' }
    if (-not $cmd.Contains("~/'tools 目录/texview.py' serve --port 58115 --ssh-session --project-stdin")) { throw 'Script quoting' }
    $cmd = Get-TexviewPaperCommand $second 58290
    if ($cmd -notlike '*--track-pdf --pdf-only --keep-running' -or $cmd.Contains($paper.path)) { throw 'Flags' }
    $stream = [System.IO.MemoryStream]::new()
    Write-TexviewPaperPacket $stream $second
    $bytes = $stream.ToArray()
    $stream.Close()
    $packet = [System.Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json
    if ($packet.path -cne $paper.path -or $bytes[0] -ne 123 -or $bytes[-1] -ne 10) { throw 'Packet format' }
    foreach ($unsafeTarget in @('-oProxyCommand=bad','punctuation;','bad server','host"bad')) {
        $rejected = $false
        try { Test-TexviewConnection $unsafeTarget '~/script.py' } catch { $rejected = $true }
        if (-not $rejected) { throw 'Invalid target accepted' }
    }
    foreach ($bad in @("~/'a'","tmp/script","/a`nb",'/a"b')) {
        $rejected = $false
        try { Test-TexviewConnection 'test' $bad } catch { $rejected = $true }
        if (-not $rejected) { throw 'Invalid script path accepted' }
    }
    if ($TestPort) {
        $busy = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback,0)
        try {
            $busy.Start()
            $port = Get-TexviewLocalPort $busy.LocalEndpoint.Port
            if ($port -eq $busy.LocalEndpoint.Port -or $port -eq 0) { throw 'Port conflict' }
            if ((Get-TexviewLocalPort $port) -ne $port) { throw 'Preferred port reuse' }
        } finally { $busy.Stop() }
    }
    Save-TexviewPaper $second -Remove
    Save-TexviewPaper $first -Remove
    if (@(Read-TexviewPapers).Count) { throw 'Removal' }
    Write-Output 'PowerShell profile and command tests passed'
} finally {
    $env:LOCALAPPDATA = $existingDirectory
    if ([System.IO.Directory]::Exists($dir)) { [System.IO.Directory]::Delete($dir,$true) }
}
