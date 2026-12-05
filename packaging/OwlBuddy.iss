; 貓頭鷹小夥伴安裝精靈（Inno Setup 6.7）。由 packaging/build_setup.py 編譯，會帶入下面四個 /D 定義：
;   AppVer   版本號，例如 1.0.0
;   SrcDir   乾淨版原始碼（tools/export_release.py 匯出的資料夾）
;   DistDir  PyInstaller 打包好的 OwlBuddy 資料夾（OwlBuddy.exe ＋ app\）
;   OutDir   Setup.exe 放哪裡
; 設計重點：不需要系統管理員權限（每個使用者各自安裝到 %LOCALAPPDATA%\Programs\OwlBuddy）；
; 改 settings.json 是獨立一頁的勾選項，寫明會改什麼、改之前先備份；解除安裝時把加的那一項拿掉。
; 實際的改檔由 OwlBuddy.exe --post-install／--uninstall 做（見 app/owl_frozen.py），結果寫在安裝資料夾的 setup_log.txt。

#ifndef AppVer
  #define AppVer "0.0.0"
#endif
#ifndef SrcDir
  #define SrcDir ".."
#endif
#ifndef DistDir
  #define DistDir "..\dist\OwlBuddy"
#endif
#ifndef OutDir
  #define OutDir "..\dist"
#endif

