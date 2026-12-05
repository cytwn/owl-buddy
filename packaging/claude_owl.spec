# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 設定：把貓頭鷹打包成 ClaudeOwl.exe（onedir）。由 packaging/build_setup.py 呼叫，不直接用。
#
# 打包後的樣子（安裝精靈再把 assets、voice、web、mod 放到 exe 旁邊）：
#   ClaudeOwl.exe
#   app\        Python、PySide6、numpy… 和 claude_owl.ico、i18n\（程式用 Path(__file__).parent 找得到它們）
#   assets\  voice\  web\  mod\
# 用 contents_directory='app' 是為了讓 owl_ui 的 ROOT＝app 的上一層，和原始碼版的資料夾結構一樣，程式不用改路徑。
#
# 環境變數：
#   OWL_WEBENGINE=1   連 PySide6-Addons 的網頁引擎（QtWebEngine）一起包；沒設＝不包，設定介面改用 Edge 開
#   OWL_VERSION_FILE  Windows 檔案內容（版本、發行者）的設定檔路徑
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

SRC = Path(SPECPATH).resolve().parent
WEBENGINE = os.environ.get("OWL_WEBENGINE") == "1"

WEB_MODULES = ["PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineCore", "PySide6.QtWebChannel",
               "PySide6.QtWebEngineQuick", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtQuickWidgets",
               "PySide6.QtPositioning", "PySide6.QtWebSockets"]

a = Analysis(
    [str(SRC / "app" / "owl.pyw")],
    pathex=[str(SRC / "app"), str(SRC / "voice")],
    binaries=[],
    datas=[(str(SRC / "app" / "claude_owl.ico"), "."),
           (str(SRC / "app" / "i18n"), "i18n")] + collect_data_files("opencc"),
    # 語音工具在執行時才從 voice\ 載入原始檔：先在這裡分析一次，它用到的標準函式庫與套件才會被打包進來
    hiddenimports=["owl_frozen", "voice_autosend", "voice_targets", "opencc"],
    excludes=["tkinter", "unittest", "pydoc_data"] + ([] if WEBENGINE else WEB_MODULES),
    noarchive=False,
)
# 被外掛相依帶進來、貓頭鷹用不到的大檔（程式只用 QPainter 畫圖、Pillow 只開 PNG）：
#   PDF 圖片外掛、AVIF 圖片支援；沒包網頁引擎時，另外拿掉螢幕小鍵盤（連帶整套 QtQuick/QML）和軟體 OpenGL 備援
TRIM = ["PySide6/Qt6Pdf.dll", "PySide6/plugins/imageformats/qpdf.dll", "PIL/_avif"]
if not WEBENGINE:
    TRIM += ["PySide6/plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll", "PySide6/Qt6VirtualKeyboard.dll",
             "PySide6/Qt6Quick.dll", "PySide6/Qt6Qml.dll", "PySide6/Qt6QmlMeta.dll", "PySide6/Qt6QmlModels.dll",
             "PySide6/Qt6QmlWorkerScript.dll", "PySide6/opengl32sw.dll"]


def _keep(entry):
    dest = entry[0].replace("\\", "/")
    return not any(dest == t or dest.startswith(t) for t in TRIM)


a.binaries = [b for b in a.binaries if _keep(b)]
a.datas = [d for d in a.datas if _keep(d)]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ClaudeOwl",
    icon=str(SRC / "app" / "claude_owl.ico"),
    version=os.environ.get("OWL_VERSION_FILE"),
    console=False,
    upx=False,
    contents_directory="app",
)
coll = COLLECT(exe, a.binaries, a.datas, name="ClaudeOwl", upx=False)
