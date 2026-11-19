' Starts JARVIS without a console window. The taskbar and Start menu shortcuts point here.
Set fso = CreateObject("Scripting.FileSystemObject")
project = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = project
shell.Run "node " & Chr(34) & project & "\desktop\launch.cjs" & Chr(34), 0, False
