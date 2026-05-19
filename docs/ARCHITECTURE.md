# Arquitectura

Este documento explica las decisiones técnicas del sistema y los trade-offs detrás de cada una. Útil si querés modificar el sistema o adaptarlo a otro setup.

## Visión general

```
┌─────────────┐        ┌─────────────┐
│   Mac/PC    │        │   iPhone    │
│             │        │             │
│ Grabaciones │        │   Voice     │
│  Teams/etc  │        │   Memos     │
└──────┬──────┘        └──────┬──────┘
       │                      │
       └──────────┬───────────┘
                  │ SMB (siempre disponible)
                  ▼
        ┌──────────────────┐
        │   Fileserver     │
        │   (Debian + Samba) │
        │                  │
        │ /srv/transcripciones/ │
        │ ├─ trabajo/      │
        │ ├─ auditoria/    │
        │ └─ proyecto-final/ │
        └────────┬─────────┘
                 │ SMB mount + WoL trigger
                 ▼
        ┌──────────────────┐
        │  VM Whisper      │
        │  (Ubuntu 24.04)  │
        │                  │
        │  ┌─────────┐     │
        │  │ Watcher │     │ ← systemd service
        │  └────┬────┘     │
        │       │          │
        │  ┌────▼─────┐    │
        │  │ Whisper  │    │ ← GPU CUDA (1050 Ti)
        │  │   medium │    │
        │  └────┬─────┘    │
        │       │          │
        │  ┌────▼─────┐    │
        │  │  Claude  │────┼──→ api.anthropic.com
        │  │   API    │    │
        │  └────┬─────┘    │
        │       │          │
        │  ┌────▼─────┐    │
        │  │  ntfy    │────┼──→ ntfy.sh → iPhone
        │  └──────────┘    │
        └──────────────────┘
```

## Decisiones técnicas

### Por qué VM y no LXC para la GPU

Las dos opciones para correr Whisper con GPU en Proxmox son:

**LXC container** (contenedor):
- Más liviano (sin kernel propio)
- Más eficiente en uso de RAM
- Comparte la GPU con el host (varios LXCs pueden usarla simultáneamente)
- **Requiere** drivers NVIDIA en el host

**VM con GPU passthrough**:
- Más overhead pero aislamiento total
- La GPU se asigna exclusivamente a una VM por vez
- El host NO necesita drivers NVIDIA (de hecho, debe NO tenerlos)
- **Compatible con** otros usos de la GPU en otras VMs (gaming, ollama, etc.)

**Elección**: VM con passthrough.

**Razón**: el usuario original ya tenía VMs configuradas con GPU passthrough (gaming en Windows, ollama en otra VM, etc.). Cambiar a LXC habría requerido desbindear la GPU del passthrough VFIO y instalar drivers NVIDIA en el host, lo que rompería las VMs existentes. La VM nueva integra perfectamente al setup existente.

**Trade-off**: solo una VM con GPU puede correr a la vez. Si necesitás ollama y whisper-server al mismo tiempo, no se puede. En la práctica, no es un problema porque ambos son procesos puntuales.

### Por qué Whisper local y no API

Alternativas evaluadas:
- **OpenAI Whisper API**: $0.006/min. Para 10 horas mensuales: $3.60/mes.
- **AssemblyAI**: $0.12/hora. Para 10 horas: $1.20/mes. (Lo usa Granola internamente.)
- **Deepgram**: precio similar, calidad similar.

**Elección**: Whisper local (faster-whisper).

**Razones**:
1. **Privacidad real**: el audio nunca sale de tu red local.
2. **Sin rate limits ni cuotas**: procesás lo que quieras.
3. **Costo marginal cero**: solo electricidad.
4. **Una vez configurado**, es invariante: no depende de cambios de pricing externos.

**Trade-off**: setup más complejo, requiere hardware. Pero como ya tenías GPU, el costo marginal fue ~0.

### Por qué Claude para resumen y no LLM local

