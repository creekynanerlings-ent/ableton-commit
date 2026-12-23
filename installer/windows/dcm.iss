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

[Code]
// The plug-in's window is a web page shown by Microsoft Edge WebView2
// Runtime. Windows 11 and up-to-date Windows 10 have it; some PCs don't. Its
// registry key, per Microsoft ("Detect if a WebView2 Runtime is already
// installed"): a version ("pv") other than empty or 0.0.0.0. (Some per-user
// installs leave no key, so this only offers the page; the plug-in itself
// says so too if its window can't start.)
const
  WebView2Key = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebView2Page = 'https://developer.microsoft.com/microsoft-edge/webview2/';

function HasVersion(Root: Integer; Key: String): Boolean;
var
  V: String;
begin
  Result := RegQueryStringValue(Root, Key, 'pv', V) and (V <> '') and (V <> '0.0.0.0');
end;

function HasWebView2: Boolean;
begin
  Result := HasVersion(HKLM, 'SOFTWARE\WOW6432Node\' + WebView2Key)
    or HasVersion(HKLM, 'SOFTWARE\' + WebView2Key)
    or HasVersion(HKCU, 'Software\' + WebView2Key);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if (CurStep = ssPostInstall) and not HasWebView2 then
    if SuppressibleMsgBox('DAW Commit is installed, but its window needs Microsoft Edge WebView2 Runtime, '
        + 'and it doesn''t look like it''s on this PC.' + #13#10#13#10
        + 'It''s free from Microsoft. Open its download page now? (Install the "Evergreen" runtime.) '
        + 'If DAW Commit''s window opens fine in Live, you already have it.',
        mbConfirmation, MB_YESNO, IDNO) = IDYES then
      ShellExec('open', WebView2Page, '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;
