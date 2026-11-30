param([string]$Server = 'http://127.0.0.1:5173', [string]$Session = '', [switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$ClientRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$AgentPath = Join-Path $ClientRoot 'backend/hospital-client/agent.py'
$ClientPython = @((Join-Path $ClientRoot '.client-venv/Scripts/python.exe'), (Join-Path $ClientRoot 'backend/ml-service/.venv/Scripts/python.exe')) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $ClientPython) { throw 'Create .client-venv and install backend/hospital-client/requirements.txt first. See docs/network-hospital-clients.md.' }
& $ClientPython -c 'import sys,httpx,numpy,pandas,sklearn; assert sys.version_info >= (3,12)'
if ($LASTEXITCODE -ne 0) { throw 'Install the hospital-client requirements in the selected Python environment.' }
Write-Output 'Hospital client dependencies ready'
if ($CheckOnly) { Write-Output 'Launcher checks passed. No CSV, credential or network session was opened.'; exit 0 }

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$ClientState = @{ Process = $null; OutTask = $null; ErrorTask = $null }
$form = New-Object System.Windows.Forms.Form
$form.Text = 'FedHealth hospital client'
$form.Size = New-Object System.Drawing.Size(780, 670)
$form.MinimumSize = New-Object System.Drawing.Size(780, 670)
$form.StartPosition = 'CenterScreen'
$form.BackColor = [System.Drawing.Color]::White
$form.ForeColor = [System.Drawing.Color]::FromArgb(30, 53, 61)
$form.Font = New-Object System.Drawing.Font('Segoe UI', 10)
$form.AutoScroll = $true
function Add-Label([string]$Text, [int]$Y) {
    $label = New-Object System.Windows.Forms.Label
    $label.Text = $Text; $label.Location = New-Object System.Drawing.Point(24, $Y)
    $label.Size = New-Object System.Drawing.Size(710, 24); $form.Controls.Add($label)
}
function Add-Text([int]$Y) {
    $box = New-Object System.Windows.Forms.TextBox
    $box.Location = New-Object System.Drawing.Point(24, $Y)
    $box.Size = New-Object System.Drawing.Size(710, 28); $form.Controls.Add($box)
    return $box
}
Add-Label 'Connect this hospital' 20
Add-Label 'Choose its local CSV. Only model updates and aggregate counts leave this machine.' 48
Add-Label 'Coordinator address' 86
$serverBox = Add-Text 112; $serverBox.Text = $Server
Add-Label 'Session ID (from Hospital federation)' 150
$sessionBox = Add-Text 176; $sessionBox.Text = $Session
Add-Label 'Local hospital CSV' 214
$csvBox = Add-Text 240; $csvBox.Width = 590; $csvBox.ReadOnly = $true
$browse = New-Object System.Windows.Forms.Button
$browse.Text = 'Browse...'; $browse.Location = New-Object System.Drawing.Point(628, 237)
$browse.Size = New-Object System.Drawing.Size(106, 32); $form.Controls.Add($browse)
$browse.Add_Click({
    $picker = New-Object System.Windows.Forms.OpenFileDialog
    $picker.Filter = 'CSV files (*.csv)|*.csv'; $picker.CheckFileExists = $true
    $picker.Title = 'Choose only this hospital''s labeled dataset'
    if ($picker.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { $csvBox.Text = $picker.FileName }
    $picker.Dispose()
})
Add-Label 'This hospital''s session key (kept in memory, never saved in a file)' 280
$keyBox = Add-Text 306; $keyBox.UseSystemPasswordChar = $true
$connect = New-Object System.Windows.Forms.Button
$connect.Text = 'Connect & train'; $connect.Location = New-Object System.Drawing.Point(24, 352)
$connect.Size = New-Object System.Drawing.Size(160, 38); $form.Controls.Add($connect)
$stop = New-Object System.Windows.Forms.Button
$stop.Text = 'Stop this client'; $stop.Location = New-Object System.Drawing.Point(200, 352)
$stop.Size = New-Object System.Drawing.Size(150, 38); $stop.Enabled = $false; $form.Controls.Add($stop)
$log = Add-Text 410; $log.Multiline = $true; $log.ReadOnly = $true; $log.ScrollBars = 'Vertical'
$log.Height = 170; $log.Font = New-Object System.Drawing.Font('Consolas', 9)
$log.Anchor = 'Top, Bottom, Left, Right'
Add-Label 'Stopping leaves the coordinator waiting. Cancel the session in the app if needed.' 590
function Add-ClientLog([string]$Text) {
    $safe = [regex]::Replace($Text, 'fhc_[a-f0-9]{64}', '[redacted]')
    if ($log.Text.Length -gt 24000) { $log.Text = $log.Text.Substring($log.Text.Length - 12000) }
    $log.AppendText($safe + [Environment]::NewLine)
}
function Stop-OwnedClient {
    if ($ClientState.Process -and -not $ClientState.Process.HasExited) {
        # This exact process was created by this form. Never stop unrelated Python jobs.
        Start-Process -FilePath 'taskkill.exe' -ArgumentList @('/PID', [string]$ClientState.Process.Id, '/T', '/F') -WindowStyle Hidden -Wait | Out-Null
        Add-ClientLog 'Client stopped. Accepted updates remain with the coordinator.'
    }
}
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 250
$timer.Add_Tick({
    if (-not $ClientState.Process) { return }
    foreach ($stream in @(@('OutTask', 'StandardOutput'), @('ErrorTask', 'StandardError'))) {
        $taskName, $readerName = $stream
        for ($lineNumber = 0; $lineNumber -lt 30 -and $ClientState[$taskName] -and $ClientState[$taskName].IsCompleted; $lineNumber++) {
            try { $line = $ClientState[$taskName].GetAwaiter().GetResult() } catch { $line = $null }
            if ($null -eq $line) { $ClientState[$taskName] = $null; break }
            Add-ClientLog $line
            $ClientState[$taskName] = $ClientState.Process.$readerName.ReadLineAsync()
        }
    }
    if ($ClientState.Process.HasExited -and -not $ClientState.OutTask -and -not $ClientState.ErrorTask) {
        Add-ClientLog ('Client finished (exit code ' + $ClientState.Process.ExitCode + ').')
        $ClientState.Process.Dispose(); $ClientState.Process = $null
        $connect.Enabled = $true; $stop.Enabled = $false; $browse.Enabled = $true
        $serverBox.Enabled = $true; $sessionBox.Enabled = $true; $keyBox.Enabled = $true
        $timer.Stop()
    }
})
$connect.Add_Click({
    try {
        $origin = $serverBox.Text.Trim().TrimEnd('/')
        $uri = [Uri]$origin
        if (-not $uri.IsAbsoluteUri -or ($uri.Scheme -ne 'https' -and -not ($uri.Scheme -eq 'http' -and $uri.IsLoopback)) -or $uri.UserInfo -or $uri.Query -or $uri.Fragment -or $uri.AbsolutePath -ne '/' -or $origin.Contains('"')) { throw 'Use an HTTPS origin, or HTTP on localhost. Do not include a path or credentials.' }
        $sessionId = [guid]::Empty
        if (-not [guid]::TryParse($sessionBox.Text.Trim(), [ref]$sessionId)) { throw 'Enter the session ID from Hospital federation.' }
        $csvPath = $csvBox.Text
        if (-not (Test-Path -LiteralPath $csvPath -PathType Leaf) -or [IO.Path]::GetExtension($csvPath) -ne '.csv' -or $csvPath.Contains('"')) { throw 'Choose a local CSV file using Browse.' }
        if ((Get-Item -LiteralPath $csvPath).Length -gt 50MB) { throw 'Use a CSV smaller than 50 MB.' }
        if ($keyBox.Text -notmatch '^fhc_[a-f0-9]{64}$') { throw 'Enter this hospital''s complete session key.' }
        $info = New-Object System.Diagnostics.ProcessStartInfo
        $info.FileName = $ClientPython
        $info.Arguments = ('"{0}" --server "{1}" --session "{2}" --csv "{3}"' -f $AgentPath, $origin, $sessionId, $csvPath)
        $info.WorkingDirectory = $ClientRoot; $info.UseShellExecute = $false; $info.CreateNoWindow = $true
        $info.RedirectStandardOutput = $true; $info.RedirectStandardError = $true
        $info.EnvironmentVariables.Clear()
        foreach ($name in @('SystemRoot','WINDIR','TEMP','TMP','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA','APPDATA')) {
            $value = [Environment]::GetEnvironmentVariable($name)
            if ($null -ne $value) { $info.EnvironmentVariables[$name] = $value }
        }
        $info.EnvironmentVariables['PYTHONUNBUFFERED'] = '1'
        $info.EnvironmentVariables['OMP_NUM_THREADS'] = '1'
        $info.EnvironmentVariables['OPENBLAS_NUM_THREADS'] = '1'
        $info.EnvironmentVariables['FEDHEALTH_CLIENT_KEY'] = $keyBox.Text
        $ClientState.Process = [Diagnostics.Process]::Start($info)
        $info.EnvironmentVariables.Remove('FEDHEALTH_CLIENT_KEY'); $keyBox.Clear()
        $ClientState.OutTask = $ClientState.Process.StandardOutput.ReadLineAsync()
        $ClientState.ErrorTask = $ClientState.Process.StandardError.ReadLineAsync()
        $connect.Enabled = $false; $stop.Enabled = $true; $browse.Enabled = $false
        $serverBox.Enabled = $false; $sessionBox.Enabled = $false; $keyBox.Enabled = $false
        Add-ClientLog 'Client started. Connecting with a hospital-scoped credential. CSV stays local.'
        $timer.Start()
    } catch { [Windows.Forms.MessageBox]::Show($_.Exception.Message, 'Cannot start this client') | Out-Null }
})
$stop.Add_Click({ Stop-OwnedClient })
$form.Add_FormClosing({ param($sender, $event)
    if ($ClientState.Process -and -not $ClientState.Process.HasExited) {
        $answer = [Windows.Forms.MessageBox]::Show('Stop this hospital client and close? The coordinator session will remain open.', 'Client is running', 'YesNo')
        if ($answer -ne 'Yes') { $event.Cancel = $true; return }
        Stop-OwnedClient
    }
    $keyBox.Clear(); $timer.Stop()
})
try { [void]$form.ShowDialog() } finally { Stop-OwnedClient; $timer.Dispose(); $form.Dispose() }
