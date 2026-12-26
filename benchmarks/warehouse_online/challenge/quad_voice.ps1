$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$tts = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $tts.Rate = 6
    $tts.SelectVoice("Microsoft Zira Desktop")
    $tts.SetOutputToNull()
    [Console]::WriteLine("ready")
    while ($null -ne ($line = [Console]::ReadLine())) {
        $request = ConvertFrom-Json -InputObject $line
        # Slow only the second-letter A pattern. Restore the normal rate on every other request.
        $tts.Rate = if ($request.text -cmatch '^(?:[A-Z]|zed) A (?:zero [0-9]|[0-9]{2})[.]$') { 3 } else { 6 }
        $tts.SetOutputToWaveFile($request.path)
        $tts.Speak($request.text)
        $tts.SetOutputToNull()
        [Console]::WriteLine("done")
    }
} finally {
    $tts.Dispose()
}
