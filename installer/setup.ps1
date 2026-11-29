<#
DubThai: check this PC and install whatever is missing (a window in Thai with a checklist).

  setup.ps1                 -> the window (used by the installer, the Start menu "Repair" item and setup.bat)
  setup.ps1 -Step <name>    -> one step, no window (the window runs each step like this; output -> logs\install.log)
  setup.ps1 -Console        -> every step in this console window (for developers)

Steps: python, vcredist, webview, chrome, gpu, venv, f5, models, shortcut.
Each step exits 0 = done / already there, 2 = skipped (not needed on this PC), 1 = failed.
Nothing here deletes or changes anything outside the DubThai folder, except installing the missing programs.
#>
param([string]$Step = "", [switch]$Console, [switch]$NoModels, [string]$AppDir = "", [string]$Preview = "")

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # Invoke-WebRequest is 10x slower with the progress bar
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
if (-not $AppDir) { $AppDir = Split-Path -Parent $PSScriptRoot }
$State = Join-Path $AppDir ".install"
$Logs = Join-Path $AppDir "logs"
New-Item -ItemType Directory -Force $State, $Logs | Out-Null
$LogFile = Join-Path $Logs "install.log"
$PyVersion = "3.12.8"
$TorchIndexGpu = "https://download.pytorch.org/whl/cu124"
$TorchIndexCpu = "https://download.pytorch.org/whl/cpu"

function Say($text) { Write-Output ("[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $text) }

function Get-File($url, $name) {
    $dest = Join-Path $env:TEMP $name
    Say "ดาวน์โหลด $url"
    Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
    return $dest
}

function Find-Python {
    $saved = Join-Path $State "python.txt"
    if (Test-Path $saved) {
        $p = (Get-Content $saved -Raw).Trim()
        if ($p -and (Test-Path $p)) { return $p }
    }
    $cands = @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:ProgramFiles\Python312\python.exe"
    )
    foreach ($c in $cands) { if (Test-Path $c) { return $c } }
    try {  # the "py" launcher knows every installed Python
        $p = & py -3.12 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $p -and (Test-Path $p.Trim())) { return $p.Trim() }
    } catch {}
    try {
        $p = & python -c "import sys; print(sys.executable) if sys.version_info[:2] == (3, 12) else None" 2>$null
        if ($LASTEXITCODE -eq 0 -and $p -and (Test-Path $p.Trim())) { return $p.Trim() }
    } catch {}
    return $null
}

function Has-Nvidia {
    try { & nvidia-smi -L 2>$null | Out-Null; return $LASTEXITCODE -eq 0 } catch { return $false }
}

function Run($exe, [string[]]$argv) {
    Say ("> " + (Split-Path -Leaf $exe) + " " + ($argv -join " "))
    $ErrorActionPreference = "Continue"  # pip prints warnings on stderr: not an error
    & $exe @argv 2>&1 | ForEach-Object { "$_" }
    if ($LASTEXITCODE -ne 0) { throw "คำสั่งล้มเหลว (code $LASTEXITCODE)" }
}

# ---------------------------------------------------------------- steps
$Steps = [ordered]@{
    python   = "Python 3.12 (ภาษาที่โปรแกรมใช้)"
    vcredist = "Microsoft Visual C++ Runtime"
    webview  = "Microsoft Edge WebView2 (หน้าต่างโปรแกรม)"
    chrome   = "Google Chrome"
    gpu      = "การ์ดจอ NVIDIA (ตรวจอย่างเดียว)"
    venv     = "ส่วนหลักของโปรแกรม: PyTorch, ตัวแปล, ตัวฟังเสียง (~5 GB)"
    f5       = "เสียงคนจริงและตัวลบเสียงพูด (~4 GB)"
    models   = "โมเดล AI: แปลภาษา ฟังเสียง สร้างเสียง (~15 GB)"
    shortcut = "ไอคอน DubThai บนเดสก์ท็อปและเมนูเริ่ม"
}

function Step-python {
    $p = Find-Python
    if ($p) { Say "มี Python แล้ว: $p"; Set-Content (Join-Path $State "python.txt") $p; return 0 }
    $exe = Get-File "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-amd64.exe" "python-$PyVersion.exe"
    Say "ติดตั้ง Python $PyVersion (เฉพาะผู้ใช้นี้)"
    $proc = Start-Process $exe -ArgumentList "/quiet InstallAllUsers=0 PrependPath=0 Include_test=0 Include_launcher=0 Shortcuts=0" -Wait -PassThru
    if ($proc.ExitCode -ne 0) { throw "ติดตั้ง Python ไม่สำเร็จ (code $($proc.ExitCode))" }
    $p = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
    if (-not (Test-Path $p)) { throw "ไม่พบ Python หลังติดตั้ง" }
    Set-Content (Join-Path $State "python.txt") $p
    return 0
}

