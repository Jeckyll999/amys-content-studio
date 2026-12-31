<#
  Content Studio – Einrichtung (Windows 10/11)

  Aufruf im Studio-Ordner:
      powershell -ExecutionPolicy Bypass -File einrichten.ps1
      powershell -ExecutionPolicy Bypass -File einrichten.ps1 -Installieren   # fehlende Programme per winget holen

  Was passiert:
    1. prüft Python (3.10–3.13), Node.js (ab 22.19) und ffmpeg – fehlen sie, mit -Installieren per winget
    2. legt .venv an und installiert die Python-Pakete (mit NVIDIA-Grafikkarte die CUDA-Fassung von PyTorch)
    3. installiert HyperFrames (npm) und schaltet dessen Telemetrie ab, lädt den Render-Browser (Chrome)
    4. übernimmt die mit HyperFrames mitgelieferten Soundeffekte in die Bibliothek
    5. installiert den Claude-Code-Skill "video-schnitt" (nach ~\.claude\skills) mit dem Pfad dieses Ordners
    6. legt .claude\launch.json an (Board-Vorschau in der Claude-App) und eine leere .env

  Mehrfach ausführen ist unschädlich: Fertiges wird übersprungen.
#>
param([switch]$Installieren, [switch]$OhneSkill)  # -OhneSkill: nur zum Testen (vorhandenen Skill nicht anfassen)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root
$env:HYPERFRAMES_NO_TELEMETRY = "1"   # keine Nutzungsdaten an HeyGen
$env:DO_NOT_TRACK = "1"
$env:PYTHONIOENCODING = "utf-8"

function Schritt($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Magenta }
function Ok($t) { Write-Host "   OK  $t" -ForegroundColor Green }
function Hinweis($t) { Write-Host "   !!  $t" -ForegroundColor Yellow }
function Update-Pfad {
    $m = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $u = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$m;$u"
}
function Installiere($id, $name) {
    if (-not $Installieren) {
        throw "$name fehlt. Entweder selbst installieren oder das Skript mit -Installieren starten (installiert per winget)."
    }
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "$name fehlt und winget ist nicht vorhanden – bitte $name selbst installieren und das Skript erneut starten."
    }
    Write-Host "   …   installiere $name (winget $id)"
    winget install --id $id -e --silent --accept-source-agreements --accept-package-agreements
    Update-Pfad
}
function Pruefe($exe, $argsList) {
    & $exe @argsList
    if ($LASTEXITCODE -ne 0) { throw "Fehlgeschlagen: $exe $($argsList -join ' ')" }
}

# ------------------------------------------------------------------ 1. Programme
Schritt "Programme prüfen"

function Finde-Python {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in "3.12", "3.11", "3.10", "3.13") {
            try {
                $exe = & py "-$v" -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
            } catch {}
        }
    }
    foreach ($c in "python", "python3") {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -notlike "*WindowsApps*") {
            $ver = & $cmd.Source -c "import sys; print('%d.%d' % sys.version_info[:2])"
            if ($ver -in @("3.10", "3.11", "3.12", "3.13")) { return $cmd.Source }
        }
    }
    return $null
}

$Py = Finde-Python
if (-not $Py) { Installiere "Python.Python.3.12" "Python 3.12"; $Py = Finde-Python }
if (-not $Py) { throw "Python wurde installiert, ist aber noch nicht sichtbar – bitte ein neues Terminal öffnen und das Skript erneut starten." }
Ok "Python: $Py"

function Node-Ok {
    $n = Get-Command node -ErrorAction SilentlyContinue
    if (-not $n) { return $false }
    $v = (& node --version).TrimStart("v").Split(".")
    return ([int]$v[0] -gt 22) -or ([int]$v[0] -eq 22 -and [int]$v[1] -ge 19)
}
if (-not (Node-Ok)) { Installiere "OpenJS.NodeJS.LTS" "Node.js (LTS)" }
if (-not (Node-Ok)) { throw "Node.js ab 22.19 wird gebraucht – bitte ein neues Terminal öffnen und das Skript erneut starten." }
Ok "Node.js: $(& node --version)"

