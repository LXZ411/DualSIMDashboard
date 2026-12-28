' DualSIMDashboard silent launcher (double-click to start without a console window)
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
rootDir = fso.GetParentFolderName(scriptDir)
venvPy = rootDir & "\venv\Scripts\pythonw.exe"

If fso.FileExists(venvPy) Then
  py = venvPy
Else
  py = "pythonw.exe"
End If

serverPy = rootDir & "\server.py"
shell.CurrentDirectory = rootDir
shell.Run """" & py & """ """ & serverPy & """", 0, False