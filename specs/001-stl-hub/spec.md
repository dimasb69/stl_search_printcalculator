# Spec 001 — STL-Hub Unified (buscador unificado de modelos 3D)

Estado: aprobada (revisión QA aplicada + cambio de alcance: 8 plataformas; duda .zip resuelta; **cambio C3 aplicado, pendiente de aprobación**; **cambio C4 aplicado (RF-40…RF-42), pendiente de aprobación**; **cambio C5 aplicado (RF-43…RF-46 + enmienda mínima a RF-8), pendiente de aprobación**; **cambio C6 aplicado (RF-47…RF-63: calculadora de precios de impresión), pendiente de aprobación**; **enmienda C6a aplicada (RF-49 scroll permitido, RF-63 USD por defecto + símbolo `$`), pendiente de aprobación**; **cambio C8 aplicado (baja del flujo de descargas y de RF-25 + ventana de ampliación de miniaturas con zoom), pendiente de aprobación**)

## Contexto y objetivo
STL-Hub Unified es una app de escritorio que busca, pagina y previsualiza (miniatura) modelos 3D (`.stl`, `.3mf`, `.zip`) de forma unificada desde **8 repositorios** (Thingiverse, Printables, Cults3D, MyMiniFactory, Creality Cloud, MakerWorld, Thangs, MakerOnline), **sin navegadores pesados** (red ligera: `httpx`/`gql`/`curl_cffi`). Resuelve el coste de abrir varios sitios manualmente, con un adaptador por plataforma (autenticado / invitado / auto-omitir) y un bóveda de credenciales cifrado externo; cada resultado se abre en la página pública del diseño (C5) y su miniatura puede ampliarse en una ventana aparte con zoom (C8).

## Usuarios / actores
- **Usuario final**: busca, filtra y previsualiza (miniatura) modelos; gestiona credenciales.
- **Plataformas (8 repositorios)**: fuentes de datos que los adaptadores consultan.
- **Sistema operativo**: provee el tema nativo y el llavero (`keyring`).

## Historias de usuario
- H1: Como usuario quiero buscar un modelo y ver resultados unificados de todas las plataformas activas para no visitar cada sitio.
- H2: Como usuario quiero configurar credenciales por plataforma para acceder a búsquedas que requieren cuenta.
- H3: Como usuario quiero ampliar la miniatura de un resultado en una ventana aparte con zoom para revisar el modelo antes de abrir su página.
- H4: Como usuario quiero que las credenciales queden cifradas para no exponerlas.
- H5: Como usuario quiero que una plataforma no configurada o no soportada no rompa la búsqueda para seguir usando las demás.

## Plataformas soportadas (capacidad por adaptador)
Cada adaptador declara su capacidad (requiere-auth / permite-invitado). Modo **mejor esfuerzo**: si una plataforma no opera (fallo, auth no configurada, cambio de API), se auto-omite sin romper la app.

| Plataforma | Modo por defecto | Confianza |
|---|---|---|
| Thingiverse | Invitado (+token de desarrollador en bóveda, C3) | Media-alta |
| Printables | Invitado (+auth opcional) | Alta |
| MyMiniFactory | Invitado (+auth opcional) | Media |
| Cults3D | Requiere auth | Media (best-effort) |
| Creality Cloud | Requiere auth | Media-alta |
| MakerWorld | Invitado con límite (≈5) → auth recomendada | Alta |
| Thangs | Búsqueda invitado | Media |
| MakerOnline | Mejor esfuerzo | Baja (best-effort) |

## Requisitos funcionales (criterios de aceptación en EARS)

**Adaptador y modos por plataforma**
- RF-1: EL SISTEMA expone un `BaseRepositoryAdapter` con tres modos por plataforma: autenticado, invitado y auto-omisión.
- RF-2: CADA adaptador declara su capacidad (`requiere_auth` / `permite_invitado`) y el sistema la usa para elegir el modo.
- RF-3: CUANDO existen credenciales para una plataforma, EL SISTEMA opera en modo autenticado para buscar.
- RF-4: CUANDO no hay credenciales y la capacidad del adaptador permite operar de forma anónima, EL SISTEMA opera en modo invitado.
- RF-5: CUANDO una plataforma requiere autenticación obligatoria y no hay credenciales configuradas, EL SISTEMA la omite automáticamente sin error y lo notifica en la barra de estado.

**Búsqueda unificada**
- RF-6: CUANDO el usuario envía un término de búsqueda, EL SISTEMA consulta en paralelo las plataformas activas (las filtradas/levantadas).
- RF-7: SI una plataforma no responde o limita la tasa, ENTONCES EL SISTEMA la omite, continúa con las demás y notifica en la barra de estado.
- RF-8: EL SISTEMA normaliza los resultados de cada plataforma a un modelo único con los campos: `id`, `title`, `author`, `platform`, `thumbnail`, `download_url`, `page_url`, `license`, `formats`, `published_at`, `download_count`.
- RF-9: EL SISTEMA fusiona los resultados de todas las plataformas en una sola lista ordenada y la pagina en el cliente (p. ej. 24 por página).
- RF-10: EL SISTEMA permite filtrar los resultados por plataforma activa.
- RF-11: SI una búsqueda no devuelve resultados, ENTONCES EL SISTEMA muestra un mensaje de «sin resultados».

**Explorador y miniaturas**
- RF-12: EL SISTEMA muestra una cuadrícula paginada de tarjetas con miniatura, título, autor y plataforma.
- RF-13: EL SISTEMA almacena las miniaturas en una caché local (directorio de caché de `platformdirs`, con límite de tamaño configurable) para no volver a descargarlas; la caché solo reduce tráfico y **no** habilita uso sin conexión.

