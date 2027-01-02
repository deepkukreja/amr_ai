$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
function New-CartonVoice {
    $voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $voice.SetOutputToNull()
    $voice.Rate = 6
    $voice.SelectVoice("Microsoft David Desktop")
    return $voice
}
$tts = New-CartonVoice
try {
    [Console]::WriteLine("ready")
    while ($null -ne ($line = [Console]::ReadLine())) {
        $request = ConvertFrom-Json -InputObject $line
        if ($null -eq $tts) { $tts = New-CartonVoice }
        $parts = $request.text -split ' ', 2
        if ($parts.Count -eq 1) { $parts = @($parts[0], "") }
        $first = [Security.SecurityElement]::Escape($parts[0])
        $rest = [Security.SecurityElement]::Escape($parts[1])
        $xml = '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">' + $first + '<break time="60ms"/>' + $rest + '</speak>'
        $tts.SetOutputToWaveFile($request.path)
        $tts.SpeakSsml($xml)
        $tts.SetOutputToNull()
        $tts.Dispose()
        $tts = $null
        [Console]::WriteLine("done")
    }
} finally {
    if ($null -ne $tts) { $tts.Dispose() }
}
