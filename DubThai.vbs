' DubThai launcher (used by the desktop / Start menu icon): starts the app without a console window.
' If the program isn't set up yet (or got broken), opens the setup window instead.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir
pyw = dir & "\.venv\Scripts\pythonw.exe"
If fso.FileExists(pyw) Then
  sh.Run """" & pyw & """ """ & dir & "\app.pyw""", 0, False
Else
  sh.Run "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & dir & "\installer\setup.ps1""", 0, False
End If