if (-not ((Get-Command ffmpeg -ErrorAction SilentlyContinue) -and (Get-Command ffprobe -ErrorAction SilentlyContinue))) {
    Installiere "Gyan.FFmpeg" "ffmpeg"
}
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    throw "ffmpeg wurde installiert, ist aber noch nicht sichtbar – bitte ein neues Terminal öffnen und das Skript erneut starten."
}
Ok "ffmpeg: vorhanden"

$Gpu = [bool](Get-Command nvidia-smi -ErrorAction SilentlyContinue)
if ($Gpu) { Ok "NVIDIA-Grafikkarte gefunden – Rechnen auf der Grafikkarte" }
else { Hinweis "Keine NVIDIA-Grafikkarte gefunden – alles läuft auf dem Prozessor (langsamer, aber vollständig)" }

# ------------------------------------------------------------------ 2. Python-Umgebung
Schritt "Python-Umgebung (.venv) – beim ersten Mal 5–15 Minuten, je nach Internet"
$VPy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VPy)) { Pruefe $Py @("-m", "venv", ".venv") }
Pruefe $VPy @("-m", "pip", "install", "--disable-pip-version-check", "-q", "--upgrade", "pip")

$TorchIndex = if ($Gpu) { "https://download.pytorch.org/whl/cu128" } else { "https://download.pytorch.org/whl/cpu" }
$torchDa = $false
try { & $VPy -c "import torch" 2>$null; $torchDa = ($LASTEXITCODE -eq 0) } catch {}
if (-not $torchDa) {
    Write-Host "   …   PyTorch ($(if ($Gpu) { 'CUDA' } else { 'CPU' })) – großer Download"
    Pruefe $VPy @("-m", "pip", "install", "--disable-pip-version-check", "-q", "torch==2.11.0", "torchaudio==2.11.0", "--index-url", $TorchIndex)
}
Write-Host "   …   weitere Pakete"
Pruefe $VPy @("-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", "_einrichtung\requirements.txt")
if ($Gpu) {  # Grafikkarten-Fassung von onnxruntime (Transkript, Freistellen) über die CPU-Fassung legen
    Pruefe $VPy @("-m", "pip", "install", "--disable-pip-version-check", "-q", "--force-reinstall", "--no-deps", "onnxruntime-gpu==1.23.2")
}
Ok "Python-Pakete installiert"

# ------------------------------------------------------------------ 3. HyperFrames
Schritt "HyperFrames (Render) installieren"
if (-not (Test-Path (Join-Path $Root "node_modules\.bin\hyperframes.cmd"))) {
    Pruefe "npm.cmd" @("ci", "--no-audit", "--no-fund", "--loglevel=error")
}
$Hf = Join-Path $Root "node_modules\.bin\hyperframes.cmd"
& $Hf telemetry disable | Out-Null
Ok "Telemetrie von HyperFrames ausgeschaltet"
& $Hf browser ensure
if ($LASTEXITCODE -ne 0) { Hinweis "Render-Browser konnte nicht geladen werden – wird beim ersten Rendern erneut versucht" }
else { Ok "Render-Browser bereit" }