**Bóveda, credenciales y configuración**
- RF-21: EL SISTEMA persiste credenciales y API keys únicamente en el vault cifrado externo (`stlhub_vault.enc`) o en el llavero del SO (`keyring`), nunca en claro ni embebidas en el código.
- RF-22: CUANDO el usuario introduce o edita credenciales, EL SISTEMA las cifra antes de persistirlas.
- RF-23: CUANDO el usuario pulsa «probar conexión», EL SISTEMA verifica las credenciales según la capacidad declarada de cada adaptador (autenticación real o llamada ligera a la API).
- RF-24: SI las credenciales probadas son inválidas o han caducado, ENTONCES EL SISTEMA muestra un error, no las guarda como válidas y pide re-ingresarlas.
- RF-26: DONDE el vault usa contraseña maestra, EL SISTEMA la solicita al iniciar; DONDE usa `keyring`, EL SISTEMA la obtiene del llavero del SO; SI el SO no ofrece llavero, ENTONCES EL SISTEMA recurre a la contraseña maestra.
- RF-27: EL SISTEMA cifra las credenciales antes de persistirlas y nunca las registra en logs ni las muestra en claro.

**Interfaz y asíncrono**
- RF-28: EL SISTEMA ejecuta la red sin bloquear el hilo de la interfaz (puente `qasync`).
- RF-29: EL SISTEMA respeta el tema nativo del sistema operativo (claro/oscuro y controles nativos).
- RF-30: EL SISTEMA ofrece dos vistas: Explorador unificado y Bóveda/Configuración.

**Errores y conexión**
- RF-31: SI no hay conexión a internet, ENTONCES EL SISTEMA muestra un estado de error y no permite operar (la app requiere conexión).
- RF-32: EL SISTEMA degrada de forma controlada ante errores de red, mostrando un mensaje claro sin finalizar inesperadamente.

**Entrega**
- RF-33: EL SISTEMA se compila con `Nuitka` (`--standalone --onefile`) dejando código y recursos dentro del ejecutable.
- RF-34: EL SISTEMA usa exclusivamente `httpx`/`gql`/`curl_cffi` para la red, sin Playwright ni procesos de navegador externos.

**Autenticación honesta (cambio C3)**
- RF-37: EL SISTEMA admite el token de desarrollador de Thingiverse (campo `token` de `Credentials`) como credencial para operar la API de Thingiverse en modo autenticado.
- RF-38: CUANDO el usuario introduce el token de desarrollador de Thingiverse, EL SISTEMA verifica que la API de Thingiverse lo acepta (RF-23) antes de guardarlo en la bóveda.
- RF-39: SI Thangs responde 401 (turnstile) o MakerOnline devuelve `code:11111`, ENTONCES EL SISTEMA omite cada plataforma notificando su motivo real y continúa con el resto de resultados.

**Alcanzabilidad de la paginación y miniaturas en producción (cambio C4)**
- RF-40: MIENTRAS el contenido de la cuadrícula exceda el área visible de la ventana, EL SISTEMA permite desplazar el Explorador para hacer alcanzables los controles de paginación (RF-12, RF-9).
- RF-41: CUANDO una búsqueda devuelve una página de resultados, EL SISTEMA descarga en segundo plano las miniaturas de esa página que falten en la caché local y las guarda en ella (RF-13, RF-28).
- RF-42: SI la descarga de una miniatura falla o su contenido no es una imagen válida, ENTONCES EL SISTEMA muestra el marcador de posición en esa tarjeta y continúa mostrando el resto de la vista sin errores (RF-32).

**Enlace a la página pública del diseño por tarjeta (cambio C5)**
- RF-43: EL SISTEMA expone en cada resultado normalizado la URL de la página pública del diseño (`page_url`) cuando la plataforma la conoce, y la deja vacía cuando no la conoce.
- RF-44: EL SISTEMA muestra bajo el contenido de cada tarjeta un control de icono de enlace a la página del diseño solo cuando `page_url` no está vacía.
- RF-45: CUANDO el usuario activa el icono de enlace de una tarjeta, EL SISTEMA abre `page_url` en el navegador del sistema por defecto.
- RF-46: SI el navegador del sistema no abre la URL (sin navegador disponible, URL rechazada por el sistema operativo u otro fallo), ENTONCES EL SISTEMA muestra un mensaje en español en la barra de estado y la vista y la tarjeta siguen operativas (RF-32).

