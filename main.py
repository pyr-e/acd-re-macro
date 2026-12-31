"""Entry point for ACD:RE Macro v0.4."""

import ctypes

from gui.app import MacroApp

_SINGLE_INSTANCE_MUTEX = "Global\\ACDRE_Macro_SingleInstance_Mutex"
_ERROR_ALREADY_EXISTS = 183


def main() -> None:
    kernel32 = ctypes.windll.kernel32
    mutex = kernel32.CreateMutexW(None, False, _SINGLE_INSTANCE_MUTEX)
    if mutex and kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
        ctypes.windll.user32.MessageBoxW(
            None,
            "ACD:RE Macro is already running.",
            "ACD:RE Macro",
            0x40,  # MB_ICONINFORMATION
        )
        kernel32.CloseHandle(mutex)
        return

    try:
        app = MacroApp()
        app.mainloop()
    finally:
        if mutex:
            kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    main()
