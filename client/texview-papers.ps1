#Requires -Version 5.1
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'texview-profiles.ps1')
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

function Get-TexviewColor([string]$hex) {
    return [System.Drawing.ColorTranslator]::FromHtml($hex)
}
$green = Get-TexviewColor '#245C49'
$ink = Get-TexviewColor '#24312A'
$muted = Get-TexviewColor '#5D695F'
$beige = Get-TexviewColor '#F1F0E8'
$base = Get-TexviewColor '#FCFBF7'
$border = Get-TexviewColor '#DCDDD3'
$warning = Get-TexviewColor '#8A540C'
$form = [System.Windows.Forms.Form]::new()
$form.Text = 'texview  ·  我的论文'
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.BackColor = $base
$form.ForeColor = $ink
$form.Font = [System.Drawing.Font]::new('Microsoft YaHei UI',9.5)
$form.AutoScaleDimensions = [System.Drawing.SizeF]::new(96,96)
$form.AutoScaleMode = 'Dpi'
$form.ClientSize = [System.Drawing.Size]::new(858,574)
$form.SuspendLayout()
$tip = [System.Windows.Forms.ToolTip]::new()
$tip.AutoPopDelay = 18000

function New-TexviewControl($parent, [string]$kind, $text, $x, $y, $w, $h) {
    $control = New-Object -TypeName ('System.Windows.Forms.' + $kind)
    $control.Text = $text
    $control.SetBounds($x,$y,$w,$h)
    if ($kind -eq 'Label') { $control.TextAlign = 'MiddleLeft' }
    if ($kind -eq 'Button') {
        $control.FlatStyle = 'Flat'
        $control.FlatAppearance.BorderColor = $border
        $control.Cursor = [System.Windows.Forms.Cursors]::Hand
        $control.UseVisualStyleBackColor = $false
    }
    if ($kind -eq 'TextBox') {
        $control.BackColor = [System.Drawing.Color]::White
        $control.BorderStyle = 'FixedSingle'
    }
    $parent.Controls.Add($control)
    return $control
}
function Set-TexviewHeading($label,$size) {
    $label.Font = [System.Drawing.Font]::new('Microsoft YaHei UI',[single]$size,[System.Drawing.FontStyle]::Bold)
}
function Show-TexviewProblem([string]$message) {
    [void][System.Windows.Forms.MessageBox]::Show($form,$message,'texview','OK','Warning')
}
$rail = New-TexviewControl $form Panel '' 0 0 255 574
$rail.BackColor = $beige
$brand = New-TexviewControl $rail Label 'texview' 22 13 200 48
$brand.Font = [System.Drawing.Font]::new('Georgia',22,[System.Drawing.FontStyle]::Bold)
$brand.ForeColor = $green
$sub = New-TexviewControl $rail Label '常用项目' 24 69 140 26
$sub.ForeColor = $muted
$newButton = New-TexviewControl $rail Button '＋ 新建' 155 65 76 32
$newButton.ForeColor = $green
$list = New-TexviewControl $rail ListBox '' 12 112 231 397
$list.BorderStyle = 'None'
$list.BackColor = $beige
$list.IntegralHeight = $false
$list.DrawMode = 'OwnerDrawFixed'
$list.ItemHeight = 61
$list.DisplayMember = 'name'
$list.AccessibleName = '常用项目，双击打开'
$help = New-TexviewControl $rail Label "双击项目即可打开。`r`n连接信息仅保存在这台电脑上。" 22 510 229 51
$help.Font = [System.Drawing.Font]::new('Microsoft YaHei UI',8.5)
$help.ForeColor = $muted
$heading = New-TexviewControl $form Label '添加第一篇论文' 284 17 362 40
Set-TexviewHeading $heading 15
$remove = New-TexviewControl $form Button '从列表移除' 701 22 126 32
$subheading = New-TexviewControl $form Label '输入 Linux 服务器上的论文目录。SSH 登录由 Windows OpenSSH 处理。' 286 60 544 27
$subheading.ForeColor = $muted
$labels = @()
$fields = @()
foreach ($field in @('项目名称','SSH 目标','论文目录','服务端脚本')) {
    $y = 102 + $fields.Count * 45
    $labels += New-TexviewControl $form Label $field 286 $y 110 28
    $box = New-TexviewControl $form TextBox '' 395 ($y+1) 432 30
    $box.AccessibleName = $field
    $fields += $box
}
$paperName,$server,$pathBox,$scriptBox = $fields
$tip.SetToolTip($server,'填写 user@host 或 SSH 配置文件中的别名。登录密码由 OpenSSH 提示输入。')
$tip.SetToolTip($pathBox,'例如 ~/papers/article 。只选择希望查看的项目目录。')
$tip.SetToolTip($scriptBox,'Linux 端新版 texview.py 的完整路径，可包含中文和空格。')
$modeHeading = New-TexviewControl $form Label '打开方式' 286 284 103 30
Set-TexviewHeading $modeHeading 10
$read = New-TexviewControl $form RadioButton '只读' 395 284 92 30
$track = New-TexviewControl $form RadioButton '跟踪外部 PDF' 495 284 159 30
$build = New-TexviewControl $form RadioButton '自动编译' 667 284 145 30
$notice = New-TexviewControl $form Label '' 286 323 541 51
$notice.BackColor = $beige
$notice.Padding = [System.Windows.Forms.Padding]::new(11,1,11,1)
$only = New-TexviewControl $form CheckBox '仅查看 PDF，隐藏源码与日志' 286 384 525 29
$keep = New-TexviewControl $form CheckBox '服务器后台常驻，关闭此窗口后仍继续运行' 286 417 535 29
$summary = New-TexviewControl $form Label '' 286 452 545 43
$summary.ForeColor = $muted
$summary.Font = [System.Drawing.Font]::new('Microsoft YaHei UI',8.5)
$stop = New-TexviewControl $form Button '停止后台' 286 513 116 38
$save = New-TexviewControl $form Button '仅保存' 574 513 100 38
$launch = New-TexviewControl $form Button '打开论文   →' 685 513 142 38
$launch.BackColor = $green
$launch.ForeColor = [System.Drawing.Color]::White
$launch.FlatAppearance.BorderSize = 0
$form.AcceptButton = $launch
$script:currentPaper = $null
$script:action = ''
$script:chosen = ''
$script:seedTarget = ''
$script:seedScript = '~/.agents/skills/texview/scripts/texview.py'
$connection = Join-Path $script:TexviewStore 'connection.json'
if (Test-Path -LiteralPath $connection) {
    try {
        $old = Get-Content -LiteralPath $connection -Raw -Encoding UTF8 | ConvertFrom-Json
        Test-TexviewConnection $old.target $old.remotePath
        $script:seedTarget = $old.target
        $script:seedScript = $old.remotePath
    } catch { Write-Warning '无法读取旧连接配置，请填写服务器信息。' }
}