**Calculadora de precios de impresión (cambio C6)**
Ventana aparte abierta desde un botón de la ventana principal, con las fórmulas de la calculadora de precio de impresión 3D de Prusa (fuente citada en «Registro de cambios»). **No reestructura la UI existente**: RF-12 y RF-30 siguen intactos — el botón **no** añade una cuarta vista a la pila de navegación, abre una ventana independiente.
- RF-47: CUANDO el usuario pulsa el botón «Calculadora» de la barra de navegación de la ventana principal, EL SISTEMA abre una ventana independiente con la calculadora de precios.
- RF-48: EL SISTEMA distribuye los campos de entrada de la calculadora en dos columnas.
- RF-49: MIENTRAS la ventana de la calculadora esté en su tamaño mínimo de 1100×720 píxeles, EL SISTEMA permite desplazar su contenido para alcanzar todos los campos y todos los resultados.
- RF-50: CUANDO el usuario modifica cualquier campo de la calculadora, EL SISTEMA recalcula y actualiza los importes mostrados.
- RF-51: EL SISTEMA convierte el tiempo introducido en horas decimales (horas + minutos ÷ 60) y lo multiplica por el número de copias, con un mínimo de 1 copia.
- RF-52: EL SISTEMA calcula el coste de filamento como precio de la bobina ÷ peso de la bobina × peso del modelo × copias (RF-51) × (1 + margen ÷ 100).
- RF-53: EL SISTEMA calcula el coste de electricidad como tiempo en horas (RF-51) × potencia en vatios ÷ 1000 × precio de la energía por kWh.
- RF-54: EL SISTEMA calcula el coste de mano de obra como tiempo de preparación en minutos ÷ 60 × tarifa de preparación por hora + tiempo de postproceso en minutos ÷ 60 × tarifa de postproceso por hora.
- RF-55: EL SISTEMA calcula el coste de máquina como precio de la impresora × (1 + reparaciones ÷ 100) ÷ (años × 365 × horas de uso diario) × tiempo en horas (RF-51).
- RF-56: EL SISTEMA calcula el precio final como (filamento + electricidad + mano de obra + máquina + otros costes) × (1 + IVA ÷ 100).
- RF-57: DONDE el usuario desactiva una sección opcional (electricidad, mano de obra o máquina), EL SISTEMA excluye su coste del precio final.
- RF-58: CUANDO el usuario cierra la ventana de la calculadora, EL SISTEMA guarda sus campos de entrada en la configuración existente, sin secretos.
- RF-59: CUANDO el usuario abre la ventana de la calculadora, EL SISTEMA restaura los valores guardados previamente en la configuración.
- RF-60: SI un campo numérico está vacío o no es numérico, ENTONCES EL SISTEMA lo computa como 0 y continúa el cálculo sin interrumpir la ventana (RF-32).
- RF-61: SI el precio o el peso de la bobina hacen que el coste de filamento no sea un número finito (división por cero), ENTONCES EL SISTEMA muestra un mensaje en español y no muestra un importe inválido (RF-32).
- RF-62: SI un campo numérico recibe un valor negativo, ENTONCES EL SISTEMA muestra un mensaje en español y lo computa como 0 (RF-32).
- RF-63: EL SISTEMA muestra cada importe con el código de la moneda elegida por el usuario (USD, EUR, GBP o CZK) y, cuando esa moneda es USD — la moneda por defecto —, también con el símbolo `$`, sin convertir valores ni modificar los campos introducidos.

**Ampliación de miniaturas con zoom (cambio C8)**
Ventana aparte abierta al pulsar la miniatura de una tarjeta del Explorador (mismo patrón «ventana aparte» que la calculadora, C6): **no** añade vista a la pila de navegación (RF-30) y **no** cambia la cuadrícula (RF-12).
- RF-64: CUANDO el usuario pulsa la miniatura de una tarjeta del Explorador, EL SISTEMA abre una ventana aparte que muestra esa imagen ampliada al mayor tamaño posible dentro de la ventana, conservando su proporción.
- RF-65: MIENTRAS la ventana de ampliación esté abierta, EL SISTEMA permite acercar y alejar la imagen con la rueda del ratón.
- RF-66: MIENTRAS la ventana de ampliación esté abierta, EL SISTEMA permite desplazar la imagen arrastrándola con el ratón.
- RF-67: CUANDO el usuario pulsa la tecla Escape o el botón de cerrar de la ventana de ampliación, EL SISTEMA cierra esa ventana y la vista Explorador queda operativa (RF-12, RF-32).

## Requisitos no funcionales
- **Plataformas**: Linux (entorno principal), Windows (VM), macOS (preparado, sin compilar en esta iteración).
- **Red ligera**: `httpx` (async), `gql` (GraphQL), `curl_cffi` (firma TLS de navegador, solo para evitar detección; **siempre** verifica certificados).
- **Rendimiento**: búsquedas en paralelo; la interfaz nunca se bloquea.
- **Seguridad**: vault cifrado externo con `cryptography` (Fernet/AES+HMAC) y derivación PBKDF2HMAC/Argon2; llavero nativo vía `keyring`; ningún secreto en el binario ni en claro.
- **Privacidad**: las credenciales permanecen locales (vault/keyring) y no se transmiten salvo a su plataforma.
- **Compilación**: binario con `Nuitka` (`--standalone --onefile`), con código y recursos dentro del ejecutable.
- **Idioma**: interfaz y documentación en español; código e identificadores en inglés.
- **Tests**: `pytest` (núcleo) + demo manual (UI/build).
- **Calculadora (C6)**: núcleo de cálculo **puro sin Qt** (constitución nº 3), testeable con `pytest`; **sin peticiones de red** (RF-34 intacto); **sin dependencias nuevas** (solo PySide6/Pydantic ya presentes); importes, mensajes y interfaz en español.
- **Ampliación de miniaturas (C8)**: ventana aparte que usa la miniatura ya guardada en la caché local (RF-13) **sin peticiones de red nuevas** (RF-34); **sin dependencias nuevas** (solo PySide6 ya presente); testeable offscreen con `QT_QPA_PLATFORM=offscreen`.