function Step-vcredist {
    $k = "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"
    $ok = (Test-Path $k) -and ((Get-ItemProperty $k -ErrorAction SilentlyContinue).Installed -eq 1)
    if ($ok) { Say "มี Visual C++ Runtime แล้ว"; return 0 }
    $exe = Get-File "https://aka.ms/vs/17/release/vc_redist.x64.exe" "vc_redist.x64.exe"
    Say "ติดตั้ง Visual C++ Runtime (Windows จะถามสิทธิ์ผู้ดูแล กด Yes)"
    $proc = Start-Process $exe -ArgumentList "/install /quiet /norestart" -Verb RunAs -Wait -PassThru
    if ($proc.ExitCode -notin 0, 1638, 3010) { throw "ติดตั้งไม่สำเร็จ (code $($proc.ExitCode))" }
    return 0
}

function Step-webview {
    $id = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    foreach ($k in "HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\$id", "HKCU:\Software\Microsoft\EdgeUpdate\Clients\$id") {
        $pv = (Get-ItemProperty $k -ErrorAction SilentlyContinue).pv
        if ($pv -and $pv -ne "0.0.0.0") { Say "มี WebView2 แล้ว ($pv)"; return 0 }
    }
    $exe = Get-File "https://go.microsoft.com/fwlink/p/?LinkId=2124703" "MicrosoftEdgeWebview2Setup.exe"
    $proc = Start-Process $exe -ArgumentList "/silent /install" -Wait -PassThru
    if ($proc.ExitCode -ne 0) { throw "ติดตั้ง WebView2 ไม่สำเร็จ (code $($proc.ExitCode))" }
    return 0
}

function Step-chrome {
    $paths = "$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
             "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
    foreach ($p in $paths) { if (Test-Path $p) { Say "มี Chrome แล้ว: $p"; return 0 } }
    $exe = Get-File "https://dl.google.com/chrome/install/latest/chrome_installer.exe" "chrome_installer.exe"
    Say "ติดตั้ง Google Chrome"
    $proc = Start-Process $exe -ArgumentList "/silent /install" -Wait -PassThru
    if ($proc.ExitCode -ne 0) { throw "ติดตั้ง Chrome ไม่สำเร็จ (code $($proc.ExitCode))" }
    return 0
}

function Step-gpu {
    if (Has-Nvidia) { & nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader; return 0 }
    Say "ไม่พบการ์ดจอ NVIDIA: โปรแกรมยังใช้ได้ แต่จะใช้เสียง Microsoft และโหมดเร็ว (ช้ากว่าและเสียงไม่เป็นธรรมชาติเท่า)"
    return 2
}

function Step-venv {
    $py = Find-Python
    if (-not $py) { throw "ยังไม่มี Python" }
    $venv = Join-Path $AppDir ".venv"
    $vpy = Join-Path $venv "Scripts\python.exe"
    if (-not (Test-Path $vpy)) { Run $py @("-m", "venv", $venv) }
    Run $vpy @("-m", "pip", "install", "--upgrade", "pip", "--disable-pip-version-check")
    $index = if (Has-Nvidia) { $TorchIndexGpu } else { $TorchIndexCpu }
    Run $vpy @("-m", "pip", "install", "torch==2.6.0", "torchvision==0.21.0", "--index-url", $index, "--disable-pip-version-check")
    Run $vpy @("-m", "pip", "install", "-r", (Join-Path $AppDir "requirements.txt"), "--disable-pip-version-check")
    return 0
}

function Step-f5 {
    if (-not (Has-Nvidia)) { Say "ข้าม: เสียงคนจริงต้องใช้การ์ดจอ NVIDIA"; return 2 }
    $py = Find-Python
    $venv = Join-Path $AppDir ".venv_f5"
    $vpy = Join-Path $venv "Scripts\python.exe"
    if (-not (Test-Path $vpy)) { Run $py @("-m", "venv", $venv) }
    Run $vpy @("-m", "pip", "install", "--upgrade", "pip", "--disable-pip-version-check")
    Run $vpy @("-m", "pip", "install", "torch==2.6.0", "torchaudio==2.6.0", "--index-url", $TorchIndexGpu, "--disable-pip-version-check")
    Run $vpy @("-m", "pip", "install", "f5-tts-th==1.0.9", "soundfile", "--disable-pip-version-check")
    return 0
}

