# src/stlhub/ui/bridge.py — puente UI↔async con qasync (spec 001, T16)
# RF-28: la UI lanza corutinas (red/descargas) y recibe el resultado por
#        signals; el hilo de la interfaz NUNCA espera de forma síncrona.
# El bucle asyncio es el de Qt (qasync → ui/app.setup_loop), así que los
# callbacks y los signals se emiten en el hilo de la UI.
import asyncio
from collections.abc import Coroutine
from typing import Any

from PySide6.QtCore import QObject, Signal


class Bridge(QObject):
    """Puente entre la interfaz Qt y las corutinas asyncio.

    Uso desde la UI: `future = bridge.schedule(coruta)` → devuelve ya mismo;
    al terminar se emite `finished(resultado)` o `failed(excepción)`.
    """

    finished = Signal(object)  # resultado de la corutina
    failed = Signal(object)  # excepción lanzada por la corutina

    def schedule(
        self,
        coro: Coroutine[Any, Any, Any],
        *,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> asyncio.Future[Any]:
        """RF-28: lanza `coro` en el bucle Qt/qasync y devuelve YA (sin esperar).

        El futuro permite cancelar (búsqueda/descarga en curso) y propagar la
        excepción a quien esperaba; además, `finished`/`failed` notifican a la UI.
        """
        if loop is None:
            loop = asyncio.get_running_loop()
        future = asyncio.ensure_future(coro, loop=loop)
        future.add_done_callback(self._on_done)
        return future

    def _on_done(self, future: asyncio.Future[Any]) -> None:
        """Notifica a la UI por signal (solo al terminar; nunca bloquea)."""
        if future.cancelled():
            return  # cancelación gestionada por la UI: no es un error
        error = future.exception()
        if error is None:
            self.finished.emit(future.result())
        else:
            self.failed.emit(error)
