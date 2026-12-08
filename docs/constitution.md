# Constitución — STL-Hub Unified (stl_search_engine)

Principios innegociables. Toda spec, plan y tarea debe cumplirlos.

1. **Stack fijo**: Python 3.12 (pyenv, `python3.12` → 3.12.12) + PySide6/qasync (UI), httpx/gql/curl_cffi (red ligera), Pydantic (contratos), cryptography/keyring/platformdirs (seguridad), Nuitka (build). Prohibido añadir dependencias sin spec aprobada.
2. **La spec manda**: ningún comportamiento se implementa si no está en la spec activa; si falta una decisión, se detiene y se pregunta.
3. **Lógica separada de interfaz**: núcleo (adaptadores, red, descargas, bóveda) testeable sin Qt; la UI (PySide6) es una capa fina sobre un puente asíncrono (qasync).
4. **Tests como puerta**: todo código nuevo nace con tests en verde (pytest) antes de avanzar; la base se cubre desde el inicio.
5. **Datos y seguridad**: credenciales solo en el vault cifrado externo (`stlhub_vault.enc`) o keyring, nunca en código ni en claro; descargas en `/Descargas/{Plataforma}/{Modelo}/`.
6. **Idioma**: código e identificadores en inglés; documentación y UI en español.
