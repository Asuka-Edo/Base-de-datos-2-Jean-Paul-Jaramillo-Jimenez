"""Punto de entrada principal de la aplicación Políglota Multi-Agente."""

from ui.app_gui import AplicacionPoliglota


def main() -> None:
    app = AplicacionPoliglota()
    app.mainloop()


if __name__ == "__main__":
    main()
