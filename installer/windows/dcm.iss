; DAW Commit's installer for Windows (Inno Setup 6): the plug-in, with
; its engine inside, into the common VST3 folder where Live finds it.
;
;   iscc /DAppVersion=X.Y.Z installer\windows\dcm.iss   -> dist\DAW Commit Setup.exe
;
; AppVersion: __version__ in src/dawcommit/__init__.py (CI passes it).
;
; Unsigned for now: Windows SmartScreen asks "Run anyway" for a downloaded copy.

#define AppName "DAW Commit"
#ifndef AppVersion
  #error Pass the version: iscc /DAppVersion=... (from src/dawcommit/__init__.py)
#endif
#ifndef PluginDir
  #define PluginDir "..\..\build\plugin\VST3\Release\DAW Commit.vst3"
#endif

[Setup]
AppId={{6A3F0C52-1D4B-4E7A-9C2E-ACB0C0FFEE01}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Creeky Nanerlings Productions
AppPublisherURL=https://github.com/creekynanerlings-ent/daw-commit
DefaultDirName={commoncf64}\VST3
DisableDirPage=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
OutputDir=..\..\dist
OutputBaseFilename={#AppName} Setup
Compression=lzma2
SolidCompression=yes
UninstallDisplayName={#AppName}
WizardStyle=modern

[Files]
Source: "{#PluginDir}\*"; DestDir: "{commoncf64}\VST3\{#AppName}.vst3"; Flags: recursesubdirs createallsubdirs ignoreversion

[UninstallRun]
; The engine the plug-in started, if it's still running (it holds its files).
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im dcm.exe /fi ""MODULES eq python312.dll"""; Flags: runhidden; RunOnceId: "StopEngine"

[UninstallDelete]
Type: filesandordirs; Name: "{commoncf64}\VST3\{#AppName}.vst3"
