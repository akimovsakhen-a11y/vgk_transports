# Local OCR installer for EMCO Transport. Requires Windows and internet for setup.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$ProgressPreference = 'SilentlyContinue'
function Find-Tesseract {
    $cmd = Get-Command tesseract.exe -ErrorAction SilentlyContinue
    $paths = @($env:TESSERACT_CMD)
    if ($cmd) { $paths += $cmd.Source }
    foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA)) {
        if ($base) {
            $paths += (Join-Path $base 'Tesseract-OCR\tesseract.exe')
            $paths += (Join-Path $base 'Programs\Tesseract-OCR\tesseract.exe')
        }
    }
    foreach ($registry in @('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*')) {
        Get-ItemProperty $registry -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like '*Tesseract*' -and $_.InstallLocation } | ForEach-Object {
            $paths += (Join-Path $_.InstallLocation 'tesseract.exe')
        }
    }
    foreach ($p in $paths) {
        if ($p -and (Test-Path -LiteralPath $p -PathType Leaf)) { return (Resolve-Path -LiteralPath $p).Path }
    }
    return $null
}
try {
    if (-not (Test-Path -LiteralPath 'document_ocr.py')) { throw 'Extract the installer into the EMCO Transport folder first.' }
    $tesseract = Find-Tesseract
    if (-not $tesseract) {
        Write-Host "[1/4] Installing Tesseract OCR with Windows Package Manager..."
        if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
            throw 'Windows Package Manager (winget) is unavailable. Install Tesseract from https://github.com/UB-Mannheim/tesseract/wiki, then run this installer again.'
        }
        & winget.exe install --id UB-Mannheim.TesseractOCR --exact --source winget --accept-package-agreements --accept-source-agreements
        $result = $LASTEXITCODE
        $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
        $tesseract = Find-Tesseract
        if (-not $tesseract) { throw "Tesseract was not found after winget (exit $result). Complete the installation and run again." }
    } else { Write-Host "[1/4] Tesseract found: $tesseract" }

    & $tesseract --version
    if ($LASTEXITCODE -ne 0) { throw 'Tesseract executable failed.' }

    Write-Host '[2/4] Downloading official Russian and English language models...'
    $langDir = Join-Path $PSScriptRoot 'ocr-tessdata'
    New-Item -ItemType Directory -Force -Path $langDir | Out-Null
    # Signed release tag, compatible with Tesseract 4/5. HTTPS only.
    foreach ($lang in @('rus','eng')) {
        $target = Join-Path $langDir "$lang.traineddata"
        $partial = "$target.download"
        if (-not (Test-Path -LiteralPath $target) -or (Get-Item -LiteralPath $target).Length -lt 100000) {
            try {
                Invoke-WebRequest -UseBasicParsing -Uri "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/$lang.traineddata" -OutFile $partial -TimeoutSec 120
                if ((Get-Item -LiteralPath $partial).Length -lt 100000) { throw "Invalid language model: $lang" }
                Move-Item -Force -LiteralPath $partial -Destination $target
            } finally { Remove-Item -LiteralPath $partial -ErrorAction SilentlyContinue }
        }
    }
    $langs = & $tesseract --list-langs --tessdata-dir $langDir
    $langs | Write-Host
    if ($LASTEXITCODE -ne 0 -or 'rus' -notin $langs -or 'eng' -notin $langs) { throw 'Russian or English OCR models were not detected.' }

    Write-Host '[3/4] Installing optional PDF support for the same Python as start.bat...'
    $pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pyLauncher) { $python = $pyLauncher.Source }
    else {
        $pythonCmd = Get-Command python.exe -ErrorAction SilentlyContinue
        if (-not $pythonCmd) { throw 'Python is unavailable. Install Python and run again.' }
        $python = $pythonCmd.Source
    }
    & $python -m pip install PyMuPDF
    if ($LASTEXITCODE -ne 0) { throw 'PyMuPDF installation failed.' }

    Write-Host '[4/4] Verifying OCR integration...'
    # UTF-8 without BOM, so Python 3.8+ can read it on Windows.
    $config = @{ tesseract_cmd = $tesseract } | ConvertTo-Json
    $cfg = Join-Path $PSScriptRoot 'ocr.local.json'
    [IO.File]::WriteAllText($cfg, $config, (New-Object System.Text.UTF8Encoding($false)))
    & $python -c "from document_ocr import capabilities; c=capabilities(); print(c); assert c['pdf'] and c['ocr'] and {'rus','eng'}.issubset(c['languages']), 'OCR verification failed'"
    if ($LASTEXITCODE -ne 0) { throw 'EMCO OCR verification failed. See the messages above.' }
    & $python -c "import fitz; from document_ocr import recognize; d=fitz.open(); p=d.new_page(width=600,height=250); p.insert_text((35,60),'Waybill 1234',fontsize=28); image=p.get_pixmap(matrix=fitz.Matrix(2,2)).tobytes('png'); r=recognize(image); assert r['text'].strip(), 'OCR smoke test returned empty text'; print('OCR image smoke test: OK')"
    if ($LASTEXITCODE -ne 0) { throw 'OCR image smoke test failed. Check the language models.' }
    Write-Host 'SUCCESS: Local Tesseract, Russian (rus), English (eng), and PDF support are enabled.' -ForegroundColor Green
    Write-Host 'Restart EMCO Transport with start.bat. Open the document recognition page.'
    exit 0
} catch {
    Write-Host ("INSTALLATION FAILED: " + $_.Exception.Message) -ForegroundColor Red
    Write-Host 'Your request records and documents have not been changed. Fix the issue and run again.'
    exit 1
}