## Casos límite
- Plataforma sin credenciales que exige cuenta → auto-omisión notificada (RF-5).
- Rate-limit o fallo de una plataforma → omisión y continuación (RF-7); rate-limit global (todas fallan) → mensaje claro.
- Sin conexión → estado de error, sin operación útil (RF-31).
- Credenciales inválidas o caducadas → error y re-ingreso (RF-24).
- Vault bloqueado, contraseña incorrecta o **corrupto** → mensaje claro, sin descifrar parcialmente; se puede recrear el vault.
- Miniatura no disponible → marcador de posición.
- Búsqueda sin resultados → mensaje (RF-11).
- Los repositorios cambian APIs o limitan acceso → degradación controlada (RF-7, RF-32).
- Thingiverse sin token configurado → la API responde `401 NO_TOKEN_PROVIDED` → auto-omisión notificada (RF-5, RF-37).
- Token de Thingiverse inválido o caducado → no se guarda como válido y se pide re-ingresar (RF-23, RF-24, RF-38).
- Thangs (401/turnstile) o MakerOnline (`code:11111`) sin datos utilizables → omisión con el motivo real; el resto de resultados queda intacto (RF-39).
- Ventana reducida (p. ej. 1100×720) con la cuadrícula más alta que el área visible → los controles de paginación siguen alcanzables por desplazamiento (RF-40).
- Miniatura cuya descarga falla (404, timeout, red caída) o cuyo contenido no es una imagen válida → marcador de posición en esa tarjeta; búsqueda, resto de tarjetas y paginación siguen operativos (RF-41, RF-42).
- Tarjeta cuya plataforma no expone (o cuyo patrón de URL aún no se ha verificado en vivo) la página del diseño → `page_url` vacía → **sin icono de enlace**; nunca un enlace roto ni un control que prometa lo que no hay (RF-43, RF-44).
- Pulso del icono con el navegador del sistema no disponible o con una URL que el sistema operativo rechaza → mensaje en español en la barra de estado; la vista, la cuadrícula y la paginación siguen operativas (RF-46, RF-32).
- La apertura delega en el navegador externo del sistema: la aplicación no realiza ninguna petición de red por ello ni bloquea el hilo de la interfaz (RF-28, RF-34).
- Printables: hoy `download_url` **es** la página del modelo (la búsqueda no expone el fichero); con C5 el enlace de la tarjeta es `page_url` (RF-43) y `download_url` se conserva en el modelo normalizado (RF-8) sin usarse para descargas (C8).
- Cults3D y Creality Cloud se auto-omiten sin credenciales (RF-5) y MakerOnline queda siempre omitida (RF-39) → sus tarjetas solo aparecen si obtienen resultados y, sin `page_url` verificada, sin icono (RF-44).
- Campos de la calculadora borrados hasta quedar vacíos (o con texto no numérico) → computan como 0 y el cálculo continúa (RF-60); todos los campos en 0 → precio final 0 sin errores.
- Peso de la bobina en 0 (o cualquier operación cuyo resultado no sea finito) → división por cero: mensaje en español y nunca «Infinity»/«NaN» en pantalla (RF-61).
- Valor negativo en cualquier campo numérico → mensaje en español y 0 en el cálculo; la ventana sigue operativa (RF-62, RF-32).
- Minutos de impresión ≥ 60 o copias < 1 → normalización sin perder tiempo ni material (60 min = 1 h; mínimo 1 copia) (RF-51).
- Secciones opcionales (electricidad, mano de obra, máquina) desactivadas → su coste queda fuera del precio final (RF-57).
- Ventana intentada reducirse por debajo de 1100×720 → conserva su tamaño mínimo y su contenido sigue alcanzable desplazándolo (RF-49).
- Pantalla del sistema operativo menor que 1100×720 → la ventana conserva su mínimo y el usuario puede moverla; no hay layout adaptativo (fuera de alcance).
- `config.json` existente corrupto → la calculadora se abre con valores por defecto y el aviso de configuración ya previsto llega por la barra de estado (RF-32); ningún arranque inesperado.
- Cambiar de moneda → solo cambia la etiqueta de los importes; no convierte ni pisa los valores introducidos (RF-63).
- Tarjeta que muestra el marcador «Sin miniatura» (sin imagen en caché o imagen inválida) → al pulsar su miniatura no se abre ninguna ventana de ampliación y el Explorador sigue operativo (RF-12, RF-32).
- La ventana de ampliación usa la miniatura ya guardada en la caché local (RF-13): **no realiza peticiones de red nuevas** (RF-34).
- Miniatura con proporción distinta de la ventana → se amplía al mayor tamaño posible **conservando su proporción** (nunca se deforma).
- Escape o el botón de cerrar → la ventana de ampliación se cierra; la cuadrícula, la paginación y el resto del Explorador siguen intactos (RF-12, RF-40).
- Pulsar la miniatura de otra tarjeta con la ventana de ampliación ya abierta → la ventana muestra la nueva imagen (una sola instancia, como la calculadora, RF-47).

## Fuera de alcance
- Render 3D real del modelo (solo miniatura del repositorio).
- Compilación de paquete `.app` en macOS (solo preparado).
- Modo sin conexión (la app requiere conexión).
- Plataformas adicionales a las 8 soportadas.
- Registro/creación de cuentas en los repositorios (solo credenciales existentes del usuario).
- `bambulab.com` como fuente (se usa MakerWorld, su repositorio).
- Cookies de sesión de Thingiverse (o de cualquier plataforma): **solo tokens/API keys oficiales**; no se guardan cookies ni se automatiza el inicio de sesión (caducan, CSRF).
- Scraping agresivo para forzar Thangs (turnstile) o MakerOnline (servidor roto): permanecen en auto-omisión honesta (RF-39).
- Circunvalar Cloudflare/turnstile en Cults3D o Creality Cloud: siguen el skip de RF-5 por diseño.
- Precarga de miniaturas de páginas no visitadas: solo se descargan las de la página visible (RF-41).
- Descarga de miniaturas antes de que el usuario lance una búsqueda: el arranque no descarga nada.
- Re-scrapear o volver a consultar las páginas de los modelos para obtener su URL: solo se usa lo que la búsqueda ya expone o un patrón de URL de página verificado en vivo (RF-43).
- Navegador embebido dentro de la aplicación (sin WebEngine ni procesos de navegador, RF-34): la página se abre en el navegador del sistema (RF-45).
- Forzar un icono de enlace en plataformas cuya URL de página no esté verificada: el control queda oculto con la misma honestidad que la auto-omisión (RF-5, RF-39, RF-44).
- **C8**: cualquier funcionalidad de descarga de ficheros desde la aplicación (botón «Descargar», cola y gestor de descargas, guardado en disco, validación de malla con `trimesh`) y el selector «Ruta de descargas» (RF-25): eliminada; no se reintroduce en esta iteración.
- **C8**: render 3D, recorte o descarga de la imagen ampliada: la ventana de ampliación solo muestra la miniatura del repositorio ya cacheada.
- **Calculadora (C6)**: subida de `.gcode`/`.bgcode` para rellenar tiempo, peso y tipo de filamento (la fuente lo ofrece; aquí la entrada es manual).
- **Calculadora (C6)**: enlace para compartir el resultado (`#calc=`) y resumen imprimible.
- **Calculadora (C6)**: selector de tipo de filamento con precios precargados (el usuario introduce precio y peso directamente) y nombre del trabajo (solo sirve para imprimir/compartir).
- **Calculadora (C6)**: varias líneas de «otros costes» (la fuente admite hasta 20; aquí un único campo «Otros costes») y conversión de divisas (la moneda solo etiqueta los importes).
- **Calculadora (C6)**: costes que la fuente no contempla — envío, embalaje, piezas de repuesto más allá del porcentaje de reparación e impresión con resina (no se inventan fórmulas).
- **Calculadora (C6)**: cualquier petición de red desde la calculadora (RF-34), simulación de G-code, estimación de tiempo desde el modelo, conexión con la impresora y recomendación de parámetros de impresión.
- **Calculadora (C6)**: layout adaptativo para pantallas menores que 1100×720.

