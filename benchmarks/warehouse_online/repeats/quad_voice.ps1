$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$tts = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $tts.Rate = 6
    $tts.SelectVoice("Microsoft David Desktop")
    $tts.SetOutputToNull()
    [Console]::WriteLine("ready")
    while ($null -ne ($line = [Console]::ReadLine())) {
        $request = ConvertFrom-Json -InputObject $line
        $tts.SetOutputToWaveFile($request.path)
        $tts.Speak($request.text)
        $tts.SetOutputToNull()
        [Console]::WriteLine("done")
    }
} finally {
    $tts.Dispose()
}