function Step-models {
    $vpy = Join-Path $AppDir ".venv\Scripts\python.exe"
    Push-Location $AppDir
    try {
        $env:PYTHONIOENCODING = "utf-8"
        Run $vpy @("-m", "dubthai.prefetch")
        $f5 = Join-Path $AppDir ".venv_f5\Scripts\python.exe"
        if (Test-Path $f5) {  # voice model + voice remover weights (downloaded once, then offline)
            Say "ดาวน์โหลดเสียงคนจริง (F5) และตัวลบเสียงพูด"
            Run $f5 @("-c", "from f5_tts_th.tts import TTS; TTS(model='v1'); from torchaudio.pipelines import HDEMUCS_HIGH_MUSDB_PLUS as B; B.get_model(); print('ok')")
        }
    } finally { Pop-Location }
    return 0
}

function Step-shortcut {
    if (Test-Path (Join-Path $AppDir "unins000.exe")) { Say "ไอคอนสร้างโดยตัวติดตั้งแล้ว"; return 0 }  # (removed by its uninstaller)
    $ws = New-Object -ComObject WScript.Shell
    $icon = Join-Path $AppDir "assets\DubThai.ico"
    $start = [Environment]::GetFolderPath("Programs")
    foreach ($dir in [Environment]::GetFolderPath("Desktop"), $start) {
        $lnk = $ws.CreateShortcut((Join-Path $dir "DubThai.lnk"))
        $lnk.TargetPath = "$env:WINDIR\System32\wscript.exe"
        $lnk.Arguments = '"' + (Join-Path $AppDir "DubThai.vbs") + '"'
        $lnk.WorkingDirectory = $AppDir
        $lnk.IconLocation = "$icon,0"
        $lnk.Description = "DubThai - พากย์ไทยอัตโนมัติ"
        $lnk.Save()
    }
    Say "สร้างไอคอนแล้ว"
    return 0
}

# ---------------------------------------------------------------- one step (child process of the window)
if ($Step) {
    try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}  # read Python's Thai output correctly
    $env:PYTHONIOENCODING = "utf-8"; $env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"; $env:PYTHONWARNINGS = "ignore"
    # every line goes to the screen (console mode) and to logs\install.log (the window shows its end)
    $script:rc = 0
    function Out-Line($line) { Add-Content -Path $LogFile -Value $line -Encoding UTF8; Write-Host $line }
    try {
        & "Step-$Step" | ForEach-Object { if ($_ -is [int]) { $script:rc = $_ } else { Out-Line "$_" } }
    } catch {
        Out-Line ("ผิดพลาด: " + $_.Exception.Message)
        exit 1
    }
    exit $script:rc
}

$order = @($Steps.Keys)
if ($NoModels) { $order = $order | Where-Object { $_ -ne "models" } }

# ---------------------------------------------------------------- console mode (developers / setup.bat)
if ($Console) {
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    foreach ($s in $order) {
        Write-Host ("== " + $Steps[$s]) -ForegroundColor Cyan
        $p = Start-Process powershell -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Step $s -AppDir `"$AppDir`"" -NoNewWindow -Wait -PassThru
        if ($p.ExitCode -eq 1) { Write-Host "ไม่สำเร็จ ดู logs\install.log" -ForegroundColor Red; exit 1 }
    }
    Write-Host "ติดตั้งเสร็จแล้ว เปิด DubThai จากไอคอนบนเดสก์ท็อป" -ForegroundColor Green
    exit 0
}

# ---------------------------------------------------------------- the window
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$font = New-Object Drawing.Font("Leelawadee UI", 10)
$bold = New-Object Drawing.Font("Leelawadee UI", 13, [Drawing.FontStyle]::Bold)
$bg = [Drawing.Color]::FromArgb(16, 19, 28); $fg = [Drawing.Color]::FromArgb(238, 240, 246)
$muted = [Drawing.Color]::FromArgb(141, 147, 165)

$form = New-Object Windows.Forms.Form
$form.Text = "ติดตั้ง DubThai"; $form.Size = New-Object Drawing.Size(760, 640); $form.StartPosition = "CenterScreen"
$form.BackColor = $bg; $form.ForeColor = $fg; $form.Font = $font; $form.FormBorderStyle = "FixedSingle"; $form.MaximizeBox = $false
$ico = Join-Path $AppDir "assets\DubThai.ico"
if (Test-Path $ico) { $form.Icon = New-Object Drawing.Icon($ico) }