## Criterios de finalización
- Todos los RF verificados: unitarios/de integración con `pytest` (núcleo) y demo manual (UI, build, navegador).
- Demo: búsqueda unificada con resultados de las plataformas configuradas y auto-omisión de las no configuradas/no soportadas.
- Demo: vault cifrado (contraseña maestra o `keyring`) y «probar conexión» por plataforma.
- Demo (C3): Thingiverse operando en modo autenticado con token de desarrollador guardado en la bóveda.
- Demo (C4): en la ventana real de 1100×720, la paginación se alcanza por desplazamiento y una búsqueda en vivo muestra miniaturas reales (o marcador) en las tarjetas de la página visible.
- Demo (C5): en una búsqueda con resultados, las tarjetas cuyo modelo tiene `page_url` muestran el icono de enlace bajo su contenido y al pulsarlo se abre la ficha pública del diseño en el navegador del sistema; las tarjetas sin `page_url` no muestran icono; si el sistema no abre nada, aparece un mensaje en español en la barra de estado sin romper la vista.
- Demo (C6): desde la ventana principal se abre la calculadora con el botón; en 1100×720 los campos y todos los resultados se alcanzan en dos columnas, desplazando el contenido si hace falta; al cambiar valores, cerrar y reabrir la ventana, los valores introducidos siguen ahí; y los subtotales coinciden con un caso verificado de la fuente (p. ej. material: 24.99 ÷ 1000 × 6.27 × 1.20 ≈ 0.19 USD), mostrados con el símbolo `$` por defecto.
- Demo (C8): en una búsqueda con resultados, al pulsar la miniatura de una tarjeta se abre una ventana aparte con la imagen ampliada al mayor tamaño posible; la rueda del ratón acerca y aleja, el arrastre desplaza la imagen, Escape o el botón de cerrar cierra la ventana y el Explorador queda intacto; una tarjeta con marcador no abre ventana; todo sin peticiones de red nuevas.
- Build de escritorio con `Nuitka` en Linux.
- `ruff check` sin errores y `pytest -q` en verde.

## Dudas abiertas
- `[RESUELTO 2026-12-11 (C8): descargas eliminadas]` (antes RF-35/RF-36): con el flujo de descargas fuera de la aplicación (vista Gestor, botones «Descargar» y cola fuera), la duda del endpoint de descarga de MyMiniFactory/MakerWorld **queda sin objeto**; no se sondea nada.
- `[NECESITA ACLARACIÓN: patrones de URL de página por sondear en vivo]` (RF-43/RF-44): solo Printables expone hoy la página del modelo (dentro de `download_url`), MyMiniFactory la trae en `absolute_url` y la descarta, y MakerWorld puede derivarla de `id`+`slug` (patrón que ya fue su `download_url`); Thingiverse, Thangs, Cults3D, Creality Cloud y MakerOnline **no la tienen en su contrato de búsqueda** (evidencia: `thingiverse.py`, `thangs.py`, `cults3d.py`, `crealitycloud.py`, `makeronline.py` usan solo la URL de fichero). Sus patrones se sondean en vivo en plan/tareas (sin inventar URLs); no verificarse → `page_url` vacía y control oculto (RF-44).
- `[RESUELTO 2026-12-08 (enmienda C6a): valores por defecto iniciales de la calculadora]` (RF-47…RF-63): la fuente trae variantes **literales por moneda** — USD (bobina 24.99/1000 g, energía 0.12 USD/kWh, 20 USD/h, impresora 750 USD) y EUR (29.99/1000 g, 0.2 EUR/kWh, 15 EUR/h, impresora 780 EUR), entre otros —; **decisión del usuario: moneda inicial `USD`** (antes se proponía EUR) con la variante literal de USD de la fuente y los importes mostrados con el símbolo `$` (RF-63). El resto de fórmulas y constantes del C6 **no** tiene dudas: todas proceden de la fuente citada en «Registro de cambios».
- `[RESUELTO 2026-12-11 (C8): RF-25 eliminada]` (antes selector «Ruta de descargas»): con el flujo de descargas fuera de la aplicación, la ruta de descargas queda sin consumidor; el usuario aprobó **bajar también RF-25** → el ajuste desaparece de la Bóveda/Configuración y no se reintroduce en esta iteración.
- `[NECESITA ACLARACIÓN: destino de download_url (RF-8)]`: con las descargas fuera, el campo `download_url` del modelo normalizado no tiene ningún consumidor en la UI; **propuesta: conservarlo en RF-8** (dato inofensivo; eliminarlo obligaría a enmendar los 8 adaptadores y decenas de tests). Decisión de limpieza para una fase posterior.
- `[RESUELTO 2026-12-11 (C8): trimesh se retira de requirements.txt]`: con RF-19/RF-20 fuera, `trimesh` queda sin uso en el código; el usuario decidió **retirarlo** en la implementación de C8 (la spec ya no lo exige). El único test que lo exigía (`tests/test_environment.py::test_requirements_contains_declared_stack`) se ajusta en la fase de tareas; retirar la dependencia no requiere enmienda de spec porque C8 ya la dejó sin requisito.
- `[NECESITA ACLARACIÓN: comportamientos propuestos del zoom]` (RF-64…RF-67): se proponen sin imagen **no se abre** ventana, **una sola instancia** de la ventana de ampliación (muestra la última miniatura pulsada, como la calculadora) y límites de zoom **sin fijar** en spec; si alguno no encaja con lo que quieres, se corrige en esta misma enmienda antes de aprobar.
- Ninguna otra.

