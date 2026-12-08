Set fso = CreateObject("Scripting.FileSystemObject")
base = fso.GetParentFolderName(WScript.ScriptFullName)
py = "C:\ProgramData\anaconda3\pythonw.exe"
If Not fso.FileExists(py) Then
    py = "pythonw.exe"
End If
CreateObject("WScript.Shell").Run """" & py & """ """ & base & "\qt.py""", 1, False
