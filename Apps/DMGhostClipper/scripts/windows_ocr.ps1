# Persistent local OCR worker. One JSON request/response per line; no downloads.
param([string]$LanguageTag = '')
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$awaitMethod = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await-WinRT($Operation, $ResultType) {
    $task = $awaitMethod.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
    $task.Wait()
    return $task.Result
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$fallback = $null
if ($LanguageTag) {
    $preferred = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($LanguageTag))
    if ($null -ne $preferred) { $engine = $preferred }
    else {
        $fallback = "Idioma $LanguageTag indisponivel; fallback local."
        $portuguese = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('pt-PT'))
        if ($null -ne $portuguese) { $engine = $portuguese }
    }
}
while ($line = [Console]::ReadLine()) {
    try {
        $request = $line | ConvertFrom-Json
        if ($request.probe) {
            $result = @{ available=($null -ne $engine); language=$engine.RecognizerLanguage.LanguageTag; version=[Environment]::OSVersion.Version.ToString() }
            if ($LanguageTag) {
                $result.available_languages = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object { $_.LanguageTag })
                $result.requested_language = $LanguageTag
                $result.fallback = $fallback
            }
        } else {
            if ($null -eq $engine) { throw 'OCR Windows indisponivel.' }
            $file = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($request.path)) ([Windows.Storage.StorageFile])
            $stream = Await-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
            try {
                $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
                $bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
                try {
                    $ocr = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
                    $regions = @()
                    foreach ($region in $request.regions) {
                        $texts = @()
                        $boxes = @()
                        foreach ($ocrLine in $ocr.Lines) {
                            $words = @($ocrLine.Words | Where-Object {
                                $cx = ($_.BoundingRect.X + $_.BoundingRect.Width/2)/$bitmap.PixelWidth
                                $cy = ($_.BoundingRect.Y + $_.BoundingRect.Height/2)/$bitmap.PixelHeight
                                $cx -ge $region.x -and $cx -le ($region.x+$region.w) -and $cy -ge $region.y -and $cy -le ($region.y+$region.h)
                            } | ForEach-Object {
                                if ($request.details) { $boxes += @{text=$_.Text; x=$_.BoundingRect.X; y=$_.BoundingRect.Y; w=$_.BoundingRect.Width; h=$_.BoundingRect.Height} }
                                $_.Text
                            })
                            if ($words.Count) { $texts += ($words -join ' ') }
                        }
                        $regionResult = @{ name=$region.name; text=($texts -join "`n") }
                        if ($request.details) { $regionResult.words = @($boxes) }
                        $regions += $regionResult
                    }
                    $result = @{ regions=$regions; language=$engine.RecognizerLanguage.LanguageTag; width=$bitmap.PixelWidth; height=$bitmap.PixelHeight }
                } finally { $bitmap.Dispose() }
            } finally { $stream.Dispose() }
        }
        [Console]::WriteLine(($result | ConvertTo-Json -Compress -Depth 8))
    } catch { [Console]::WriteLine((@{error=$_.Exception.Message} | ConvertTo-Json -Compress)) }
}