# ------------------------------------------------------------------ 4. Ordner, .env, Soundeffekte
Schritt "Ordner und Bibliothek"
foreach ($d in "raw footage", "projects", "export", "references") {
    New-Item -ItemType Directory -Force (Join-Path $Root $d) | Out-Null
}
$EnvFile = Join-Path $Root ".env"
if (-not (Test-Path $EnvFile)) {
    $txt = "# Kostenloser Schlüssel für die B-Roll-Suche: https://pixabay.com/api/docs/ (Konto anlegen, Schlüssel steht dort)`nPIXABAY_API_KEY=`n"
    [IO.File]::WriteAllText($EnvFile, $txt, (New-Object Text.UTF8Encoding $false))
    Hinweis ".env angelegt – für B-Roll-Suche dort den eigenen Pixabay-Schlüssel eintragen (kostenlos)"
}
& $VPy -m pipeline library | Select-Object -First 1 | Out-Null
Ok "Soundeffekte übernommen"
# Freistellungsmodell (U²-Net, Apache-2.0, 168 MB): im GitHub-Repo nicht enthalten – von der offiziellen
# Veröffentlichung laden, die Prüfsumme wird kontrolliert
& $VPy -c "from pipeline import cutout; cutout.ensure_model(True)"
if ($LASTEXITCODE -ne 0) { Hinweis "Freistellungsmodell konnte nicht geladen werden – Background Blur und Effekte hinter der Person fehlen, bis die Einrichtung erneut läuft" }
else { Ok "Freistellungsmodell bereit" }

# ------------------------------------------------------------------ 5. Claude-Code-Skill
Schritt "Claude-Code-Skill 'video-schnitt'"
$SkillSrc = Join-Path $Root "_einrichtung\skill\video-schnitt"
if ($OhneSkill) { Hinweis "übersprungen (-OhneSkill)" }
elseif (-not (Test-Path $SkillSrc)) { Ok "liegt schon in diesem Ordner" } else {
$SkillDst = Join-Path $HOME ".claude\skills\video-schnitt"
if (Test-Path $SkillDst) {
    $bak = "$SkillDst.sicherung-$(Get-Date -Format yyyyMMdd-HHmmss)"
    Move-Item $SkillDst $bak
    Hinweis "vorhandener Skill gesichert: $bak"
}
New-Item -ItemType Directory -Force $SkillDst | Out-Null
Copy-Item (Join-Path $SkillSrc "*") $SkillDst -Recurse -Force
Get-ChildItem $SkillDst -Recurse -Filter *.md | ForEach-Object {
    $t = [IO.File]::ReadAllText($_.FullName, [Text.Encoding]::UTF8).Replace("{{STUDIO}}", $Root)
    [IO.File]::WriteAllText($_.FullName, $t, (New-Object Text.UTF8Encoding $false))
}
Ok "Skill installiert: $SkillDst"
}

# ------------------------------------------------------------------ 6. Vorschau in der Claude-App
$Launch = Join-Path $Root ".claude\launch.json"
New-Item -ItemType Directory -Force (Split-Path $Launch) | Out-Null
$cfg = [ordered]@{
    version = "0.0.1"
    configurations = @([ordered]@{
        name = "design-board"; runtimeExecutable = $VPy
        runtimeArgs = @((Join-Path $Root "start_board.py"), "--no-browser"); port = 8765
    })
}
[IO.File]::WriteAllText($Launch, ($cfg | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding $false))
Ok "Vorschau-Eintrag 'design-board' angelegt (.claude\launch.json)"

# ------------------------------------------------------------------ 7. Kurztest
Schritt "Kurztest"
& $VPy -c "import torch, cv2, onnxruntime, fastapi; print('   Grafikkarte nutzbar:', torch.cuda.is_available())"
if ($LASTEXITCODE -ne 0) { throw "Kurztest fehlgeschlagen" }
& $VPy -m pipeline --help | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Pipeline startet nicht" }
Ok "Pipeline startet"

Write-Host ""
Write-Host "Fertig! Content Studio starten: Doppelklick auf 'Content Studio starten.cmd'" -ForegroundColor Green
if (Test-Path $SkillSrc) {
    Write-Host "Oder in Claude Code: 'Schneide mir das Video in raw footage' – der Skill video-schnitt übernimmt." -ForegroundColor Green
    Write-Host "(Ist Claude Code gerade offen, einmal neu starten, damit es den Skill sieht.)"
}
