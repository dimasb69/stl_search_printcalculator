# src/stlhub/ui/views/vault_view.py — Bóveda/Configuración (spec 001, T18)
# RF-30: vista de credenciales de plataformas (bóveda, RF-21..RF-27).
# La UI solo emite peticiones (signals); guardar/probar vive en core y se
# conecta desde el arranque (RF-28: nada bloqueante en el hilo de Qt).
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

# Las 8 plataformas de la spec, presentadas en la UI (lista solo visual)
PLATFORM_NAMES = [
    "Thingiverse",
    "Printables",
    "Cults3D",
    "MyMiniFactory",
    "Creality Cloud",
    "MakerWorld",
    "Thangs",
    "MakerOnline",
]


class VaultView(QWidget):
    """Bóveda de credenciales + configuración (navegable, RF-30)."""

    save_requested = Signal(str, str)  # plataforma, secreto
    test_connection_requested = Signal(str, str)  # plataforma, secreto

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        heading = QLabel("Bóveda de credenciales")
        self.platform_combo = QComboBox()
        self.platform_combo.setEditable(True)
        self.platform_combo.addItems(PLATFORM_NAMES)

        self.secret_field = QLineEdit()
        self.secret_field.setEchoMode(QLineEdit.EchoMode.Password)
        self.secret_field.setPlaceholderText("Clave API / token / contraseña")

        self.save_button = QPushButton("Guardar credenciales")
        self.test_button = QPushButton("Probar conexión")
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)

        self.save_button.clicked.connect(
            lambda: self.save_requested.emit(self.platform(), self.secret())
        )
        self.test_button.clicked.connect(
            lambda: self.test_connection_requested.emit(self.platform(), self.secret())
        )

        root = QVBoxLayout(self)
        root.addWidget(heading)
        form = QHBoxLayout()
        form.addWidget(QLabel("Plataforma:"))
        form.addWidget(self.platform_combo)
        form.addWidget(QLabel("Secreto:"))
        form.addWidget(self.secret_field)
        root.addLayout(form)
        buttons = QHBoxLayout()
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.test_button)
        buttons.addStretch(1)
        root.addLayout(buttons)
        root.addWidget(self.status_label)
        root.addStretch(1)

    # ----- credenciales -----

    def platform(self) -> str:
        return self.platform_combo.currentText().strip()

    def set_platform(self, name: str) -> None:
        self.platform_combo.setCurrentText(name)

    def secret(self) -> str:
        return self.secret_field.text()

    def set_secret(self, value: str) -> None:
        self.secret_field.setText(value)

    def set_status(self, text: str) -> None:
        """Resultado visible de «probar conexión» o de guardar (RF-23/RF-24)."""
        self.status_label.setText(text)