[Setup]
AppId={{82535E15-0E34-4B04-81E3-0E34E2F761ED}
AppName={cm:AppDisplayName}
AppVersion={#AppVer}
AppVerName={cm:AppDisplayName} {#AppVer}
AppPublisher=CY Lab
AppPublisherURL=https://github.com/cytwn/owl-buddy
AppSupportURL=https://github.com/cytwn/owl-buddy/issues
AppUpdatesURL=https://github.com/cytwn/owl-buddy/releases
AppCopyright=Copyright (C) 2026 CY Lab. MIT License.
DefaultDirName={autopf}\OwlBuddy
DisableProgramGroupPage=yes
; 開場顯示歡迎頁（左側月夜貓頭鷹大圖），和完成頁成對
DisableWelcomePage=no
PrivilegesRequired=lowest
OutputDir={#OutDir}
OutputBaseFilename=OwlBuddy-Setup-{#AppVer}
SetupIconFile={#SrcDir}\app\claude_owl.ico
UninstallDisplayIcon={app}\OwlBuddy.exe
UninstallDisplayName={cm:AppDisplayName}
VersionInfoVersion={#AppVer}.0
VersionInfoCompany=CY Lab
VersionInfoDescription=Owl Buddy Setup
VersionInfoProductName=Owl Buddy
VersionInfoProductVersion={#AppVer}
VersionInfoCopyright=Copyright (C) 2026 CY Lab
#ifdef Preview
; 預覽介面用：不壓縮，幾秒就編好
Compression=none
#else
Compression=lzma2/max
SolidCompression=yes
#endif
; 外觀和貓頭鷹設定頁一致：跟著 Windows 深淺色切換，頁底色取設定頁的色票（--bg-page／--bg-stage）
#ifndef Mode
  #define Mode "dynamic"
#endif
WizardStyle=modern {#Mode} windows11 excludelightcontrols hidebevels
#if Mode == "dark"
; 強制深色（只給預覽截圖用）不讀 …DynamicDark，直接給深色
WizardBackColor=#0b1119
#else
WizardBackColor=#f3f5f9
#endif
WizardBackColorDynamicDark=#0b1119
; 左側大圖＝螢幕保護「月下守夜」裡的貓頭鷹；右上小圖＝桌面上那隻深藍貓頭鷹（packaging/make_wizard_images.py 產生）
WizardImageFile=images\side_202x386.png,images\side_269x515.png,images\side_336x643.png,images\side_403x772.png,images\side_430x824.png,images\side_498x953.png,images\side_534x1022.png
WizardSmallImageFile=images\owl_58.png,images\owl_77.png,images\owl_97.png,images\owl_116.png,images\owl_124.png,images\owl_143.png,images\owl_159.png
WizardImageBackColor=#0b1119
WizardSmallImageBackColor=none
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
ShowLanguageDialog=auto
CloseApplications=no
SetupLogging=yes

[Languages]
Name: "zh_tw"; MessagesFile: "languages\ChineseTraditional.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
zh_tw.AppDisplayName=貓頭鷹小夥伴
en.AppDisplayName=Owl Buddy
zh_tw.ShortcutComment=Claude 桌機貓頭鷹：顯示用量、提醒起身休息
en.ShortcutComment=Claude desktop owl: shows usage and reminds you to take breaks
zh_tw.TaskGroup=其他選項：
en.TaskGroup=Additional options:
zh_tw.TaskDesktop=建立桌面捷徑
en.TaskDesktop=Create a desktop shortcut
zh_tw.TaskStartup=登入 Windows 時自動啟動貓頭鷹
en.TaskStartup=Start the owl automatically when I sign in to Windows
zh_tw.LaunchNow=立刻開啟貓頭鷹
en.LaunchNow=Open the owl now
zh_tw.SettingsTitle=讓貓頭鷹讀得到 Claude 的用量
en.SettingsTitle=Let the owl read your Claude usage
zh_tw.SettingsDesc=這一步會修改 Claude 的設定檔，請先看清楚再決定。
en.SettingsDesc=This step changes a Claude settings file. Please read before you decide.
zh_tw.SettingsExplain=貓頭鷹靠一個小外掛（mod）從 Claude 取得 5 小時／每週用量。要讓 Claude 新開的對話自動載入它，需要修改這個檔：%n%n%1%n%n會做的事：只在 "env" 裡加一行 CLAUDE_CODE_PLUGIN_DIRS，指向安裝資料夾裡的 mod；其他設定一個字都不動。改之前會先在同一個資料夾留一份備份（檔名結尾 .bak-owl-日期時間）。解除安裝時會把這一行拿掉。%n%n如果這一項原本已經指向別的資料夾，為了不弄壞你的設定，安裝程式不會改它。不勾也可以：貓頭鷹照常提醒休息，只是不會顯示用量。
en.SettingsExplain=The owl gets your 5-hour and weekly usage from Claude through a small mod. For new Claude conversations to load it, this file needs one change:%n%n%1%n%nWhat changes: one line, CLAUDE_CODE_PLUGIN_DIRS, is added inside "env", pointing to the mod in the install folder. Nothing else is touched. A backup is saved next to the file first (name ending in .bak-owl-date-time). Uninstalling removes that line again.%n%nIf that setting already points somewhere else, setup leaves it alone so your setup is not broken. You can also leave this unchecked: the owl still reminds you to take breaks, it just won't show usage.
zh_tw.SettingsCheck=修改 settings.json，讓 Claude 新對話把用量交給貓頭鷹（建議）
en.SettingsCheck=Change settings.json so new Claude conversations share usage with the owl (recommended)
zh_tw.ReadySettingsYes=修改 Claude 設定：會在 settings.json 加一行（先備份）
en.ReadySettingsYes=Claude settings: add one line to settings.json (backed up first)
zh_tw.ReadySettingsNo=修改 Claude 設定：不修改
en.ReadySettingsNo=Claude settings: leave unchanged
zh_tw.SettingsNotChanged=Claude 的 settings.json 沒有修改。原因記在：%n%1%n%n貓頭鷹其他功能照常，只是讀不到用量。
en.SettingsNotChanged=Claude's settings.json was not changed. The reason is in:%n%1%n%nThe owl works as usual, but it cannot show usage.
zh_tw.PostInstallFailed=安裝的最後一步沒有完成（結束碼 %1）。詳細原因記在：%n%2
en.PostInstallFailed=The last setup step did not finish (exit code %1). Details are in:%n%2
zh_tw.StartupBlocked=「登入時自動啟動」的捷徑沒有建立成功，可能是防毒軟體擋下了新的自動啟動項目。%n%n其他都裝好了。要自動啟動，可以自己把桌面或開始功能表的「貓頭鷹小夥伴」捷徑複製到這個資料夾：%n%1
en.StartupBlocked=The "start when I sign in" shortcut could not be created. Antivirus software may have blocked a new startup item.%n%nEverything else is installed. To start automatically, copy the "Owl Buddy" shortcut from the desktop or Start menu into this folder:%n%1
zh_tw.OtherOwlRunning=偵測到另一隻貓頭鷹（用原始碼安裝的版本）正在執行。同一時間只能有一隻：請先結束它（在工作列右下角系統匣的貓頭鷹圖示上按右鍵 →「結束貓頭鷹程式」；選單裡的「關閉浮動貓頭鷹」只會把它藏起來），再開安裝版。
en.OtherOwlRunning=Another owl (the source-code version) is already running. Only one can run at a time: quit it first (right-click the owl icon in the system tray at the bottom right of the taskbar, then Quit; "Close floating owl" in the owl's menu only hides it), then open the installed version.
zh_tw.AskDeleteData=要一併刪除貓頭鷹的個人資料嗎？%n%n包括：貓頭鷹的位置、今天的工作與休息時間、提醒紀錄、用量紀錄、設定。%n%n選「否」會保留，之後重新安裝可以接著用。
en.AskDeleteData=Also delete the owl's personal data?%n%nThis includes the owl's position, today's work and break time, reminder history, usage records and settings.%n%nChoose No to keep them, so a reinstall can pick up where you left off.
zh_tw.UninstallSettingsFailed=還原 Claude 的 settings.json 時出了問題，沒有自動修改它。%n%n請自己打開這個檔，刪掉 "env" 裡 CLAUDE_CODE_PLUGIN_DIRS 那一行：%n%1
en.UninstallSettingsFailed=Something went wrong while restoring Claude's settings.json, so it was not changed automatically.%n%nPlease open this file and delete the CLAUDE_CODE_PLUGIN_DIRS line inside "env":%n%1

[Messages]
; 歡迎頁與完成頁換成貓頭鷹自己的話（取代制式的「建議關閉其他應用程式」）
zh_tw.WelcomeLabel2=這隻貓頭鷹會住在你的桌面上，陪你用 Claude、ChatGPT、Gemini 等 AI：每小時提醒起身、晚上提醒睡覺、說完話自動送出，用 Claude 時還會顯示 5 小時／每週用量。%n%n只裝在你自己的帳號裡，不需要系統管理員權限。
en.WelcomeLabel2=This owl lives on your desktop and keeps you company while you use Claude, ChatGPT, Gemini and other AI apps: it reminds you to stand up every hour and to go to bed at night, sends your message once you finish speaking, and shows your Claude 5-hour and weekly usage.%n%nIt installs for your account only and does not need administrator rights.
zh_tw.FinishedLabel=貓頭鷹裝好了。之後可以從桌面或開始功能表的「[name]」打開它。%n%n如果剛才選了「讓貓頭鷹讀得到 Claude 的用量」，新開一個 Claude 對話後就會顯示用量。
en.FinishedLabel=The owl is installed. You can open it any time from "[name]" on the desktop or in the Start menu.%n%nIf you chose to let the owl read your Claude usage, it appears after you start a new Claude conversation.

[Tasks]
Name: "desktopicon"; Description: "{cm:TaskDesktop}"; GroupDescription: "{cm:TaskGroup}"
Name: "startup"; Description: "{cm:TaskStartup}"; GroupDescription: "{cm:TaskGroup}"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SrcDir}\assets\*"; DestDir: "{app}\assets"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SrcDir}\voice\*"; DestDir: "{app}\voice"; Excludes: "*.log,__pycache__"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SrcDir}\web\*"; DestDir: "{app}\web"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SrcDir}\mod\*"; DestDir: "{app}\mod"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SrcDir}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\README.en.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{cm:AppDisplayName}"; Filename: "{app}\OwlBuddy.exe"; WorkingDir: "{app}"; Comment: "{cm:ShortcutComment}"
Name: "{autodesktop}\{cm:AppDisplayName}"; Filename: "{app}\OwlBuddy.exe"; WorkingDir: "{app}"; Comment: "{cm:ShortcutComment}"; Tasks: desktopicon

[Run]
Filename: "{app}\OwlBuddy.exe"; Description: "{cm:LaunchNow}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\setup_log.txt"
Type: files; Name: "{app}\settings_change.json"
Type: files; Name: "{app}\voice\*.log"
Type: filesandordirs; Name: "{app}\voice\__pycache__"
Type: files; Name: "{userstartup}\貓頭鷹小夥伴.lnk"
Type: files; Name: "{userstartup}\Owl Buddy.lnk"

[Code]
var
  SettingsPage: TInputOptionWizardPage;

function SettingsFile: String;
begin
  Result := GetEnv('CLAUDE_CONFIG_DIR');
  if Result = '' then
    Result := ExpandConstant('{%USERPROFILE}\.claude');
  Result := AddBackslash(Result) + 'settings.json';
end;

function CmdLineHas(const S: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), S) = 0 then
      Result := True;
end;

procedure InitializeWizard;
begin
  SettingsPage := CreateInputOptionPage(wpSelectTasks, CustomMessage('SettingsTitle'), CustomMessage('SettingsDesc'),
    FmtMessage(CustomMessage('SettingsExplain'), [SettingsFile]), False, False);
  SettingsPage.Add(CustomMessage('SettingsCheck'));
  { 無人值守安裝加 /NOCLAUDESETTINGS 就不改 settings.json }
  SettingsPage.Values[0] := not CmdLineHas('/NOCLAUDESETTINGS');
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo,
  MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := MemoDirInfo;          { 升級安裝時不問資料夾，這一段是空的：空的就不加空行 }
  if MemoTasksInfo <> '' then
  begin
    if Result <> '' then
      Result := Result + NewLine + NewLine;
    Result := Result + MemoTasksInfo;
  end;
  if Result <> '' then
    Result := Result + NewLine + NewLine;
  if SettingsPage.Values[0] then
    Result := Result + CustomMessage('ReadySettingsYes') + NewLine + Space + SettingsFile
  else
    Result := Result + CustomMessage('ReadySettingsNo');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  RC: Integer;
begin
  { 升級時先關掉正在跑的安裝版（貓頭鷹、語音工具），檔案才換得掉 }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM OwlBuddy.exe', '', SW_HIDE, ewWaitUntilTerminated, RC);
  if RC = 0 then
    Sleep(800);
  Result := '';
end;

procedure CreateStartupShortcut;
var
  Lnk: String;
  Ok: Boolean;
begin
  Lnk := ExpandConstant('{userstartup}\{cm:AppDisplayName}.lnk');
  Ok := True;
  try
    CreateShellLink(Lnk, CustomMessage('ShortcutComment'), ExpandConstant('{app}\OwlBuddy.exe'), '',
      ExpandConstant('{app}'), '', 0, SW_SHOWNORMAL);
  except
    Ok := False;
    Log('建立開機捷徑失敗：' + GetExceptionMessage);
  end;
  if not FileExists(Lnk) then
    Ok := False;
  if not Ok then
    SuppressibleMsgBox(FmtMessage(CustomMessage('StartupBlocked'), [ExpandConstant('{userstartup}')]),
      mbInformation, MB_OK, IDOK)
  else
    Log('開機捷徑：' + Lnk);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Params, LogFile: String;
  RC: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    LogFile := ExpandConstant('{app}\setup_log.txt');
    Params := '--post-install';
    if SettingsPage.Values[0] then
      Params := Params + ' --settings';
    if not Exec(ExpandConstant('{app}\OwlBuddy.exe'), Params, ExpandConstant('{app}'), SW_HIDE,
      ewWaitUntilTerminated, RC) then
      RC := -1;
    Log(Format('OwlBuddy.exe %s：結束碼 %d', [Params, RC]));
    if RC = 3 then
      SuppressibleMsgBox(FmtMessage(CustomMessage('SettingsNotChanged'), [LogFile]), mbInformation, MB_OK, IDOK)
    else if RC <> 0 then
      SuppressibleMsgBox(FmtMessage(CustomMessage('PostInstallFailed'), [IntToStr(RC), LogFile]), mbError, MB_OK, IDOK);
    if WizardIsTaskSelected('startup') then
      CreateStartupShortcut;
    if CheckForMutexes('Local\ClaudeOwlMutex') then
      SuppressibleMsgBox(CustomMessage('OtherOwlRunning'), mbInformation, MB_OK, IDOK);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Params: String;
  RC: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    Params := '--uninstall';
    if (not UninstallSilent) and
      (MsgBox(CustomMessage('AskDeleteData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES) then
      Params := Params + ' --delete-data';
    if not Exec(ExpandConstant('{app}\OwlBuddy.exe'), Params, ExpandConstant('{app}'), SW_HIDE,
      ewWaitUntilTerminated, RC) then
      RC := -1;
    Log(Format('OwlBuddy.exe %s：結束碼 %d', [Params, RC]));
    if (RC <> 0) and (not UninstallSilent) then
      MsgBox(FmtMessage(CustomMessage('UninstallSettingsFailed'), [SettingsFile]), mbError, MB_OK);
  end;
end;