Alternativas locales evaluadas:
- **Llama 3.3 70B**: muy buena calidad pero requiere ~40 GB VRAM (no entra en 1050 Ti).
- **Llama 3.1 8B**: entra en 4 GB pero calidad notablemente inferior para resúmenes estructurados.
- **Qwen 2.5**: similar a Llama en pros/contras.

**Elección**: Claude API (modelo `claude-opus-4-5`).

**Razones**:
1. **Calidad superior** para análisis estructurado, especialmente en español.
2. **Costo bajísimo** por uso: ~$0.10/resumen de 1 hora.
3. **Sin requisitos de hardware** adicionales.
4. **El audio NO se envía a Claude**, solo el transcript ya generado localmente.

**Trade-off**: dependencia de la API de Anthropic. Si se cae, no procesás. Mitigación: retry automático con exponential backoff.

### Por qué SMB y no NFS

Alternativas:
- **NFS**: tradicional en Linux, simple, performance similar.
- **SMB/CIFS**: estándar Windows/macOS, mejor support en clientes desktop.

**Elección**: SMB.

**Razones**:
1. **El Mac y iPhone hablan SMB nativo** (Finder, app Files).
2. **Si en algún momento subís desde Windows**, funciona out-of-the-box.
3. **Permisos por usuario/grupo** son más naturales en SMB para uso mixto.

**Trade-off**: NFS suele ser ~10-15% más rápido en LAN. Para nuestros archivos no es relevante (transfer time es minutos, no horas).

### Por qué polling y no inotify

`watchdog` (la librería Python) puede usar inotify del kernel para detectar cambios de archivos instantáneamente, sin polling.

**Problema**: inotify **NO funciona** sobre montajes CIFS/SMB. Los eventos del kernel no se generan cuando el cambio ocurre en otra máquina.

**Solución**: polling cada 10 segundos.

**Trade-off**: latencia de hasta 10 segundos para detectar archivos nuevos. En la práctica es invisible para el usuario porque:
- La subida del archivo via SMB tarda mucho más que 10 segundos
- El procesamiento posterior tarda minutos

**Por qué no menos de 10 segundos**: ese es un sweet spot. Polling más frecuente desperdicia CPU/IO sin beneficio práctico.

### Por qué procesamiento secuencial, no paralelo

Limitación física: la 1050 Ti tiene 4 GB de VRAM. El modelo `medium` ocupa ~1.5 GB, los buffers de audio ~500 MB, otros consumos ~500 MB. Total: ~2.5 GB por proceso de transcripción activo.

**Si procesáramos dos archivos en paralelo**: ~5 GB de VRAM necesarios = OOM (out of memory).

**Decisión**: cola FIFO. Un archivo a la vez.

**Trade-off**: si subís 10 archivos simultáneamente, tardan 10x más en estar todos listos. Pero si subís un archivo y querés el resultado rápido, no hay overhead de scheduling.

### Por qué INT8 y no FP16

`compute_type` define la precisión numérica con la que corre el modelo. Opciones comunes:
- `float32`: máxima precisión, máxima memoria
- `float16`: la mitad de memoria, ~2x más rápido en GPUs con Tensor Cores
- `int8`: 4x menos memoria, **2-3x más rápido en GPUs sin Tensor Cores**

La 1050 Ti es **Pascal architecture (compute capability 6.1)** y **no tiene Tensor Cores**. Las GPUs con Tensor Cores son RTX 20xx en adelante.

**Sin Tensor Cores, FP16 es más lento que INT8** (paradójico pero cierto).

**Elección**: INT8.

**Trade-off**: pérdida de ~1-2% en precisión de transcripción comparado con FP16. Imperceptible en el resultado.

### Por qué un servicio systemd y no cron

Alternativas:
- **Cron job cada N minutos**: simple pero arranca/termina procesos constantemente.
- **Daemon manual con nohup**: funciona pero sin restart automático ni gestión de logs.
- **systemd service**: estándar, integrado con OS.

**Elección**: systemd.

**Razones**:
1. **Restart automático** si crashea
2. **Gestión de logs** centralizada (`journalctl`)
3. **Dependencias** explícitas (espera el montaje SMB antes de arrancar)
4. **Permisos** controlados (corre como usuario no-root)
5. **Auto-start** en boot configurable

