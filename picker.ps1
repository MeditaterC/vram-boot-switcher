# The complete UI model arrives over stdin, separate from the script.
$data = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd())) | ConvertFrom-Json
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
function Get-SwitchText([string]$English, [string]$Chinese) {
    if ($data.chinese) { return $Chinese }
    return $English
}
# Development-only Python adapter. The distributed EXE uses windows/Window.cs.
$form = New-Object System.Windows.Forms.Form
$form.Text = (Get-SwitchText 'VRAM & Boot Switcher' '显存与系统切换')
$form.Font = New-Object System.Drawing.Font((Get-SwitchText 'Segoe UI' 'Microsoft YaHei UI'), 10)
$form.AutoScaleMode = 'None'
$form.AutoSize = $true
$form.AutoSizeMode = 'GrowAndShrink'
$form.AutoScroll = $true
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.MaximumSize = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea.Size
$hint = New-Object System.Windows.Forms.ToolTip
$unit = $form.Font.Height
$pad = [int]($unit/2)
$form.Padding = New-Object System.Windows.Forms.Padding($pad)
$table = New-Object System.Windows.Forms.TableLayoutPanel
$table.AutoSize = $true
$table.AutoSizeMode = 'GrowAndShrink'
$table.ColumnCount = 3
$table.RowCount = 5
$form.Controls.Add($table)
function Add-SwitchControl($kind, $label, $col, $row, $span) {
    $control = New-Object ('System.Windows.Forms.' + $kind)
    $control.Text = $label
    $control.AutoSize = $true
    $control.Anchor = 'Left, Right'
    $control.Margin = New-Object System.Windows.Forms.Padding($pad)
    if ($kind -eq 'ComboBox') {
        $control.DropDownStyle = 'DropDownList'
        $control.Width = $unit * 16
        $control.DropDownWidth = [Math]::Min($form.MaximumSize.Width, ($unit * 27))
    } elseif ($kind -eq 'Label') {
        $control.UseMnemonic = $false
    } else {
        $control.MinimumSize = New-Object System.Drawing.Size(($unit * 7), ($unit * 2))
        if ($kind -eq 'RadioButton') {
            $control.Appearance = 'Button'
            $control.TextAlign = 'MiddleCenter'
        }
    }
    $table.Controls.Add($control, $col, $row)
    $table.SetColumnSpan($control, $span)
    return $control
}
$null = Add-SwitchControl 'Label' (Get-SwitchText 'Next boot' '下次启动') 0 0 1
$boot = Add-SwitchControl 'ComboBox' '' 1 0 2
foreach ($row in $data.entries) { $null = $boot.Items.Add($row.title) }
$null = Add-SwitchControl 'Label' (Get-SwitchText 'Reserved VRAM' '预留显存') 0 1 1
$size = Add-SwitchControl 'ComboBox' '' 1 1 2
$size.Items.AddRange([object[]]$data.sizes)
$size.SelectedIndex = 0
$size.Enabled = $data.sizes.Count -gt 1
$hint.SetToolTip($size, $data.current)
$null = Add-SwitchControl 'Label' (Get-SwitchText 'Power' '电源操作') 0 2 1
$restart = Add-SwitchControl 'RadioButton' (Get-SwitchText 'Restart' '重启') 1 2 1
$off = Add-SwitchControl 'RadioButton' (Get-SwitchText 'Shut down' '关机') 2 2 1
$restart.Checked = $true
if ($data.pending) {
    $null = Add-SwitchControl 'Label' (Get-SwitchText "Already scheduled to boot $($data.pending)" "已有一次性启动计划 $($data.pending)") 0 3 3
}
$back = Add-SwitchControl 'Button' (Get-SwitchText 'Cancel' '取消') 0 4 1
$go = Add-SwitchControl 'Button' (Get-SwitchText 'Restart now' '立即重启') 1 4 2
$back.DialogResult = 'Cancel'
$go.DialogResult = 'OK'
$form.CancelButton = $back
$form.AcceptButton = $back
$form.Tag = -1

function Update-SwitchAction {
    $go.Text = if ($off.Checked) { (Get-SwitchText 'Shut down now' '立即关机') } else { (Get-SwitchText 'Restart now' '立即重启') }
    $go.Enabled = ($boot.SelectedIndex -ge 0 -and $size.SelectedIndex -ge 0 -and
                   ($restart.Checked -xor $off.Checked) -and -not $data.pending)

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
        $hint.SetToolTip($boot, $chosen.detail)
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
    $hint.Dispose()
    $form.Dispose()
}