$title = New-Object Windows.Forms.Label
$title.Text = "เตรียมเครื่องให้พร้อมใช้ DubThai"; $title.Font = $bold; $title.AutoSize = $true; $title.Location = "24,18"
$form.Controls.Add($title)
$sub = New-Object Windows.Forms.Label
$sub.Text = "ตรวจว่าเครื่องนี้ขาดอะไร แล้วติดตั้งให้ทีละอย่าง ใช้เวลาประมาณ 20-60 นาที (ขึ้นกับความเร็วเน็ต) ปิดหน้าต่างนี้แล้วกลับมาทำต่อได้"
$sub.ForeColor = $muted; $sub.Location = "24,52"; $sub.Size = New-Object Drawing.Size(700, 40)
$form.Controls.Add($sub)

$list = New-Object Windows.Forms.ListView
$list.View = "Details"; $list.FullRowSelect = $true; $list.HeaderStyle = "None"; $list.Location = "24,96"
$list.Size = New-Object Drawing.Size(696, 250); $list.BackColor = [Drawing.Color]::FromArgb(24, 28, 40); $list.ForeColor = $fg
$list.BorderStyle = "None"
[void]$list.Columns.Add("", 40); [void]$list.Columns.Add("", 470); [void]$list.Columns.Add("", 180)
$rows = @{}
foreach ($s in $order) {
    $it = New-Object Windows.Forms.ListViewItem("•")
    [void]$it.SubItems.Add($Steps[$s]); [void]$it.SubItems.Add("รอ")
    [void]$list.Items.Add($it); $rows[$s] = $it
}
$form.Controls.Add($list)

$models = New-Object Windows.Forms.CheckBox
$models.Text = "ดาวน์โหลดโมเดล AI ตอนนี้เลย (~15 GB) ถ้าไม่เลือก จะโหลดตอนเปิดโปรแกรมครั้งแรก"
$models.Checked = -not $NoModels; $models.Location = "24,354"; $models.Size = New-Object Drawing.Size(700, 26); $models.ForeColor = $fg
$form.Controls.Add($models)

$bar = New-Object Windows.Forms.ProgressBar
$bar.Location = "24,386"; $bar.Size = New-Object Drawing.Size(696, 10); $bar.Maximum = $order.Count
$form.Controls.Add($bar)

$log = New-Object Windows.Forms.TextBox
$log.Multiline = $true; $log.ReadOnly = $true; $log.ScrollBars = "Vertical"; $log.Location = "24,404"
$log.Size = New-Object Drawing.Size(696, 130); $log.BackColor = [Drawing.Color]::FromArgb(10, 12, 18); $log.ForeColor = $muted
$log.Font = New-Object Drawing.Font("Consolas", 9); $log.BorderStyle = "None"
$form.Controls.Add($log)

$btn = New-Object Windows.Forms.Button
$btn.Text = "เริ่มติดตั้ง"; $btn.Location = "560,546"; $btn.Size = New-Object Drawing.Size(160, 40)
$btn.BackColor = [Drawing.Color]::FromArgb(79, 125, 255); $btn.ForeColor = [Drawing.Color]::White; $btn.FlatStyle = "Flat"
$btn.FlatAppearance.BorderSize = 0
$form.Controls.Add($btn)
$status = New-Object Windows.Forms.Label
$status.Location = "24,556"; $status.Size = New-Object Drawing.Size(520, 30); $status.ForeColor = $muted
$form.Controls.Add($status)

$script:queue = @(); $script:proc = $null; $script:cur = $null; $script:logPos = 0; $script:failed = $false; $script:done = $false
$timer = New-Object Windows.Forms.Timer
$timer.Interval = 400

function Show-LogTail {
    if (-not (Test-Path $LogFile)) { return }
    $fs = [IO.File]::Open($LogFile, "Open", "Read", "ReadWrite")
    try {
        if ($fs.Length -gt $script:logPos) {
            $fs.Seek($script:logPos, "Begin") | Out-Null
            $buf = New-Object byte[] ($fs.Length - $script:logPos)
            [void]$fs.Read($buf, 0, $buf.Length)
            $script:logPos = $fs.Length
            $text = [Text.Encoding]::UTF8.GetString($buf) -replace "`r?`n", "`r`n"
            $log.AppendText($text)
        }
    } finally { $fs.Close() }
}

function Start-Next {
    if ($script:queue.Count -eq 0) {
        $timer.Stop(); $script:done = $true
        if ($script:failed) {
            $status.Text = "บางอย่างติดตั้งไม่สำเร็จ ดูรายละเอียดด้านบน แล้วกด 'ลองอีกครั้ง'"
            $btn.Text = "ลองอีกครั้ง"; $btn.Enabled = $true
        } else {
            $status.Text = "พร้อมใช้งานแล้ว!"
            $btn.Text = "เปิด DubThai"; $btn.Enabled = $true
        }
        return
    }
    $script:cur, $script:queue = $script:queue[0], @($script:queue | Select-Object -Skip 1)
    $rows[$script:cur].SubItems[2].Text = "กำลังติดตั้ง..."
    $rows[$script:cur].Text = "…"
    $status.Text = $Steps[$script:cur]
    $script:proc = Start-Process powershell -WindowStyle Hidden -PassThru -ArgumentList `
        "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Step $($script:cur) -AppDir `"$AppDir`""
}

