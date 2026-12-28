$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Emit([string]$line) {
    [Console]::Out.WriteLine($line)
    [Console]::Out.Flush()
}

try {
    Add-Type -AssemblyName System.Speech

    $rawWake = $env:NOVA_WAKE_WORDS
    if (-not $rawWake) {
        $wakeWords = @("hi nova", "hey nova", "ok nova", "nova")
    } else {
        $wakeWords = $rawWake.Split("|")
    }

    $cmdFile = $env:NOVA_CMD_FILE
    $rec = $null
    try {
        $rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine([System.Globalization.CultureInfo]::GetCultureInfo("en-US"))
    } catch {
        $rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine
    }

    $rec.SetInputToDefaultAudioDevice()
    $rec.InitialSilenceTimeout = [TimeSpan]::FromSeconds(4)
    $rec.BabbleTimeout = [TimeSpan]::FromSeconds(3)
    $rec.EndSilenceTimeout = [TimeSpan]::FromMilliseconds(220)
    $rec.EndSilenceTimeoutAmbiguous = [TimeSpan]::FromMilliseconds(280)

    $choices = New-Object System.Speech.Recognition.Choices
    $loadedList = @()
    foreach ($w in $wakeWords) {
        $t = "$w".Trim()
        if ($t.Length -gt 0) {
            $choices.Add($t)
            $loadedList += $t
        }
    }
    $gb = New-Object System.Speech.Recognition.GrammarBuilder
    $gb.Culture = $rec.RecognizerInfo.Culture
    $gb.Append($choices)
    $wakeGrammar = New-Object System.Speech.Recognition.Grammar $gb
    $wakeGrammar.Name = "WakeGrammar"
    $wakeGrammar.Enabled = $true
    $rec.LoadGrammar($wakeGrammar)

    $dictGrammar = New-Object System.Speech.Recognition.DictationGrammar
    $dictGrammar.Name = "DictationGrammar"
    $dictGrammar.Weight = 0.65
    $dictGrammar.Enabled = $true
    $rec.LoadGrammar($dictGrammar)

    $mode = if ($env:NOVA_START_MODE) { $env:NOVA_START_MODE.ToUpper() } else { "WAKE" }
    $minConf = if ($env:NOVA_MIN_CONF) { [double]$env:NOVA_MIN_CONF } else { 0.78 }
    $parentPid = if ($env:NOVA_PARENT_PID) { [int]$env:NOVA_PARENT_PID } else { 0 }
    $lastCmdStamp = 0
    $loopCount = 0

    Emit ("READY:" + ($loadedList -join ", "))

    while ($true) {
        $loopCount++
        if ($parentPid -gt 0 -and ($loopCount % 4) -eq 0) {
            try {
                $null = [System.Diagnostics.Process]::GetProcessById($parentPid)
            } catch {
                $rec.Dispose()
                if ($cmdFile -and (Test-Path $cmdFile)) { Remove-Item $cmdFile -Force -ErrorAction SilentlyContinue }
                exit 0
            }
        }
        if ($cmdFile -and (Test-Path $cmdFile)) {
            try {
                $raw = (Get-Content $cmdFile -Raw -ErrorAction SilentlyContinue)
                if ($raw) {
                    $parts = $raw.Trim().Split("|")
                    $stamp = [long]$parts[0]
                    if ($stamp -gt $lastCmdStamp -and $parts.Count -ge 2) {
                        $lastCmdStamp = $stamp
                        $action = $parts[1].Trim().ToUpper()
                        if ($action -eq "QUIT") {
                            $rec.Dispose()
                            exit 0
                        } elseif ($action -eq "WAKE" -or $action -eq "LISTEN" -or $action -eq "PAUSE") {
                            $mode = $action
                            if ($action -ne "PAUSE") {
                                Emit ("ACK:" + $action)
                            }
                        }
                    }
                }
            } catch {
                # Ignore transient read/write race
            }
        }

        if ($mode -eq "PAUSE") {
            Start-Sleep -Milliseconds 100
            continue
        }

        if ($mode -eq "WAKE") {
            # Keep DictationGrammar enabled as a background "reject" sink so normal speech
            # and noise match dictation instead of forcing a false wake trigger!
            $wakeGrammar.Enabled = $true
            $dictGrammar.Enabled = $true
            $res = $rec.Recognize([TimeSpan]::FromMilliseconds(750))
            if ($null -ne $res -and $null -ne $res.Grammar) {
                if ($res.Grammar.Name -eq "WakeGrammar") {
                    if ($res.Confidence -ge $minConf) {
                        Emit ("WAKE:" + $res.Text + "|" + [math]::Round($res.Confidence, 2))
                        $mode = "PAUSE"
                    } else {
                        Emit ("HEARD:" + $res.Text + "|" + [math]::Round($res.Confidence, 2))
                    }
                }
            }
            Start-Sleep -Milliseconds 25
            continue
        }

        if ($mode -eq "LISTEN") {
            $wakeGrammar.Enabled = $false
            $dictGrammar.Enabled = $true
            try {
                $res = $rec.Recognize([TimeSpan]::FromSeconds(5))
                if ($null -ne $res -and $res.Text.Trim().Length -gt 0) {
                    Emit ("CMD:" + $res.Text.Trim())
                } else {
                    Emit "CMD:"
                }
            } catch {
                Emit ("ERR:LISTEN " + $_.Exception.Message)
                Emit "CMD:"
            }
            $mode = "PAUSE"
            continue
        }
    }
} catch {
    Emit ("ERR:" + $_.Exception.Message)
    exit 1
}