### Por qué ntfy.sh y no Pushover/Slack/email

Alternativas:
- **Pushover**: $5 one-time por dispositivo, app paga
- **Telegram Bot**: gratis pero requiere crear bot + setup
- **Slack**: gratis pero dependés del workspace
- **Email**: confiable pero lento y ruidoso
- **ntfy.sh**: gratis, app nativa iOS, sin registro

**Elección**: ntfy.sh.

**Razones**:
1. **Realmente gratis**: sin tier free limitado
2. **Sin registro**: no necesitás cuenta
3. **App nativa de iOS** decente
4. **Self-hosteable**: si te preocupa la privacidad, podés correr tu propio ntfy server
5. **Simple API**: un POST con texto, sin OAuth ni nada

**Trade-off**: el topic es público (security through obscurity). Mitigación: usar topics largos y random (~12+ chars).

### Por qué archivos planos (.md, .txt) y no DB

Alternativas:
- **SQLite**: queryable, atómico
- **PostgreSQL**: más potente pero overkill
- **Archivos planos**: simple, portable, grep-able

**Elección**: archivos planos.

**Razones**:
1. **Cero lock-in**: los resúmenes son tuyos, en formato universal
2. **Editables con cualquier editor**: vim, Obsidian, VS Code
3. **Backup trivial**: copiás la carpeta y listo
4. **Búsqueda**: `grep -r "auditoría"` funciona out-of-the-box
5. **Integración**: Obsidian, Notion (importando markdown), cualquier markdown viewer

**Trade-off**: queries estructuradas son más difíciles ("dame todas las reuniones de 2026 donde apareció Juan"). Solución: si en algún momento querés esto, podés agregar una capa de indexación encima sin tocar los archivos planos.

---

## Flujo de datos

### Captura → procesamiento

1. Usuario graba con cualquier herramienta → archivo de audio/video local
2. Usuario sube via SMB al fileserver → archivo en `/srv/transcripciones/[contexto]/inbox/`
3. Watcher (en VM Whisper) detecta vía polling cada 10s
4. Watcher verifica que el archivo terminó de copiarse (size estable durante 2s)
5. Watcher mueve archivo a `procesando/`
6. Whisper transcribe con GPU → texto plano en memoria
7. Claude API recibe el texto → genera resumen estructurado
8. Watcher escribe `.md` y `.transcript.txt` al lado del audio
9. Watcher mueve los 3 archivos a `procesados/YYYY-MM/`
10. Watcher envía notificación a ntfy.sh
11. App ntfy en iPhone muestra notificación

### Manejo de errores

Cada paso puede fallar. El watcher tiene tres comportamientos:

**Errores recuperables** (overload de API, problemas de red):
- Retry automático con exponential backoff (10s, 20s, 40s, 80s, 160s)
- 5 reintentos antes de dar por perdido

**Errores no recuperables** (404, 401, archivo corrupto):
- Sin retry
- Archivo a `errores/` con `.error.log`
- Notificación de error al iPhone

**Crashes del watcher**:
- systemd lo reinicia automáticamente tras 30s
- El archivo que estaba en `procesando/` queda ahí (no se borra)
- En el próximo arranque, los archivos en `procesando/` no se re-detectan (porque buscamos solo en `inbox/`)
- **Recovery manual**: mover de `procesando/` a `inbox/` para reprocesar

### Auto-shutdown logic

Cada vuelta del loop principal (cada 10s):
1. Hay archivos en algún `inbox/` o `procesando/`? → marcar como activo
2. Si no hay actividad: calcular cuánto tiempo lleva sin actividad
3. Si pasaron `idle_minutes_before_shutdown` minutos → notificar + shutdown

Esto significa que la VM puede estar "esperando" archivos sin gastar GPU (la GPU solo se usa durante el procesamiento real).

---

## Seguridad

### Datos en reposo

- **Audio en el fileserver**: en disco del fileserver, accesible solo a usuarios del grupo SMB
- **API key**: en `/etc/whisper-server.env` con permisos `640`, owner `root:hefes`
- **Credenciales SMB**: en `/etc/samba/credentials-transcripciones` con permisos `600`, owner `root:root`
- **Transcripts y resúmenes**: en disco del fileserver