$timer.Add_Tick({
    Show-LogTail
    if ($script:proc -and $script:proc.HasExited) {
        $code = $script:proc.ExitCode; $row = $rows[$script:cur]
        if ($code -eq 0) { $row.Text = "✓"; $row.SubItems[2].Text = "พร้อม"; $row.ForeColor = [Drawing.Color]::FromArgb(52, 211, 153) }
        elseif ($code -eq 2) { $row.Text = "–"; $row.SubItems[2].Text = "ข้าม (ไม่จำเป็น)"; $row.ForeColor = $muted }
        else { $row.Text = "✗"; $row.SubItems[2].Text = "ไม่สำเร็จ"; $row.ForeColor = [Drawing.Color]::FromArgb(248, 113, 113); $script:failed = $true }
        $bar.Value = [Math]::Min($bar.Maximum, $bar.Value + 1)
        $script:proc = $null
        # without Python nothing after it can work
        if ($code -eq 1 -and $script:cur -in "python", "venv") { $script:queue = @() }
        Start-Next
    }
})

$btn.Add_Click({
    if ($script:done -and -not $script:failed) {
        Start-Process "$env:WINDIR\System32\wscript.exe" -ArgumentList ('"' + (Join-Path $AppDir "DubThai.vbs") + '"')
        $form.Close(); return
    }
    $btn.Enabled = $false; $models.Enabled = $false; $script:failed = $false; $script:done = $false; $bar.Value = 0
    $script:queue = @($order | Where-Object { $_ -ne "models" -or $models.Checked })
    $bar.Maximum = $script:queue.Count
    foreach ($s in $order) { $rows[$s].Text = "•"; $rows[$s].SubItems[2].Text = "รอ"; $rows[$s].ForeColor = $fg }
    if (-not $models.Checked) { $rows["models"].SubItems[2].Text = "โหลดทีหลัง" }
    Add-Content $LogFile ("`r`n===== เริ่มติดตั้ง " + (Get-Date) + " =====") -Encoding UTF8
    $script:logPos = 0; $log.Clear()
    if (Test-Path $LogFile) { $script:logPos = (Get-Item $LogFile).Length }
    $timer.Start(); Start-Next
})
$form.Add_FormClosing({
    if ($script:proc -and -not $script:proc.HasExited) {
        $r = [Windows.Forms.MessageBox]::Show("กำลังติดตั้งอยู่ ปิดตอนนี้แล้วกลับมาทำต่อทีหลังได้ ต้องการปิดไหม", "DubThai", "YesNo", "Question")
        if ($r -ne "Yes") { $_.Cancel = $true; return }
        try { & taskkill /PID $script:proc.Id /T /F | Out-Null } catch {}
    }
})
if ($Preview) {  # picture of the window for the README (no window on screen)
    $rows["python"].Text = "✓"; $rows["python"].SubItems[2].Text = "พร้อม"; $rows["python"].ForeColor = [Drawing.Color]::FromArgb(52, 211, 153)
    $rows["vcredist"].Text = "✓"; $rows["vcredist"].SubItems[2].Text = "พร้อม"; $rows["vcredist"].ForeColor = [Drawing.Color]::FromArgb(52, 211, 153)
    $rows["venv"].Text = "…"; $rows["venv"].SubItems[2].Text = "กำลังติดตั้ง..."
    $bar.Value = 2; $status.Text = $Steps["venv"]
    $log.Text = "[10:53:31] > python.exe -m pip install -r requirements.txt`r`nInstalling collected packages: torch, transformers, faster-whisper ..."
    $form.StartPosition = "Manual"; $form.Location = New-Object Drawing.Point(-32000, -32000); $form.ShowInTaskbar = $false
    $form.Show(); [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 300; [Windows.Forms.Application]::DoEvents()
    $bmp = New-Object Drawing.Bitmap($form.Width, $form.Height)
    $form.DrawToBitmap($bmp, (New-Object Drawing.Rectangle(0, 0, $form.Width, $form.Height)))
    $bmp.Save($Preview, [Drawing.Imaging.ImageFormat]::Png)
    $form.Close()
    exit 0
}
[void]$form.ShowDialog()
