# OrbWisp

[Website · Download · Languages](https://orbwisp.com/#download)

Free, open-source voice assistant for Windows, macOS and Linux. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and sign in to a supported AI CLI. From this folder run `uv run --frozen python -m claude_live`. On Linux, install PulseAudio utilities, PipeWire, libsecret tools, FFmpeg and Qt system libraries first.

Choose a language on the website before downloading the ZIP to set initial preferences. Change both languages in Settings → Language and restart. A plain checkout defaults to Spanish. Standalone native packages use the system language on first launch when supported. Translations are machine-assisted. Not every language has speech recognition or synthesis. Online voices send response text to their providers. AI services may charge separately. Review permissions before enabling screen capture or automation.

The original code uses the MIT license. Provider marks, third-party assets, dependencies and separately downloaded models retain their own terms. See `claude_live/logos` for credits.

Conversación por voz con Claude Code, o con otra IA que tengas instalada, mientras ve tu pantalla y sabe qué señala tu puntero.

## Cuentas de Claude

Con Claude seleccionado, abrí **Cuenta de Claude** debajo del modelo. Elegí **Agregar cuenta**, iniciá sesión en el navegador y volvé a OrbWisp. Seleccioná el correo y tocá **Usar**. El cambio abre una charla en blanco y descarta el borrador y los adjuntos pendientes. Podés volver al historial de cada perfil al seleccionarlo otra vez.

OrbWisp recuerda el perfil activo y los correos de los perfiles agregados. Claude Code gestiona la autenticación. Cada perfil tiene su propia configuración y sus propios permisos. El directorio de trabajo sigue siendo el mismo.

## Instalar

| Sistema | Archivo | Notas |
|---|---|---|
| Debian, Ubuntu, Mint | `sudo apt install ./orbwisp_*.deb` | Debian 12, Ubuntu 22.04 o más nuevos |
| Fedora | `sudo dnf install ./orbwisp-*.rpm` | |
| Windows 10/11 | `orbwisp-*-windows.exe` | Sin firma: SmartScreen puede avisar la primera vez. Después se actualiza sola |
| Mac (macOS 14 o más nuevo) | `orbwisp-*-mac-*.dmg` | Sin firma: se autoriza en Ajustes › Privacidad y seguridad. Pide permiso de micrófono y de grabar la pantalla |

La primera vez ofrece bajar los modelos de voz (~730 MB). Además hace falta tener instalada al menos una IA de consola, con la sesión iniciada.

Desde el código, con `uv`:

    uv run --frozen python -m claude_live

### Armar los paquetes

- Linux: `./empaquetar/linux-docker.sh` deja el `.deb` y el `.rpm` en `dist/`.
- Windows y Mac: sólo se pueden armar en cada sistema, con `empaquetar/windows.ps1` y `empaquetar/mac.sh`, o con el flujo Packages de GitHub Actions.
- `orbwisp --revisar` comprueba que una instalación esté completa.

### Actualizaciones en Windows

Al abrir, la app consulta la última versión en GitHub y, si hay una nueva, ofrece instalarla. Se apaga en **Opciones**. Antes de ejecutar el instalador comprueba la firma Ed25519 de `latest.json` y que tamaño y SHA-256 coincidan. La versión de Microsoft Store, Linux y Mac no usan este mecanismo.

Para publicar: subir la versión en `pyproject.toml` y `claude_live/__init__.py`, ejecutar `uv lock` y empujar la etiqueta `v*`. El flujo firma con el secreto `ORBWISP_UPDATER_KEY`; si se pierde esa clave, las instalaciones existentes no podrán actualizarse solas.

## Minimizar

En la barra de título, **—** minimiza la ventana al sistema. El **círculo** deja una burbuja flotante, verde en automático y azul en manual. Arrastrala para moverla o hacé clic para volver. Si llega un pedido de permiso mientras usás la burbuja, se vuelve a abrir la ventana.

En Windows y X11, la burbuja reserva **Alt + N** mientras está visible si la combinación está libre, aunque los atajos globales estén desactivados. Al volver se respeta tu preferencia. La ventana principal también muestra el modo en verde o azul.

Ambas opciones mantienen los ajustes de micrófono y pantalla. Para dejar de escuchar, apagá el micrófono.

## Atajos de voz

| Teclas | Acción |
|---|---|
| Alt + M | Activar o apagar el micrófono. Apagarlo descarta el audio pendiente. |
| Alt + N | Alternar entre «Detecta cuándo termino» y «Hasta que yo avise». Terminá el turno antes de cambiar. |
| Alt + Shift + M | En modo manual, empezar a hablar y volver a pulsar para enviar. Activa el micrófono si estaba apagado. |

En macOS usá Opción en lugar de Alt. En Windows y X11 funcionan desde cualquier programa; se desactiva en **Opciones → Atajos de teclado → Usar también desde otras ventanas**. Si otra aplicación ocupa una combinación, los tres atajos quedan disponibles sólo dentro de OrbWisp.

## Privacidad y controles

- Al cambiar de proveedor podés empezar en blanco o revisar y compartir el texto de la charla. La selección en blanco es la predeterminada. Las zonas pendientes y las imágenes anteriores quedan fuera de la nueva charla.
- Con Pantalla activa se puede enviar el escritorio completo, incluidos todos los monitores en captura directa. **Zona** prepara un único recorte para el próximo mensaje. Esperá la miniatura antes de hablar. Al enviar o quitar ese recorte se apaga Pantalla. Volvé a activarla para compartir de nuevo.
- Apagar el micrófono descarta el turno en curso y cierra la entrada de audio. En modo manual con el micrófono activo se ignoran las muestras fuera del turno.
- Con cancelación de eco podés interrumpir mientras la IA habla. Sin ella, se pausa la escucha durante la reproducción para evitar realimentación. Con auriculares podés habilitar la interrupción en Opciones. El botón Interrumpir funciona en ambos casos.
- Ante un pedido de permiso, usá Rechazar o Permitir una vez. En español, la voz sólo permite aprobar lecturas y búsquedas locales identificadas como Read, read, Glob o Grep. Las frases ambiguas mantienen el pedido pendiente. Si el reconocimiento falla, usá los botones. Acciones automáticas está desactivada en configuraciones nuevas. Las existentes conservan su elección.
- Si falta la IA configurada, elegí una instalada desde el selector. El botón de conversación alterna entre la esfera y la vista con transcripción. La app recuerda tu elección.
- El historial de capturas conserva hasta dos minutos y limita los datos de cuadros a 64 MiB, salvo que un único cuadro supere ese tamaño. La ventana conserva las últimas 80 entradas. Las sesiones guardadas por cada proveedor son independientes.

## Cómo funciona

- Voz a texto (Whisper Small, idioma de conversación seleccionado y contexto rioplatense para español), detección de habla (Silero) y texto a voz (Piper, `es_AR-daniela`, CC BY-SA 4.0) corren en la PC.
- **Qué IA contesta**: el botón de arriba a la izquierda muestra logo, modelo y esfuerzo, y despliega las CLI instaladas. Claude Code usa stream-json; Codex, `app-server`; Antigravity, OpenCode, Copilot, Gemini y Grok, el protocolo ACP. Los modelos y esfuerzos los informa cada programa. Se usa el inicio de sesión de cada uno.
- **Permisos**: Claude y Copilot preguntan antes de actuar si apagás Acciones automáticas. Codex, Antigravity y OpenCode respetan los permisos ya dados en su propia configuración y pueden actuar sin preguntar.
- **Sesiones**: el reloj abre las charlas guardadas de cada IA, para leerlas, seguirlas acá o pasárselas como contexto a la que está hablando.
- **Voces** (Opciones › Voz): Daniela y Supertonic 3 en la PC; Pocket TTS (Kyutai, CC BY 4.0), 27 más y clonación, también en la PC; Microsoft (`edge-tts`, no oficial) y ElevenLabs con tu clave, por internet: **ese servicio recibe el texto de lo que dice la IA**, no tu voz ni tu pantalla. Si una falla, sigue Daniela. Las claves van al llavero del sistema. Para clonar hay que aceptar las condiciones de Kyutai en Hugging Face y tener permiso de quien habla.
- Claude es el `claude` oficial, con el login de suscripción. Las claves de API del entorno se quitan a propósito.
- Al decir «esto», «ese», «acá»… se cruza el instante de la palabra con el recorrido del mouse, y se manda la pantalla con el punto marcado más un recorte. Si la pantalla no cambió y no se señaló nada, no se manda imagen.
- El micrófono usa cancelación de eco cuando está disponible. En Linux es la de PipeWire (`echo.py`) y resta también videos y música; en Windows y Mac es la de WebRTC (`sound.py`) y resta sólo la voz de la app.
- Dos formas de escuchar: **Detecta cuándo termino** (contesta al hacer silencio; la espera se elige en Opciones) y **Hasta que yo avise** (graba todo, pausas incluidas, hasta tocar el botón o la bola; fuera de eso el micrófono se ignora).
- La esfera muestra el estado: verde en espera o escuchando, gris con el micrófono apagado, violeta y ámbar pensando, rosa trabajando, violeta hablando, naranja esperando permiso.
- Con Claude Code los servidores MCP no se cargan (`--strict-mcp-config`), para gastar menos contexto.
- En Wayland (el escritorio normal de Fedora) la pantalla se captura con el permiso del sistema (`portal.py`), que pregunta qué pantalla compartir. Ahí no se puede saber la posición exacta del puntero: no se marca el punto, pero el puntero sale dibujado en la imagen.
- Lo que cambia entre sistemas está en `system.py`, `sound.py` y `portal.py`.

Ejecutá las pruebas con `uv run python -m unittest discover -s tests`. Si ya instalaste los modelos locales Daniela, Silero y Whisper, usá `ORBWISP_AUDIO_TEST=1 uv run python -m unittest tests.test_playback` para incluir voz sintética, eco e interrupciones sin abrir el micrófono ni los parlantes.

## Voice words

Menu → *Voice words*. Both are optional and work in automatic mode.

- **Pause and resume by voice** (on by default): say "pause listening" or "stop listening" to pause. While paused, only short phrases are decoded (long speech such as a video is skipped), and nothing reaches the AI. Say "OrbWisp wake up" or "resume listening" to continue. Pressing the main button or the microphone shortcut also resumes.
- **Wake word** (off by default): say "hey OrbWisp" before each request. After a conversation it stays attentive for 25 seconds.

Phrases exist for Spanish, English, Portuguese, French, German and Italian; other languages use the English ones. Add your own in the config file (`claude-live.json`): `"voice_words": {"wake": ["jarvis"], "pause": ["silence please"], "resume": ["i'm back"]}`.