## Registro de cambios
- C1 (2026-11-16): cableado UI↔núcleo (T22) — sin cambios de RF.
- C2 (2026-11-16): descargas end-to-end con resolución de fichero real en Printables (T23) — sin cambios de RF.
- C3 (2026-11-17, **pendiente de aprobación**): descarga real en MyMiniFactory y MakerWorld (RF-35, RF-36), token de desarrollador de Thingiverse en la bóveda (RF-37, RF-38) y auto-omisión honesta de Thangs/MakerOnline (RF-39). Solo tokens/API keys oficiales: cookies de sesión y scraping agresivo quedan fuera de alcance.
- C4 (2026-12-03, **pendiente de aprobación**): alcanzabilidad de la paginación por desplazamiento (RF-40) y miniaturas en producción: descarga asíncrona a la caché tras cada búsqueda (RF-41) con degradación a marcador (RF-42). Detectado al probar el build con diagnóstico en vivo: la cuadrícula (1524 px en una ventana de 720 px) empuja los controles de paginación fuera de la pantalla porque `ExplorerView` no usa área de desplazamiento, y `fetch_thumbnail` no se invoca nunca desde la aplicación (`run()` construye la ventana sin caché → 0/24 miniaturas). **Naturaleza**: RF-12/RF-13 ya exigían «cuadrícula paginada» y «tarjetas con miniatura» (el QUÉ existía); los RF-40…42 lo hacen verificable sin reescribir los RF aprobados. Sin cambios de dependencias. Al implementar: ampliar `tests/test_rf_coverage.py` (rango y mapa) hasta RF-42.
- C5 (2026-12-05, **pendiente de aprobación**): icono de enlace a la **página pública del diseño** debajo de cada tarjeta del Explorador («cada diseño tenga su enlace a su sitio», distinto de «Descargar», que baja el fichero). **Naturaleza**: RF-12 **no se enmienda** (regla 1 RF = 1 frase): el enlace a la página es un comportamiento nuevo y distinto del botón de descarga, y además exige un campo de datos que hoy no existe → **RF-43** (expone `page_url`, vacía si la plataforma no la conoce), **RF-44** (icono bajo la tarjeta solo con `page_url` no vacía), **RF-45** (apertura en el navegador del sistema) y **RF-46** (fallo de apertura → mensaje en español sin romper la vista, RF-32). **Enmienda mínima a RF-8**: se añade `page_url` a la lista de campos normalizados (los demás campos intactos). **Inspección de código (evidencia, no supuestos)**: `Model3D` no tiene URL de página (solo `thumbnail` y `download_url`); Printables la mete hoy en `download_url` (`printables.py`), MyMiniFactory la recibe en `absolute_url` y la descarta (`test_guest_adapters.py` fixture), MakerWorld puede derivarla de `id`+`slug` (antes era su `download_url`), y Thingiverse/Thangs/Cults3D/Creality Cloud/MakerOnline solo manejan URL de fichero → hará falta tocar adaptadores, con sondeo en vivo de patrones (duda abierta) y control oculto donde no se verifique. **Fuera de alcance**: re-scrapear páginas, navegador embebido (RF-34), forzar enlaces no verificados y tocar el botón «Descargar». **Sin dependencias nuevas** (abrir = `QDesktopServices` de Qt, ya disponible; decisión de UI en el plan; núcleo `core/` sigue sin Qt salvo si `page_url` se rellena en adaptadores, que es puro dato). Al implementar: ampliar `tests/test_rf_coverage.py` (rango y mapa) hasta RF-46.
- C6 (2026-12-07, **pendiente de aprobación**): **ventana independiente de calculadora de precios de impresión 3D** abierta desde un botón de la ventana principal, con las fórmulas de la calculadora de Prusa extraídas con rigor de ingeniería. **Naturaleza**: comportamiento nuevo → **RF-47…RF-63**; **RF-12 y RF-30 intactos** (regla 1 RF = 1 frase): el botón **no** añade una cuarta vista a la pila `QStackedWidget` — abre una ventana aparte, que es justo lo que pidió el usuario («una ventana que se abra con un botón… para no dañar la UI principal»). **Fuente (descargada el 2026-12-07, tres capas)**: **(A)** la página `https://blog.prusa3d.com/es/calculadora-precio-impresion_38905/` → campos, unidades y valores por defecto **literales**: tiempo `h Min.`, peso `g`, copias («Multiplica el tiempo de impresión y los costes de material»), bobina `24.99 USD` / `1000 g`, margen `20 %` («agregar un margen (en porcentaje) al precio de tu material»), energía `100 W` («alrededor de 100W») / `0.12 USD/kWh`, mano de obra `20 USD por hora` (preparación y postproceso), impresora `750 USD`, retorno `2 años`, uso diario `6 h`, reparaciones `5 %`, `IVA 0 %`; secciones marcadas «Opcional» (electricidad y máquina apagadas por defecto); **(B)** el blog enlazado `https://blog.prusa3d.com/how-to-calculate-printing-costs_38650/` → fórmulas **literales**: «Material cost = filament price / filament weight (g) * model weight (g)» y «3D printer operation costs = Printer price / required investment return time (h) * print time (h)», con «Electricity cost = negligible» (el blog la descarta; la calculadora sí la cobra → se incluye como sección opcional) y el margen en su ejemplo «30% of the material»; **(C)** el **script propio de la página** (`/p/_astro/PriceCalculator.BcC347vc.js`, función `p` — es la calculadora real) → fórmulas exactas: `tiempo_h = (h + min/60) × max(1, copias)`; `filamento = precio_bobina/peso_bobina × peso × copias × (1 + margen/100)`; `electricidad = tiempo_h × precio_kWh × W / 1000`; `mano_de_obra = prep_min/60 × tarifa + post_min/60 × tarifa`; `máquina = precio_impresora × (1 + reparaciones/100) ÷ (años × 365 × 24) × (24/uso_diario) × tiempo_h`; `otros = suma de líneas`; `precio_final = (Σ secciones) × (1 + IVA/100)`; más `Number.isFinite(x) ? x : 0` (no finito → 0) y variantes por moneda USD/EUR/GBP/CZK. **Verificación de ingeniería (ordens de magnitud)**: material del blog `24.99/1000 × 6.27 = 0.157` ≈ «0.15 USD» literal; electricidad `150 W × 1.267 h × 0.09 = 0.017` < «0.023 USD» literal; mano de obra `5 min × 9.50/60 = 0.79` ≈ «0.8 USD» literal; máquina con los defaults de la fuente `750 × 1.05 ÷ (2 × 365 × 6) = 0.180 USD/h` frente a «0.21 USD/h» del blog (misma orden, precio distinto de impresora). **Interpretación propia (marcada, no literal)**: (i) la fórmula de máquina de la calculadora es algebraicamente equivalente a `precio × (1 + rep%) ÷ (años × 365 × uso_diario) × tiempo`; (ii) el blog amortiza en horas de calendario (4392 h) mientras la calculadora usa horas efectivas de uso diario → **manda la calculadora** (script de la página) y así se documenta. **Lo que NO está en la fuente no se inventa**: envío/embalaje, impresión con resina, coste de fallos aparte del margen, conversión de divisas, gcode → fuera de alcance. **Dos columnas sin scroll (con números)**: 20 campos ÷ 2 columnas = 10 filas × ~28 px (fila de `QFormLayout`) + 3 encabezados × 26 px + 3 subtotales × 22 px ≈ **424 px** por columna + barra de precio final ~48 px + márgenes 32 px ≈ **504 px < 688 px disponibles** (720 − márgenes) en una ventana mínima 1100×720 → **cabe sin `QScrollArea`**; en ancho, 2 columnas de ~520 px con etiqueta ~160 px, holgado. **Botón**: en la barra de navegación de `MainWindow` (`_nav_buttons`, hoy 3 botones + `addStretch(1)`, `app.py:172-182`), **tras** el estiramiento y fuera del grupo de las tres vistas → RF-30 intacto; alternativas descartadas: botón en `ExplorerView` (tocaría RF-12) y una 4ª vista (exigiría enmienda a RF-30). **Persistencia**: reutiliza `save_config`/`load_config` (`core/config.py`, JSON en `platformdirs`, sin secretos) — **RF-21 no aplica**: son números, no credenciales; alternativas descartadas: fichero nuevo (innecesario) y vault (es para secretos). **Núcleo**: cálculo puro sin Qt en `core/` (constitución nº 3), módulo concreto a decidir en el plan; la vista solo pinta. **Sin dependencias nuevas** (PySide6 + Pydantic ya instalados; sin red → RF-34 intacto). **Al implementar**: ampliar `tests/test_rf_coverage.py` (hoy `range(1, 47)`) hasta RF-63 con marcadores `[PENDIENTE C6]` (patrón C3/C4/C5). **Nota de naming**: el «candidato C6» previo de MEMORY (autenticación `password` de Creality + sondeos con credenciales) queda como **candidato C7** para no colisionar.

