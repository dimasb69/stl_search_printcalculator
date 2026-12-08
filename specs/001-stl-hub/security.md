# SECURITY.md — STL-Hub Unified (modelo de amenazas y privacidad)

Complementa `spec.md`. Cubre el cifrado del archivo externo único, el manejo de memoria y las sesiones.

## Alcance y activos
- **Activos**: credenciales/API keys de las plataformas; tokens de sesión; ruta de descargas; integridad de los modelos descargados.
- **Fuera del binario**: únicamente `stlhub_vault.enc` (vault cifrado) en `platformdirs` o junto al ejecutable. Todo lo demás (código, recursos, dependencias) queda compilado dentro del binario por Nuitka.
- **Supuesto**: el atacante puede leer el disco del usuario y el binario, pero no dispone de la contraseña maestra ni del llavero del SO.

## Modelo de amenazas (resumen)
1. **Robo de credenciales en disco** → mitigado por cifrado del vault (AES/Fernet + derivación de clave).
2. **Exposición de secretos en el binario** → mitigado: ningún secreto se embebe; solo `stlhub_vault.enc` externo.
3. **Lectura de credenciales en memoria/log** → mitigado: borrado de buffers tras usarlos, sin imprimir secretos en logs.
4. **Suplantación de plataforma (MITM)** → mitigado: TLS verificado en `httpx`/`curl_cffi`; `curl_cffi` solo para emular firma TLS, no para saltar verificación.
5. **Vault manipulado / swap de archivo** → mitigado: integridad mediante HMAC (AES-CBC+HMAC) o autenticación de Fernet; fallo si el vault está corrupto.
6. **Acceso no autorizado al llavero** → delegado al control de acceso del SO (SecretService/Credential Locker/Keychain).
7. **Denegación por rate-limit de las plataformas** → mitigado: degradación controlada (RF-6), sin reintento agresivo.

## Diseño del cifrado del vault
- **Archivo único externo**: `stlhub_vault.enc`.
- **Cifrado**: Fernet (AES-128-CBC + HMAC, autenticado) o AES-128-CBC + HMAC según configuración.
- **Derivación de clave**: `PBKDF2HMAC` (SHA-256, ≥100k iteraciones) o `Argon2` para la contraseña maestra.
- **Desbloqueo (dos modos)**:
  - **Contraseña maestra**: el usuario la introduce al iniciar; deriva la clave y descifra el vault.
  - **Llavero nativo (`keyring`)**: la clave/secreto se guarda en SecretService (Linux), Credential Locker (Windows) o Keychain (macOS); el vault se desbloquea con ella.
- **Formato**: `salt || iv || ciphertext || hmac` (o Fernet token, que ya incluye IV y HMAC).
- **Fallos**: contraseña incorrecta o vault corrupto → mensaje claro, sin descifrar parcialmente ni continuar.

## Manejo de memoria y sesiones
- **Vida de la clave**: la clave derivada/secreto solo existe en memoria durante la sesión desbloqueada; se limpia al bloquear o salir.
- **Buffers**: datos sensibles (contraseñas, tokens) se pasan como `bytes`/`bytearray` borrables; no se copian en objetos inmutables largos ni en strings de log.
- **Logs**: nunca registrar credenciales, tokens ni la clave derivada.
- **Sesión**: el vault desbloqueado dura la sesión de la app; al salir se vuelve a cifrar y se libera la clave.
- **Proceso**: sin secretos en variables de entorno persistidas ni en archivos temporales.

## Privacidad
- Las credenciales permanecen **locales** (vault/keyring) y solo se envían a su plataforma correspondiente.
- No hay telemetría ni exfiltración a terceros.
- La caché de miniaturas y los modelos descargados son datos no sensibles en la ruta elegida por el usuario.