function Update-TexviewMode {
    $notice.ForeColor = $green
    $notice.Text = '只读取目录和已生成的 PDF。不会执行编译命令或写入论文目录。'
    if ($track.Checked) {
        $notice.Text = '适合由 Agent 编译的论文。将稳定的 PDF 另存到 .texview/history/，不会运行编译器。'
    } elseif ($build.Checked) {
        $notice.Text = '仅用于可信论文。保存源码后会调用服务器上的 TeX，更新 PDF 并写入历史快照。'
        $notice.ForeColor = $warning
    }
    $locked = $null -ne $script:currentPaper -and [bool]$script:currentPaper.instance
    if ($locked) {
        $summary.Text = '此项目已记录后台实例。打开会尝试重连，如需更改路径或模式，请先停止该实例。'
    } elseif ($keep.Checked) {
        $summary.Text = '仅监听服务器回环地址。SSH 断开后仍运行，需从这里停止后台。服务器会记录 PID。'
    } else {
        $summary.Text = '自动选取端口并建立 SSH 隧道。关闭连接窗口即停止此次服务。'
    }
    $stop.Visible = $locked
    $remove.Visible = $null -ne $script:currentPaper
    foreach ($control in @($server,$pathBox,$scriptBox,$read,$track,$build,$only,$keep,$remove)) {
        $control.Enabled = -not $locked
    }
}
function Show-TexviewPaper($paper) {
    $script:currentPaper = $paper
    if ($null -eq $paper) {
        $heading.Text = '添加论文'
        $paperName.Text = ''
        $server.Text = $script:seedTarget
        $scriptBox.Text = $script:seedScript
        $pathBox.Text = ''
        $read.Checked = $true
        $only.Checked = $false
        $keep.Checked = $false
    } else {
        $heading.Text = '我的论文'
        $paperName.Text = $paper.name
        $server.Text = $paper.target
        $pathBox.Text = $paper.path
        $scriptBox.Text = $paper.remotePath
        $read.Checked = $paper.mode -eq 'read'
        $track.Checked = $paper.mode -eq 'track'
        $build.Checked = $paper.mode -eq 'build'
        $only.Checked = $paper.pdfOnly
        $keep.Checked = $paper.keepRunning
        $script:seedTarget = $paper.target
        $script:seedScript = $paper.remotePath
    }
    Update-TexviewMode
}
function Update-TexviewList {
    $list.BeginUpdate()
    try {
        $list.Items.Clear()
        foreach ($project in @(Read-TexviewPapers)) { [void]$list.Items.Add($project) }
        if ($list.Items.Count) { $list.SelectedIndex = 0 } else { Show-TexviewPaper $null }
    } finally { $list.EndUpdate() }
}
function Save-TexviewFields([string]$action) {
    try {
        $existing = $script:currentPaper
        $path = $pathBox.Text.Trim()
        $name = $paperName.Text.Trim()
        if (-not $name) { $name = ($path.TrimEnd('/') -split '/')[-1] }
        $mode = 'read'
        if ($track.Checked) { $mode = 'track' }
        if ($build.Checked) { $mode = 'build' }
        $record = [pscustomobject][ordered]@{
            id=[guid]::NewGuid().ToString('N'); name=$name; target=$server.Text.Trim()
            path=$path; remotePath=$scriptBox.Text.Trim(); mode=$mode
            keepRunning=$keep.Checked; pdfOnly=$only.Checked
            localPort=0; remotePort=0; instance=''; lastUsed=''
        }
        if ($null -ne $existing) {
            $record.id = $existing.id
            $record.lastUsed = $existing.lastUsed
            if ($record.target -ceq $existing.target -and $record.path -ceq $existing.path) {
                $record.localPort = $existing.localPort
                $record.remotePort = $existing.remotePort
                $record.instance = $existing.instance
            }
        }
        Save-TexviewPaper $record
        if ($action -eq 'save') {
            Update-TexviewList
        } else {
            $script:chosen = $record.id
            $script:action = $action
            $form.Close()
        }
    } catch { Show-TexviewProblem $_.Exception.Message }
}
$list.Add_DrawItem({
    param($sender,$e)
    if ($e.Index -lt 0 -or $e.Index -ge $sender.Items.Count) { return }
    $item = $sender.Items[$e.Index]
    $active = ($e.State -band [System.Windows.Forms.DrawItemState]::Selected) -ne 0
    $back = $beige
    $front = $ink
    if ($active) { $back = Get-TexviewColor '#DDEBE2'; $front = $green }
    $brush = [System.Drawing.SolidBrush]::new($back)
    try {
        $rect = $e.Bounds
        $e.Graphics.FillRectangle($brush,$rect)
        $flags = [System.Windows.Forms.TextFormatFlags]'SingleLine,EndEllipsis,VerticalCenter,NoPrefix'
        $topLine = [System.Drawing.Rectangle]::new(($rect.X+9),($rect.Y+3),($rect.Width-16),[int]($rect.Height*0.47))
        $bottomLine = [System.Drawing.Rectangle]::new(($rect.X+9),($rect.Y+[int]($rect.Height*0.45)),($rect.Width-16),[int]($rect.Height*0.44))
        $details = $item.target
        if ($item.instance) { $details = '常驻  ·  ' + $details }
        [System.Windows.Forms.TextRenderer]::DrawText($e.Graphics,$item.name,$sender.Font,$topLine,$front,$flags)
        [System.Windows.Forms.TextRenderer]::DrawText($e.Graphics,$details,$help.Font,$bottomLine,$muted,$flags)
    } finally { $brush.Dispose() }
})
$list.Add_SelectedIndexChanged({ Show-TexviewPaper $list.SelectedItem })
$list.Add_DoubleClick({ if ($list.SelectedIndex -ge 0) { Save-TexviewFields 'open' } })
$newButton.Add_Click({ $list.ClearSelected(); Show-TexviewPaper $null; [void]$paperName.Focus() })
foreach ($option in @($read,$track,$build,$keep)) {
    $option.Add_CheckedChanged({ Update-TexviewMode })
}
$remove.Add_Click({
    try {
        $item = $script:currentPaper
        if ($null -eq $item -or $item.instance) { return }
        $answer = [System.Windows.Forms.MessageBox]::Show($form,'只移除这台电脑上的项目配置。服务器文件将保留。','从列表移除','OKCancel','Question')
        if ($answer -eq 'OK') { Save-TexviewPaper $item -Remove; Update-TexviewList }
    } catch { Show-TexviewProblem $_.Exception.Message }
})
$save.Add_Click({ Save-TexviewFields 'save' })
$launch.Add_Click({ Save-TexviewFields 'open' })
$stop.Add_Click({
    if ($null -eq $script:currentPaper -or -not $script:currentPaper.instance) { return }
    $answer = [System.Windows.Forms.MessageBox]::Show($form,'停止这个项目的常驻服务？打开的阅读页面会断开，已保存的版本会保留。','停止后台','OKCancel','Question')
    if ($answer -eq 'OK') { Save-TexviewFields 'stop' }
})
try {
    Update-TexviewList
    $form.ResumeLayout($true)
    [void]$form.ShowDialog()
} finally {
    $tip.Dispose()
    $form.Dispose()
}
if ($script:action) {
    $stopRequest = $script:action -eq 'stop'
    & (Join-Path $PSScriptRoot 'texview.ps1') -ProfileId $script:chosen -StopProject:$stopRequest
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
