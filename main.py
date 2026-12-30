"""Entry point for ACD:RE Macro v0.1."""

from gui.app import MacroApp


def main() -> None:
    app = MacroApp()
    app.mainloop()


if __name__ == "__main__":
    main()