- C6a (2026-12-08, **pendiente de aprobación**): **enmienda del usuario al C6 ya implementado y validado** (62/62 tareas, suite 496 passed) — dos ajustes: **(1) moneda** — `USD` como moneda por defecto (antes EUR) y **los importes mostrados con el símbolo `$`**, conservando las 4 monedas (USD, EUR, GBP, CZK), el selector, el «sin convertir valores ni modificar los campos introducidos» y la no conversión de divisas; **(2) scroll permitido en la calculadora** — RF-49 deja de exigir «sin desplazamiento» y ahora exige **permitir desplazar el contenido para alcanzar todos los campos y todos los resultados** (el cómo —área de desplazamiento— va en el plan). **Ajustes mínimos derivados (misma redacción mínima)**: caso límite de ventana mínima 1100×720 (ya no dice «en ningún caso aparece desplazamiento»), criterio de demo C6 («sin desplazamiento» → «desplazando si hace falta» + `$` por defecto) y la duda de valores por defecto pasa a **resuelta en USD**. **Sin renumeración**: siguen exactamente RF-1…RF-63; **RF-47…RF-62 y el resto de RF intactos**, RF-12 y RF-30 siguen sin tocarse, sin cambios de alcance ni de dependencias. Plan, tareas y código: pendientes de aprobación (se tocan después).

