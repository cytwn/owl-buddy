"""Claude 桌機貓頭鷹：主程式（背景執行，沒有黑色視窗）。

一般不直接開這支，而是用 launch_owl.pyw：已經在跑就不會重複開。
紀錄檔：%LOCALAPPDATA%\\Packages\\Claude_…\\LocalCache\\Local\\claude-owl\\owl.log（位置怎麼決定見 owl_core.pick_data_dir）
"""
import logging
import logging.handlers
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import owl_win32 as w32  # noqa: E402


def main() -> int:
    if not w32.single_instance():
        return 0                      # 已經有一隻在跑
    import owl_core as core
    core.DATA_DIR.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(core.DATA_DIR / "owl.log", maxBytes=512_000, backupCount=2,
                                                   encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s")
    sys.excepthook = lambda *exc: logging.getLogger("owl").critical("未處理的錯誤", exc_info=exc)

    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtWidgets import QApplication
    # 有裝 PySide6-Addons（網頁引擎）時，這個設定必須在建立 QApplication 之前做；沒裝也無害
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("貓頭鷹小夥伴")
    from PySide6.QtGui import QIcon
    app.setWindowIcon(QIcon(str(APP / "claude_owl.ico")))
    from owl_ui import OwlApp
    ctrl = OwlApp(app)
    code = app.exec()
    ctrl.save()
    logging.getLogger("owl").info("貓頭鷹結束")
    return code


if __name__ == "__main__":
    # 安裝版（Setup.exe 裝的 ClaudeOwl.exe）用同一個程式兼當啟動器、語音工具、安裝步驟：看參數分派（見 owl_frozen.py）
    if len(sys.argv) > 1:
        import owl_frozen
        code = owl_frozen.dispatch(sys.argv[1:])
        if code is not None:
            sys.exit(code)
    sys.exit(main())
