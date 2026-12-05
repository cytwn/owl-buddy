"""啟動器：貓頭鷹已經在跑就什麼都不做；沒在跑就在背景叫起來，然後自己馬上結束。

呼叫者：mod（每個 Claude 工作階段開始時）、Windows「啟動」資料夾的捷徑（開機登入時）。
"""
import ctypes
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenMutexW.restype = ctypes.c_void_p
k32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
k32.CloseHandle.argtypes = [ctypes.c_void_p]

SYNCHRONIZE = 0x00100000
DETACHED = 0x00000008 | 0x00000200            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
BREAKAWAY = 0x01000000                        # CREATE_BREAKAWAY_FROM_JOB


def main() -> None:
    h = k32.OpenMutexW(SYNCHRONIZE, False, "Local\\ClaudeOwlMutex")
    if h:
        k32.CloseHandle(h)
        return
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    # 先試著脫離呼叫者的工作群組：叫醒貓頭鷹的 Claude 工作階段結束時，貓頭鷹才不會被一起關掉
    for flags in (DETACHED | BREAKAWAY, DETACHED):
        try:
            subprocess.Popen([str(pythonw), str(HERE / "owl.pyw")], cwd=str(HERE), creationflags=flags,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True)
            return
        except OSError:
            continue


if __name__ == "__main__":
    main()
