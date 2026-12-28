# Windows PowerShell 5.1. Project metadata only, no passwords, tickets or document data.
$script:TexviewStore = Join-Path $env:LOCALAPPDATA 'texview'
$script:TexviewPapersFile = Join-Path $script:TexviewStore 'projects.json'

function Test-TexviewConnection([string]$target, [string]$remotePath) {
    if ($target -cnotmatch '\A[a-zA-Z0-9_][a-zA-Z0-9_.@:-]*\z') {
        throw '请输入 user@host 或 SSH 别名。'
    }
    if ($remotePath -notmatch '\A~?/' -or $remotePath -match '[''"\x00-\x1f\\]') {
        throw '服务器脚本路径须以 / 或 ~/ 开头，且不含引号、换行或反斜线。'
    }
}
function Test-TexviewPaper($paper) {
    Test-TexviewConnection $paper.target $paper.remotePath
    if ($paper.id -cnotmatch '\A[a-f0-9]{32}\z' -or $paper.instance -cnotmatch '\A(?:[a-f0-9]{32})?\z') {
        throw '项目或服务标识无效。'
    }
    if ([string]::IsNullOrWhiteSpace($paper.name) -or $paper.name -match '[\x00-\x1f]') {
        throw '请填写项目名称。'
    }
    if ($paper.path -notmatch '\A~?/.+' -or $paper.path -match '[\x00-\x1f\x7f]' -or $paper.path.Length -gt 4096) {
        throw '请输入服务器上的具体论文目录，以 / 或 ~/ 开头。'
    }
    if ($paper.mode -cnotin @('read','track','build') -or $paper.keepRunning -isnot [bool] -or $paper.pdfOnly -isnot [bool]) {
        throw '项目模式无效。'
    }
    foreach ($number in @($paper.localPort,$paper.remotePort)) {
        if ([string]$number -cnotmatch '\A(?:0|[1-9][0-9]{0,4})\z' -or [int]$number -gt 65535) {
            throw '项目端口无效。'
        }
    }
    if ($paper.instance -and (-not $paper.keepRunning -or -not [int]$paper.remotePort)) {
        throw '后台实例缺少对应的项目端口。'
    }
}
function Read-TexviewPapers {
    if (-not (Test-Path -LiteralPath $script:TexviewPapersFile)) { return }
    $settings = Get-Content -LiteralPath $script:TexviewPapersFile -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($settings.version -ne 1) { throw '无法识别常用项目文件版本。' }
    foreach ($paper in @($settings.projects)) {
        Test-TexviewPaper $paper
        $paper
    }
}
function Get-TexviewPaper([string]$id) {
    $found = @(Read-TexviewPapers | Where-Object { $_.id -ceq $id })
    if ($found.Count -ne 1) { throw '未找到唯一的项目。请重新打开常用项目列表。' }
    return $found[0]
}
function Save-TexviewPaper($paper, [switch]$Remove) {
    Test-TexviewPaper $paper
    [void][System.IO.Directory]::CreateDirectory($script:TexviewStore)
    $lock = [System.Threading.Mutex]::new($false, 'Local\TexviewPapersV1')
    $held = $false
    try {
        try { $held = $lock.WaitOne(5000) } catch [System.Threading.AbandonedMutexException] { $held = $true }
        if (-not $held) { throw '另一个窗口正在保存项目。请稍后再试。' }
        $items = @(Read-TexviewPapers | Where-Object { $_.id -cne $paper.id })
        if (-not $Remove) { $items = @($paper) + $items }
        $json = ConvertTo-Json -InputObject ([ordered]@{version=1;projects=$items}) -Depth 5
        $stage = Join-Path $script:TexviewStore ([guid]::NewGuid().ToString('N') + '.tmp')
        try {
            [System.IO.File]::WriteAllText($stage,$json,[System.Text.UTF8Encoding]::new($true))
            if ([System.IO.File]::Exists($script:TexviewPapersFile)) {
                [System.IO.File]::Replace($stage,$script:TexviewPapersFile,($stage + '.bak'))
            } else {
                [System.IO.File]::Move($stage,$script:TexviewPapersFile)
            }
        } finally {
            [System.IO.File]::Delete($stage)
            [System.IO.File]::Delete($stage + '.bak')
        }
    } finally {
        if ($held) { $lock.ReleaseMutex() }
        $lock.Dispose()
    }
}
function Get-TexviewRemoteScript([string]$remotePath) {
    Test-TexviewConnection 'alias' $remotePath
    if ($remotePath.StartsWith('~/')) { return "~/'" + $remotePath.Substring(2) + "'" }
    return "'$remotePath'"
}
function Get-TexviewPaperCommand($paper, [int]$port) {
    Test-TexviewPaper $paper
    if ($port -lt 1 -or $port -gt 65535) { throw '无效的服务端口。' }
    $remote = Get-TexviewRemoteScript $paper.remotePath
    $command = "exec python3 -B $remote serve --port $port --ssh-session --project-stdin"
    if ($paper.mode -eq 'build') { $command += ' --build' }
    if ($paper.mode -eq 'track') { $command += ' --track-pdf' }
    if ($paper.pdfOnly) { $command += ' --pdf-only' }
    if ($paper.keepRunning) { $command += ' --keep-running' }
    return $command
}
function Write-TexviewPaperPacket($stream, $paper) {
    Test-TexviewPaper $paper
    $record = [ordered]@{path=$paper.path;profile=$paper.id;instance=$paper.instance}
    $json = ConvertTo-Json -InputObject $record -Compress
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($json + "`n")
    if ($bytes.Length -gt 16384) { throw '目录路径过长。' }
    $stream.Write($bytes,0,$bytes.Length)
    $stream.Flush()
}
function Get-TexviewLocalPort([int]$preferred=0) {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback,$preferred)
    try {
        $listener.ExclusiveAddressUse = $true
        $listener.Start()
        return $listener.LocalEndpoint.Port
    } catch {
        if ($preferred) { return Get-TexviewLocalPort }
        throw
    } finally {
        $listener.Stop()
    }
}