### Datos en tránsito

- **SMB entre Mac/iPhone y fileserver**: cifrado con SMB 3.0 (default en `vers=3.0` del fstab)
- **Llamadas a Claude API**: HTTPS (TLS)
- **Notificaciones a ntfy.sh**: HTTPS (TLS)

### Lo que NO se envía a la nube

- **El audio**: nunca sale de la red local
- **Las credenciales SMB**: nunca salen de la red local

### Lo que SÍ se envía a la nube

- **El texto del transcript**: se envía a Claude API. Anthropic NO entrena con datos de API por default.
- **Las notificaciones**: se envían a ntfy.sh con el contenido del título y mensaje (no incluye el resumen, solo metadatos como "archivo X procesado en Y minutos").

### Recomendaciones adicionales

1. **No expongas SMB a internet** (puerto 445). Mantenelo solo en LAN.
2. **Rotá la API key periódicamente** (cada 3-6 meses).
3. **Configurá billing limits en Anthropic** para limitar daño si la key se compromete.
4. **Backups del fileserver** son responsabilidad tuya. Los `.md` son lo importante.

---

## Performance esperada

### En GTX 1050 Ti (Pascal, 4 GB VRAM)

| Modelo | Audio 30 min | Audio 60 min | Calidad ES |
|--------|--------------|--------------|------------|
| tiny | ~30s | ~1 min | Mala |
| small | ~1 min | ~2 min | Aceptable |
| medium | ~3 min | ~6 min | **Buena** ⭐ |
| large-v3-turbo | ~5 min | ~10 min | Muy buena |
| large-v3 | ~8 min | ~15 min | Excelente |

Multiplicadores aproximados respecto al tiempo real:
- medium: ~10x más rápido que tiempo real
- large-v3: ~4x más rápido que tiempo real

### En GPUs más nuevas (RTX 30xx+)

Con Tensor Cores disponibles, podrías usar `compute_type="float16"` y ganar ~2x adicional. También podrías correr `large-v3` con calidad excelente sin penalización fuerte.

### Costo de Claude API por modelo

| Modelo | Costo por resumen de 1h |
|--------|--------------------------|
| claude-haiku-4-5 | ~$0.02 |
| claude-sonnet-4-5 | ~$0.10 |
| claude-opus-4-5 | ~$0.50 |

Para resúmenes técnicos y estructurados, Opus claramente vale la pena. Para volumen alto de transcripciones casuales, Sonnet es buen balance. Haiku es para casos donde no importa tanto la calidad.

---

## Extensibilidad

### Agregar un nuevo contexto

1. Crear prompt en `prompts/nombre.md`
2. Agregar entrada en `config.yaml` bajo `contexts:`
3. Crear carpetas en el fileserver: `inbox/`, `procesando/`, `procesados/`, `errores/`
4. Reiniciar el servicio

### Cambiar el modelo de transcripción

Editar `config.yaml`:
```yaml
whisper_model: large-v3-turbo
```

Y reiniciar. La primera vez descarga el modelo (~3 GB).

### Cambiar el modelo de Claude

Editar `config.yaml` por contexto:
```yaml
contexts:
  trabajo:
    model: claude-sonnet-4-5  # más barato
```

### Agregar más tipos de notificación

Modificar `notifier.py` para agregar funciones nuevas. O reemplazar la implementación con otro provider (Pushover, Telegram, etc.) manteniendo la interfaz.

### Integrar con otras herramientas

Algunas ideas:
- **Indexar en Obsidian**: montar el share SMB en `~/Obsidian/whisper-vault` y abrir como vault.
- **Webhook hacia n8n/Zapier**: agregar llamada HTTP en `process_file` después de éxito.
- **Integración con calendar**: cron job que sincronice meetings de Google Calendar con nombres de archivos esperados.
- **Speaker diarization**: integrar `pyannote.audio` para identificar quién dijo qué. Requiere más VRAM.
