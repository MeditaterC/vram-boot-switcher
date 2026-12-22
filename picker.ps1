# The complete UI model arrives over stdin, separate from the script.
$data = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd())) | ConvertFrom-Json
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
function Get-SwitchText([string]$English, [string]$Chinese) {
    if ($data.chinese) { return $Chinese }
    return $English
}
$form = New-Object System.Windows.Forms.Form
$form.Text = (Get-SwitchText 'VRAM & Boot Switcher' '显存与系统切换')
$form.Font = New-Object System.Drawing.Font((Get-SwitchText 'Segoe UI' 'Microsoft YaHei UI'), 10)
$form.AutoScaleMode = 'Dpi'
$form.AutoScaleDimensions = New-Object System.Drawing.SizeF(96, 96)
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.MinimizeBox = $false
$form.ClientSize = New-Object System.Drawing.Size(514, 402)

function Add-SwitchControl($kind, $label, $x, $y, $width, $height) {
    $control = New-Object ('System.Windows.Forms.' + $kind)
    $control.Text = $label
    $control.SetBounds($x, $y, $width, $height)
    if ($kind -eq 'Label') {
        $control.AutoEllipsis = $true
        $control.UseMnemonic = $false
    }
    $form.Controls.Add($control)
    return $control
}

$null = Add-SwitchControl 'Label' (Get-SwitchText 'Next boot' '下次启动') 24 18 464 24
$boot = Add-SwitchControl 'ComboBox' '' 24 46 466 32
$boot.DropDownStyle = 'DropDownList'
foreach ($row in $data.entries) { $null = $boot.Items.Add($row.title) }
$detail = Add-SwitchControl 'Label' '' 24 82 466 44
$detail.ForeColor = [Drawing.SystemColors]::GrayText
$null = Add-SwitchControl 'Label' (Get-SwitchText 'Reserved VRAM' '预留显存') 24 142 114 28
$size = Add-SwitchControl 'ComboBox' '' 160 138 330 30
$size.DropDownStyle = 'DropDownList'
$size.Items.AddRange([object[]]$data.sizes)
$size.SelectedIndex = 0
$size.Enabled = $data.sizes.Count -gt 1
$current = Add-SwitchControl 'Label' $data.current 24 176 466 42
$current.ForeColor = [Drawing.SystemColors]::GrayText
$null = Add-SwitchControl 'Label' (Get-SwitchText 'After applying' '完成设置后') 24 227 120 28
$restart = Add-SwitchControl 'RadioButton' (Get-SwitchText 'Restart' '重启') 160 222 110 30
$off = Add-SwitchControl 'RadioButton' (Get-SwitchText 'Shut down' '关机') 310 222 110 30
$restart.Checked = $true
$note = Add-SwitchControl 'Label' '' 24 272 468 64
$back = Add-SwitchControl 'Button' (Get-SwitchText 'Cancel' '取消') 24 342 224 38
$go = Add-SwitchControl 'Button' (Get-SwitchText 'Restart now' '立即重启') 264 342 226 38
$back.DialogResult = 'Cancel'
$go.DialogResult = 'OK'
$form.CancelButton = $back
$form.AcceptButton = $back
$form.Tag = -1

function Update-SwitchAction {
    $go.Text = if ($off.Checked) { (Get-SwitchText 'Shut down now' '立即关机') } else { (Get-SwitchText 'Restart now' '立即重启') }
    $go.Enabled = ($boot.SelectedIndex -ge 0 -and $size.SelectedIndex -ge 0 -and
                   ($restart.Checked -xor $off.Checked) -and -not $data.pending)
    if ($data.pending) {
        $note.Text = (Get-SwitchText "A one-time boot to $($data.pending) is already scheduled. It will stay in place." "已有一次性启动计划 $($data.pending)，本次不会覆盖。")
    } elseif ($boot.SelectedIndex -lt 0) {
        $note.Text = (Get-SwitchText 'Choose the system to start next.' '请手动选择下次启动的系统。')
    } else {
        $note.Text = (Get-SwitchText 'The boot choice applies once. Save your work before continuing.' '仅限下一次启动。点击后立即执行，请先保存工作。')
        if ($size.SelectedIndex -gt 0) {
            $note.Text += [Environment]::NewLine + (Get-SwitchText 'The firmware may delay the change. Check VRAM after boot.' '固件可能延迟应用显存设置，请在开机后核实。')
        }
    }
}

$boot.Add_SelectedIndexChanged({
    if ($form.Tag -ge 0) {
        $previous = $data.entries[$form.Tag]
        $previous.size = $size.SelectedIndex
        $previous.off = $off.Checked
    }
    $form.Tag = $boot.SelectedIndex
    if ($form.Tag -ge 0) {
        $chosen = $data.entries[$form.Tag]
        $detail.Text = $chosen.detail
        $size.SelectedIndex = $chosen.size
        if ($chosen.off) { $off.Checked = $true } else { $restart.Checked = $true }
    }
    Update-SwitchAction
})
$size.Add_SelectedIndexChanged({ Update-SwitchAction })
$off.Add_CheckedChanged({ Update-SwitchAction })
$restart.Add_CheckedChanged({ Update-SwitchAction })
$boot.SelectedIndex = $data.default
Update-SwitchAction
try {
    if ($form.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK -and $go.Enabled) {
        [PSCustomObject]@{entry=$boot.SelectedIndex; size=$size.SelectedIndex; off=$off.Checked} |
            ConvertTo-Json -Compress
    } else {
        'null'
    }
} finally {
    $form.Dispose()
}
