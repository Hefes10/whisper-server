# whisper-server

Pipeline de transcripción de reuniones y clases con **Whisper local + Claude API**. Bot-free, GPU-accelerated, multi-contexto, con auto-shutdown y notificaciones push al iPhone.

## ¿Qué hace?

Detecta archivos de audio/video en carpetas (inboxes) por contexto, los transcribe localmente con Whisper en GPU, genera resúmenes estructurados con Claude (prompts específicos por contexto), y te notifica al iPhone cuando termina. La VM se apaga sola cuando no hay actividad.

```
[Mac/iPhone] ───▶ [SMB] ───▶ [Fileserver]
                                  │
                                  │ (montaje CIFS)
                                  ▼
                           [VM Whisper con GPU]
                                  │
                                  ├──▶ Whisper local (GPU)
                                  │       ↓
                                  ├──▶ Claude API
                                  │       ↓
                                  └──▶ ntfy.sh → iPhone
```

## Características

- **Sin bots en reuniones**: vos grabás como quieras (Teams nativo, OBS, Voice Memos en iPhone), no se une ningún bot a la llamada.
- **Procesamiento local**: el audio nunca sale de tu red. Solo el transcript en texto plano va a Claude.
- **Multi-contexto**: cada tipo de grabación (reuniones de trabajo, clases de auditoría, seminario de proyecto final, etc.) tiene su propia carpeta y prompt específico.
- **GPU-accelerated**: Whisper corre en CUDA. En una GTX 1050 Ti procesás 1 hora de audio en ~5-8 minutos.
- **Auto-shutdown**: la VM se apaga sola tras N minutos sin actividad. Solo gasta luz cuando trabaja.
- **Notificaciones push**: te llega al iPhone cuando termina un resumen, cuando hay error, y cuando la VM se apaga.
- **Auto-retry**: errores transitorios de la API (overload, rate limit) se reintenta con backoff exponencial automáticamente.
- **Auto-cleanup**: los archivos de audio mayores a N días se borran solos. Los resúmenes en texto quedan para siempre.
- **Plain text outputs**: todo se guarda como `.md` (resumen) y `.transcript.txt` (transcripción completa). Sin lock-in.

## Stack técnico

