# Guía de uso

## Flujo diario típico

### 1. Grabar la reunión o clase

Cualquier método te sirve, no necesitás software especial:

- **Teams/Zoom**: grabación nativa del cliente. En Teams, "Start recording" en la barra de control. El archivo termina en `.mkv` o `.mp4`.
- **Reuniones presenciales / clases de facultad**: Voice Memos en iPhone. Activá "Enhance Recording" (configuración → mejora la calidad).
- **Cualquier audio del sistema**: OBS, QuickTime + BlackHole en Mac, etc.

El archivo puede ser `.mkv`, `.mp4`, `.m4a`, `.wav`, `.mp3`, etc. La lista completa de formatos reconocidos está en `config.yaml` bajo `audio_extensions`.

### 2. Subir al inbox correspondiente

Conectate al fileserver SMB desde donde tengas el archivo:

**Desde Mac:**
- Finder → Cmd+K
- `smb://IP_DEL_FILESERVER/transcripciones` (ajustar IP)
- Login con tu usuario SMB
- Arrastrás el archivo al inbox del contexto correcto

**Desde iPhone:**
- App Files → Browse → Connect to Server
- `smb://IP_DEL_FILESERVER` (la primera vez te pide credenciales)
- Navegás a `transcripciones/auditoria/inbox` (o el contexto que aplique)
- Botón compartir desde Voice Memos → Save to Files → ahí

**Desde Windows:**
- Explorador → barra de dirección → `\\IP_DEL_FILESERVER\transcripciones`
- Pide credenciales la primera vez

**¿Y si la VM está apagada?** No importa, el fileserver siempre está prendido. Podés acumular archivos durante días con la VM apagada.

### 3. Prender la VM con Wake-on-LAN

Cuando querés procesar lo acumulado:

**Desde Mac:**
```bash
wakeonlan BC:24:11:XX:XX:XX  # MAC de la VM
```

**Desde iPhone:**
- Apps como "Mocha WOL", "Wake On Lan", "Wake on LAN" (Wake-on-LAN Magic Packet)
- Configurás una entrada con la MAC y la red local

**Desde la consola web de Proxmox:**
- VM → Start

### 4. Esperar las notificaciones

A los ~60 segundos del Wake-on-LAN, el servicio arranca solo y empieza a procesar todo lo que esté en los inboxes.

Cada archivo procesado:
- **~5-8 minutos** por hora de audio (con GTX 1050 Ti)
- Recibís notificación al iPhone cuando termina
- Si falla, recibís notificación de error con el motivo

Los archivos se procesan **en orden, uno por uno**. No hay paralelismo (4 GB de VRAM no alcanzan).

### 5. La VM se apaga sola

Cuando todos los inboxes están vacíos y pasan 15 minutos sin más archivos:
- Recibís notificación "VM Whisper apagandose"
- La VM hace shutdown limpio

Si subís más archivos durante esos 15 minutos, el contador se resetea y sigue procesando.

---

## Estructura de archivos resultante

Después de procesar un archivo `reunion.mkv` en el contexto `trabajo`, tenés:

```
/mnt/transcripciones/trabajo/procesados/2026-05/
├── reunion.mkv                    # audio original (se borra a los 5 días)
├── reunion.md                     # resumen estructurado (permanente)
└── reunion.transcript.txt         # transcripción completa (permanente)
```

El `.md` es lo más útil. Es lo que vas a leer/usar. Tiene secciones tipo:
- Decisiones tomadas
- Action items con responsables
- Riesgos identificados
- Próximos pasos
- (Y otras según el prompt del contexto)

El `.transcript.txt` es la transcripción literal, útil si necesitás:
- Buscar una frase exacta
- Verificar el contexto de algo del resumen
- Citar textualmente algo dicho

---

## Procesamiento manual (sin esperar al watcher)

Si tenés un archivo y querés procesarlo en el momento sin moverlo al inbox:

```bash
cd ~/whisper-server
uv run main.py trabajo /path/al/archivo.mkv
```

Esto:
- Procesa el archivo en el contexto que indiques
- Genera `.md` y `.transcript.txt` **al lado del archivo original**
- NO mueve archivos (no toca el flujo de inboxes)
- NO envía notificaciones

Útil para:
- Procesar un archivo de prueba
- Reprocesar algo en `errores/`
- Procesar archivos fuera del fileserver

---

## Manejo de errores

### Archivos en `errores/`

Si un archivo falla durante el procesamiento, queda en `procesados/[contexto]/errores/` junto con un `.error.log` que explica qué pasó.

**Causas comunes y soluciones**:

| Error en log | Causa | Solución |
|--------------|-------|----------|
| `OverloadedError: 529` | API de Claude sobrecargada | Mover de vuelta al inbox, retry automático |
| `RuntimeError: libcublas.so.12` | Librería CUDA no encontrada | Ver TROUBLESHOOTING.md |
| `AuthenticationError: 401` | API key inválida/revocada | Renovar key en `/etc/whisper-server.env` |
| `FileNotFoundError` | Archivo desapareció mid-proceso | Revisar montaje SMB |

Para reprocesar un archivo de `errores/`:

```bash
mv "/mnt/transcripciones/trabajo/errores/archivo.mkv" /mnt/transcripciones/trabajo/inbox/
mv "/mnt/transcripciones/trabajo/errores/archivo.error.log" /tmp/  # opcional, para limpiar
```

El watcher lo detectará automáticamente en máximo 10 segundos.

### Ver logs del servicio

**Logs en tiempo real:**
```bash
sudo journalctl -u whisper-watcher.service -f
```

**Última hora:**
```bash
sudo journalctl -u whisper-watcher.service --since "1 hour ago"
```

**Errores únicamente:**
```bash
sudo journalctl -u whisper-watcher.service -p err
```

### Detener / reiniciar el servicio

```bash
sudo systemctl stop whisper-watcher.service
sudo systemctl start whisper-watcher.service
sudo systemctl restart whisper-watcher.service
sudo systemctl status whisper-watcher.service
```

### Desactivar temporalmente el auto-shutdown

Si querés mantener la VM prendida indefinidamente (debugging, testing, etc.), editá `config.yaml`:

```yaml
idle_minutes_before_shutdown: 9999
```

Y reiniciá el servicio:

```bash
sudo systemctl restart whisper-watcher.service
```

Acordate volverlo a `15` después.

---

## Cleanup automático

El sistema borra automáticamente los archivos de audio que tengan más de 5 días en `procesados/`. Los `.md` y `.transcript.txt` se conservan **siempre**.

**¿Por qué?** El valor está en los resúmenes. El audio ya fue procesado, no lo necesitás más (salvo casos muy específicos). Los `.md` pesan KB, los audios pesan MB-GB.

### Cuándo se ejecuta

- Al iniciar el watcher (cleanup inicial)
- Cada 1 hora mientras el watcher está corriendo

### Cambiar el período de retención

En `watcher.py`:

```python
AUDIO_RETENTION_DAYS = 5  # cambiar a lo que quieras
```

Y reiniciá el servicio.

### Forzar cleanup manual

```bash
cd ~/whisper-server
uv run python -c "
from transcriber import Config
from watcher import cleanup_old_audios
config = Config()
deleted = cleanup_old_audios(config)
print(f'Borrados: {deleted}')
"
```

---

## Tips y trucos

### Procesar varios archivos en una sesión

Subí todos los archivos al inbox antes de prender la VM. El watcher los detectará uno por uno y los procesará secuencialmente. La VM seguirá prendida mientras haya trabajo pendiente.

### Mejorar la calidad de transcripción

- **Audio limpio gana**. Si grabás clases con micrófono cercano al profesor, mejor que con el mic del laptop a 10 metros.
- **Activá "Enhance Recording"** en Voice Memos del iPhone para clases.
- **Para Teams**: el audio del cliente es mejor que grabar la pantalla del Mac (que captura cosas extras).

### Cambiar de modelo Whisper

Editá `config.yaml`:

```yaml
whisper_model: large-v3-turbo  # mejor calidad, más lento
```

Modelos disponibles:
- `tiny`: muy rápido, baja calidad
- `base`: rápido, calidad regular
- `small`: balance
- `medium`: **recomendado** para español, buena calidad
- `large-v3`: mejor calidad, ~3x más lento
- `large-v3-turbo`: casi calidad de large-v3 con velocidad similar a medium

Reiniciá el servicio después del cambio. La primera vez con el modelo nuevo va a descargarlo (~1-3 GB).

### Renombrar archivos antes de subirlos

Si tus reuniones se llaman todas igual (`Grabación.mkv`), renombralas con fecha + descripción antes de subir:

```
2026-05-15_planning-Q3.mkv
2026-05-15_auditoria-clase-12.mkv
```

Esto te ayuda a encontrarlas después en `procesados/2026-05/`.

### Monitorear costos de Claude API

En [console.anthropic.com](https://console.anthropic.com) → Settings → Usage podés ver cuánto gastaste.

Recomendación: configurar billing limits para evitar sorpresas:
- Settings → Limits → Monthly limit: poné un monto razonable (ej: $20)
- Settings → Limits → Email alerts: activá para cuando llegues al 50% y 90%

### Editar resúmenes después

Los `.md` son texto plano. Editalos con cualquier editor (Obsidian, VS Code, nano, lo que sea). El sistema no vuelve a tocarlos una vez generados.

Tip: si usás Obsidian, podés montar el share SMB y abrir todo el árbol como vault. Te queda un sistema de notas full-text-searcheable de todas tus reuniones y clases.