- C8 (2026-12-11, **pendiente de aprobación**): **baja del flujo de descargas + ventana aparte de ampliación de miniaturas con zoom** (petición literal: «hay conflicto con el botón de descargas y manejo de descargas: eliminemos esa opción, que sea solo búsqueda con el botón para abrir la página como está ahora; y que al hacer clic en alguna de las imágenes en miniatura se pueda ver en una ventana aparte para hacer zoom»). (a) **Baja** — desaparece todo camino que inicia una descarga (vista «Gestor de descargas» fuera → RF-30 pasa a **2 vistas**, botones «Descargar» fuera de las tarjetas, cola fuera) y el ajuste de ruta que la servía → **RF-14…RF-20** (cola, progreso, guardado, extensiones, reintento, validación `trimesh`), **RF-25** (ruta de descargas, **baja aprobada por el usuario el 2026-12-11**) y **RF-35/RF-36** (resolución de fichero MMF/MakerWorld) quedan **sin objeto** y se **eliminan de la spec**; **sin renumeración**: se declaran **RF-1…RF-67 con huecos en 14…20, 25 y 35…36** (57 RF; mismo criterio «sin renumerar» que C6). (b) **Enmiendas mínimas derivadas** (misma regla 1 RF = 1 frase): **RF-12** pierde la cláusula «y botón de descarga» (⚠️ conflicto con la restricción de no tocar RF-12: la frase literal lo mencionaba; sin esta enmienda la spec quedaría contradicha), **RF-3** («para buscar», sin «descargar»), **RF-28** («la red», sin «las descargas»), **RF-30** (dos vistas), contexto/usuarios/historia H3/tabla de plataformas (columna «Descarga sin login» fuera; celda Thangs sin su cláusula de descarga), NFR de rendimiento (sin «3 descargas simultáneas»), casos límite y criterios de demo de descargas fuera, duda del endpoint MMF/MakerWorld **resuelta sin objeto**. **Intactos**: RF-8 (`download_url`, conservado por decisión por defecto sin consumidor en UI), RF-13/RF-41/RF-42 (miniaturas), RF-21 (vault), RF-43…RF-46 (enlace a la página) y RF-47…RF-63 (calculadora). (c) **Nuevo comportamiento** → **RF-64…RF-67**: ventana aparte al pulsar la miniatura (imagen al mayor tamaño posible conservando proporción), zoom con la rueda del ratón, desplazamiento arrastrando y cierre con Escape/botón; casos límite nuevos (marcador → sin ventana, sin peticiones de red nuevas, una sola instancia). **Inspección de código (evidencia)**: `ui/app.py` (3 vistas + `DownloadQueue` + `_on_download_requested`/`_on_retry_requested`/`_choose_downloads_root`), `ui/views/explorer.py` (`ModelCard.download_button` + señal `download_requested` + comentario «DEBAJO de Descargar»), `ui/views/downloads.py` (gestor completo), `core/download.py` (cola/worker/rutas/validación), adaptadores (`download()`), `core/models.py` (`DownloadTask`), `core/config.py` (`downloads_root`) → **alcance de limpieza de código a decidir en el plan** (limpieza completa vs. núcleo sin uso). **Fuera de alcance**: reintroducir descargas en esta iteración, render 3D, recorte o descarga de la imagen ampliada. **Sin dependencias nuevas** (zoom = PySide6 ya presente); `trimesh` queda sin uso → **[RESUELTO 2026-12-11 (C8): se retira de `requirements.txt` en la implementación; el único test que lo exigía se ajusta en la fase de tareas]**. **Impacto previsto en `tests/test_rf_coverage.py` (para la fase de plan)**: aserción de rango → RF-1…RF-67 **sin** {14…20, 25, 35…36} (57 RF); entradas `RF_COVERAGE` RF-14…20/25/35/36 **eliminadas** (10); entradas **RF-64…RF-67 añadidas** con marcadores `[PENDIENTE C8]` hasta su tarea (patrón C3…C6); node ids de **RF-12/RF-30/RF-44 renombrados**; guardias nuevas `C8_RANGE = range(64, 68)`, `test_no_c8_pending_markers_left`, `test_c8_rfs_have_real_tests_not_only_demos` y `C8_BASELINE`; **recalibración de los suelos C4 (421), C5 (437), C6 (464) y C6a (496)**: la baja elimina **116** tests de descarga (7 ficheros dedicados = 93 + 23 repartidos, recuento verificado en el plan C8) y el C8 aporta tests nuevos de zoom → el recuento bajará de ~498 a **392** (desglose exacto y **orden** — el zoom antes del borrado — en el plan C8), **por cambio de spec aprobado, no por regresión** (el suelo C3 de 386 sigue sosteniéndose; los suelos C4/C5/C6/C6a se derogan en el plan).

> **Nota para la fase de tareas (no tocar ahora: es código)**: `tests/test_rf_coverage.py::test_spec_declares_exactly_rf_1_through_rf_63` exige hoy que la spec declare exactamente `RF-1…RF-63` (`assert spec_rf_ids() == [f"RF-{n}" for n in range(1, 64)]`) y mapea cada RF a tests en `RF_COVERAGE`. Con C8 la spec declara **RF-1…RF-67 con huecos en RF-14…RF-20, RF-25 y RF-35…RF-36** (57 RF) → al implementar hay que: (1) sustituir esa aserción por el conjunto exacto esperado (rango hasta 67 **menos** los 10 RF eliminados) sin renumerar el resto; (2) **eliminar del mapa** las entradas RF-14…RF-20, RF-25, RF-35 y RF-36 junto con sus tests de descarga (7 ficheros dedicados: `test_download_queue`, `test_downloads_view`, `test_download_paths`, `test_partial_and_validation`, `test_download_resolving`, `test_download_worker`, `test_download_wiring`, más tests de descarga y del selector de ruta repartidos en `test_models`, `test_guest_adapters`, `test_auth_adapters`, `test_errors`, `test_explorer_view`, `test_ui_wiring`, `test_vault_and_navigation`, `test_config`); (3) **renombrar node ids** de RF-12, RF-30 y RF-44 cuando cambien los tests afectados; (4) **añadir las entradas RF-64…RF-67** con marcadores `[PENDIENTE C8]` que cada tarea sustituye por tests reales (patrón C3…C6) + guardias `C8_RANGE = range(64, 68)`, `test_no_c8_pending_markers_left`, `test_c8_rfs_have_real_tests_not_only_demos` y `C8_BASELINE`; (5) **recalibrar los suelos** `C4_BASELINE` (421), `C5_BASELINE` (437), `C6_BASELINE` (464) y `C6A_BASELINE` (496): la baja elimina ~110 tests de descarga y el C8 añade los de zoom → el recuento bajará de 498 a ≈395 **por cambio de spec aprobado, no por regresión** (documentarlo como recalibración, no como tolerancia a caídas).
