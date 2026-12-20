# Driving SketchUp on another machine

Read when SketchUp runs on a machine other than the agent's, reached over SSH. Everything here was seen with a Mac driving SketchUp 2026.1 on Windows through Windows OpenSSH; how to reach a particular machine is not this file's subject.

## Contents

- Calling the client
- PowerShell over SSH
- Opening SketchUp on the user's desktop
- Who is there, and is it running
- Moving files
- Long calls
- Copying the skills

## Calling the client

- The bridge listens on loopback only, so the client runs on the machine that has SketchUp: `ssh HOST "python C:/path/to/use-sketchup/scripts/sketchup.py status"`.
- Windows OpenSSH runs commands in `cmd.exe`: chain with `&`, test with `if not exist X mkdir X`, expand `%APPDATA%`. It does not split on `;`: `powershell -File a.ps1; powershell -File b.ps1` failed with "the file does not have a '.ps1' extension". Use separate ssh calls joined by a local `&&`.
- Single quotes do not quote in `cmd.exe`, so inline JSON loses its inner double quotes: `--args '{"limit": 5}'` failed with "--args must be valid JSON: Expecting property name enclosed in double quotes". Send arguments as a file with `--args-file`, or on standard input with `--args -`, and Ruby with `eval --file` or `eval -`.
- Ruby and JSON sent on ssh's standard input keep their accents, since no PowerShell pipe touches them: `ssh HOST "python .../sketchup.py eval -" < read.rb`, `ssh HOST "python .../sketchup.py run scenes --args -" < scenes.json`. A file already copied there can be redirected on the far side: `ssh HOST "python .../sketchup.py run scenes --args - < C:/Projects/house/scenes.json"`.
- A pipe after the ssh command runs on the local machine: `ssh HOST "dir" | findstr X` runs `findstr` locally. Put the pipe inside the quoted command.
- Pass `< /dev/null` to ssh whenever the remote program may wait for standard input, or the call hangs.
- In zsh on the local side, `$H:path` is read as a history modifier ("bad substitution"): write `${H}:path`.

## PowerShell over SSH

- Never pass PowerShell inline. Through `cmd.exe`, paths with spaces and nested quotes broke it every time, with errors such as `Cannot find path 'C:\Projects\My' because it does not exist`, `The term 'C:\Projects\My' is not recognized as the name of a cmdlet`, `A positional parameter cannot be found that accepts argument ...` and `You must provide a value expression following the '-match' operator`. A multi-line script fed to `powershell -Command -` on standard input did nothing, with no output and no error.
- Write a `.ps1` locally, copy it with `scp`, and run `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File C:/path/script.ps1`. Another route that worked: encode the script as UTF-16LE base64 and run `powershell -NoProfile -NonInteractive -EncodedCommand <base64>`, dropping the `#< CLIXML` lines from the output.
- Inside the script: `$ErrorActionPreference = 'Stop'`, `$ProgressPreference = 'SilentlyContinue'`, `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`, `-LiteralPath` for paths with brackets or parentheses, and `Test-Path` before any copy so nothing is replaced.
- Windows PowerShell 5.1 reads a `.ps1` without a byte order mark as cp1252: save a script that holds accented text as UTF-8 with a byte order mark.

## Opening SketchUp on the user's desktop

A program started from SSH runs in a session with no desktop, and SketchUp cannot run without a window. Start it in the logged-in user's session through a scheduled task with an interactive principal, passing the `.skp`, which also skips the welcome screen:

```powershell
$ErrorActionPreference = 'Stop'
$model = 'C:\Projects\house\house.skp'
$action = New-ScheduledTaskAction -Execute 'C:\Program Files\SketchUp\SketchUp 2026\SketchUp\SketchUp.exe' -Argument "`"$model`""
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'open-sketchup' -Action $action -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName 'open-sketchup'
Start-Sleep -Seconds 5
Unregister-ScheduledTask -TaskName 'open-sketchup' -Confirm:$false
```

- `-UserId "$env:USERDOMAIN\$env:USERNAME"` failed with "No mapping between account names and security IDs was done"; `WindowsIdentity::GetCurrent().Name` works.
- Then run the client's `wait --model house.skp`. Polling the state file instead misled: after a restart a stale file looked ready while nothing listened.
- A throwaway model copied from SketchUp's templates (`...\SketchUp\resources\en-US\Templates\`) is read-only: clear it with `Set-ItemProperty $model -Name IsReadOnly -Value $false` before SketchUp saves it.
- Check the process list first: a second SketchUp takes the state file from the first, and the client then reaches only the newer one. Closing or switching the user's model needs their word. Only the user can sign in.
- A helper that must run in the user's session without flashing a window: `conhost.exe --headless powershell.exe -NoProfile -File script.ps1`, started the same way. `-WindowStyle Hidden` still flashed a console.
- To see the user's screen, a script started in their session can call `SetProcessDPIAware`, copy `SystemInformation.VirtualScreen` with `Graphics.CopyFromScreen` and save a PNG.

## Who is there, and is it running

- `quser` shows whether the user is logged in and at the console.
- `tasklist /fi "imagename eq SketchUp.exe"` or `Get-Process SketchUp,LayOut` shows the processes; their working set and CPU over 15 s tell a model still loading from a stuck one. A SketchUp waiting at its sign-in screen sat at about 41 MB with flat CPU, and its window title is empty from SSH.
- `Get-NetTCPConnection -State Listen -OwningProcess <pid>` shows whether that SketchUp's bridge port is open.
- After a crash the state file names the dead process: compare its pid with the process list before trusting it, and hide the token when printing the file.

## Moving files

- `scp` to and from Windows takes forward slashes. Quote the whole remote side in single quotes when the path has spaces, with no inner double quotes: `scp 'HOST:C:/Projects/My house/views/*.png' ./views/`. Inner double quotes gave "No such file or directory". Remote globs work, and `HOST:relative/path` starts in the user's home folder.
- Images the routines write stay on the far machine: copy them back and read each one before reporting.
- A folder synced by OneDrive can refuse whole-folder deletion ("Access denied"): its folders carry a deny entry for deleting subfolders and files. Move the files to the Recycle Bin one by one, then remove the empty folder, and only with the user's word.

## Long calls

- Keep the connection alive with `ssh -o ServerAliveInterval=30` and give the client a `--timeout` longer than the call.
- When the agent's own command limit is shorter than the call (Claude Code's Bash tool stops at 600 s), run the ssh command as a background job, write its output to a file, and wait for it to finish.
- One call at a time: a second call waits behind the first inside SketchUp.

## Copying the skills

- The three skills sit side by side in one folder on the far machine, such as `%USERPROFILE%\.agents\skills\use-sketchup`, `use-layout` and `use-enscape`: the other two find the client and the kit in `use-sketchup` by that sibling path.
- Pack them on a Mac with `COPYFILE_DISABLE=1 tar ...`, or from `git archive`: macOS `tar` otherwise adds AppleDouble `._*` files, and a `._name.rb` in a routine folder would list as a routine.
- After copying, compare SHA-256 hashes (`Get-FileHash -Algorithm SHA256`, lowercased, against `shasum -a 256`) for the files that changed, then run `install` when the bridge changed and ask the user to restart SketchUp.