- **OS**: Ubuntu 24.04 LTS Server (dentro de VM Proxmox)
- **GPU**: GTX 1050 Ti (4 GB VRAM) con passthrough vfio-pci
- **Driver**: NVIDIA 570.x + CUDA 12.8
- **Python**: 3.11 (gestionado por `uv`)
- **Transcripción**: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (modelo `medium`, INT8)
- **Resumen**: [Anthropic Claude](https://docs.claude.com) (modelo `claude-opus-4-5`)
- **Notificaciones**: [ntfy.sh](https://ntfy.sh)
- **Servicio**: systemd
- **Storage**: SMB share desde fileserver Debian

## Estructura del proyecto

```
whisper-server/
├── transcriber.py             # Núcleo: carga config, transcribe, resume
├── notifier.py                # Notificaciones push via ntfy.sh
├── watcher.py                 # Servicio principal: monitorea inboxes
├── main.py                    # CLI manual para procesar un archivo
├── config.yaml.example        # Plantilla de configuración
├── pyproject.toml             # Dependencias Python
├── .python-version            # Pin de versión de Python
├── whisper-watcher.service    # Unit file de systemd
├── whisper-server.env.example # Plantilla de credenciales
├── prompts/                   # Prompts por contexto
│   ├── trabajo.md
│   ├── auditoria.md
│   └── proyecto-final.md
└── docs/                      # Documentación detallada
    ├── INSTALLATION.md        # Setup completo paso a paso
    ├── USAGE.md               # Cómo usar día a día
    ├── ARCHITECTURE.md        # Decisiones técnicas y trade-offs
    ├── TROUBLESHOOTING.md     # Problemas comunes y soluciones
    └── CUSTOMIZATION.md       # Agregar contextos, cambiar prompts, etc.
```

## Quick start

Si ya tenés Proxmox con GPU passthrough configurado, Ubuntu Server en una VM con CUDA funcionando, y un fileserver SMB con un share:

```bash
# 1. Clonar
git clone https://github.com/hefes10/whisper-server.git ~/whisper-server
cd ~/whisper-server

# 2. Instalar uv (gestor de Python moderno)
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.local/bin/env

# 3. Instalar dependencias del proyecto
uv sync

# 4. Configurar
cp config.yaml.example config.yaml
nano config.yaml  # editar contextos, ntfy_topic, etc.

# 5. API key
sudo cp whisper-server.env.example /etc/whisper-server.env
sudo nano /etc/whisper-server.env  # poner tu ANTHROPIC_API_KEY
sudo chmod 640 /etc/whisper-server.env
sudo chown root:$USER /etc/whisper-server.env

# 6. Permitir shutdown sin password
echo "$USER ALL=(ALL) NOPASSWD: /sbin/shutdown" | sudo tee /etc/sudoers.d/whisper-shutdown

# 7. Instalar como servicio
sudo cp whisper-watcher.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now whisper-watcher.service

# 8. Verificar
sudo systemctl status whisper-watcher.service
sudo journalctl -u whisper-watcher.service -f
```

Para un setup completo desde cero (Proxmox, VM, GPU passthrough, drivers, fileserver SMB, etc.), seguí [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Uso día a día

1. **Grabás** una reunión (Teams, Zoom, etc.) o clase (Voice Memos del iPhone).
2. **Subís el archivo** al inbox correspondiente via SMB. Ejemplo desde Mac:
   - Finder → Cmd+K → `smb://fileserver.local/transcripciones`
   - Arrastrás el archivo a `trabajo/inbox/` (o el contexto que aplique)
3. **Prendés la VM** con Wake-on-LAN cuando quieras procesar los archivos acumulados.
4. **El watcher** detecta automáticamente, transcribe en GPU, resume con Claude, y te notifica al iPhone.
5. **Los resultados** quedan organizados en `procesados/YYYY-MM/`: audio + `.md` (resumen) + `.transcript.txt` (transcripción).
6. **La VM se apaga sola** 15 min después de procesar el último archivo.

Ver [docs/USAGE.md](docs/USAGE.md) para detalles.

## Costos

Asumiendo 10 reuniones de 1 hora al mes:

| Concepto | Costo mensual |
|----------|---------------|
| Claude API (Opus, ~$0.10/resumen) | ~$1 |
| Electricidad (server prendido ~2h/mes) | ~$0.10 |
| **Total** | **~$1.10** |

Comparado con servicios comerciales:
- Notta Pro: $8.17/mes
- Granola Business: $14/mes
- Bluedot Pro: $20/mes
- Circleback Individual: $20.83/mes
- Fellow Solo: $19/mes

Trade-off: vos invertís el setup inicial (un fin de semana) y obtenés control total + privacidad real.

## Privacidad

- **El audio nunca sale de tu red local**. La transcripción se hace 100% local con Whisper.
- **Solo el texto** del transcript se envía a Claude API para generar el resumen.
- **Anthropic no entrena con datos de API** por default (verificá en [docs.claude.com](https://docs.claude.com)).
- **Las credenciales** (API key, password SMB) viven en archivos con permisos `600`.

## Limitaciones conocidas

- **Procesamiento secuencial**: con 4 GB de VRAM, no podemos procesar dos archivos en paralelo. Si subís 10 archivos, se procesan uno por uno.
- **GPU passthrough es exclusivo**: si tenés otras VMs con la misma GPU pasada, solo una puede usar la GPU a la vez.
- **SMB no soporta inotify**: el watcher hace polling cada 10 segundos. No es "instantáneo" pero es transparente para el usuario.
- **No identifica hablantes**: Whisper transcribe pero no dice "Juan dijo X, Pedro dijo Y". Si necesitás eso, requiere agregar diarización con pyannote (no incluido).

## Documentación

- [Instalación detallada](docs/INSTALLATION.md) — desde Proxmox vacío hasta servicio funcionando
- [Uso día a día](docs/USAGE.md) — flujos comunes, troubleshooting básico
- [Arquitectura](docs/ARCHITECTURE.md) — por qué cada decisión técnica
- [Troubleshooting](docs/TROUBLESHOOTING.md) — problemas comunes y soluciones
- [Personalización](docs/CUSTOMIZATION.md) — agregar contextos, ajustar prompts, cambiar modelos

## Licencia

MIT. Hacé lo que quieras con esto.

## Créditos

Inspirado por las limitaciones de las herramientas comerciales (Granola, Notta, Bluedot, Fellow). Si querés algo que funcione out-of-the-box, pagá una. Si querés control total y aprender en el camino, armate esto.
