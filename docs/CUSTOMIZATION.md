# Personalización

Cómo adaptar el sistema a tus necesidades específicas.

---

## Agregar un nuevo contexto

Los contextos son aislados: cada uno tiene su propia carpeta, su propio prompt, y procesa archivos independientemente.

### Paso 1 — Crear el prompt

Crear `prompts/mi-nuevo-contexto.md`. Estructura recomendada:

```markdown
Eres un [rol específico]. Vas a generar un resumen de [tipo de contenido] en [idioma].

## Contexto

[Describir el contexto de uso: qué tipo de grabaciones, quién las hace, para qué]

## Reglas de estilo

1. [Reglas específicas sobre formato, terminología, etc.]
2. [...]

## Estructura del resumen

### Sección 1
Qué contenido va acá.

### Sección 2
[...]

---

## Transcripción

{transcript}
```

**Importante**: el placeholder `{transcript}` es donde se inyecta el texto transcrito por Whisper. Debe aparecer exactamente así.

### Paso 2 — Agregar al config.yaml

```yaml
contexts:
  # contextos existentes...

  mi-nuevo-contexto:
    inbox: /mnt/transcripciones/mi-nuevo-contexto/inbox
    procesando: /mnt/transcripciones/mi-nuevo-contexto/procesando
    procesados: /mnt/transcripciones/mi-nuevo-contexto/procesados
    errores: /mnt/transcripciones/mi-nuevo-contexto/errores
    prompt_file: prompts/mi-nuevo-contexto.md
    model: claude-opus-4-5
```

### Paso 3 — Crear las carpetas en el fileserver

Por SSH al fileserver:

```bash
cd /srv/transcripciones
mkdir -p mi-nuevo-contexto/{inbox,procesando,procesados,errores}
chown -R nasuser:yonigroup mi-nuevo-contexto
chmod -R 2775 mi-nuevo-contexto
```

### Paso 4 — Reiniciar el servicio

```bash
sudo systemctl restart whisper-watcher.service
```

Verificar que detectó el contexto nuevo:

```bash
sudo journalctl -u whisper-watcher.service -n 30
```

Tenés que ver "mi-nuevo-contexto" en la lista de contextos monitoreados.

---

## Ejemplos de contextos útiles

### Entrevistas de trabajo / Recruitment

```markdown
Eres un especialista en talent acquisition. Vas a generar un resumen estructurado de una entrevista de trabajo.

## Estructura

### Candidato
Nombre, posición a la que aplica, fecha.

### Background profesional
Resumen de experiencia previa según relato del candidato.

### Skills técnicas demostradas
Tecnologías mencionadas con nivel aparente (mencionó vs demostró).

### Soft skills observadas
Comunicación, claridad, ejemplos concretos vs respuestas vagas.

### Red flags
Cosas que llamaron la atención negativamente.

### Green flags
Cosas que destacaron positivamente.

### Preguntas que hizo el candidato
Lo que pregunta sobre la empresa/rol dice mucho.

### Fit cultural percibido
Match con valores/forma de trabajar de la empresa.

### Recomendación
Avanzar / no avanzar / dudoso, con justificación.

### Próximos pasos
Si se decide avanzar.

---

## Transcripción

{transcript}
```

### Podcasts / Episodios para procesar

```markdown
Eres un asistente que extrae los insights más valiosos de podcasts.

## Estructura

### Episodio
Título (si se menciona), invitado, host, fecha aproximada.

### Tesis central
La idea principal en 2-3 líneas.

### Argumentos clave
Los 3-5 puntos más importantes desarrollados.

### Frases textuales destacadas
"Las que vale la pena anotar literalmente"

### Recursos mencionados
Libros, papers, sitios, personas que el invitado u host recomiendan.

### Conexiones con otros conceptos
Si el invitado conecta el tema con otras ideas, capturarlo.

### Mi take
[No completar - dejar vacío para que el usuario lo llene después]

---

## Transcripción

{transcript}
```

### Llamadas con clientes / Sales

```markdown
Eres un asistente de account management. Vas a procesar la grabación de una llamada con un cliente.

## Estructura

### Cliente
Empresa, persona, rol.

### Etapa del deal / relación
Discovery / negociación / renovación / soporte / etc.

### Pain points expresados
Problemas concretos que el cliente menciona.

### Objeciones planteadas
"Es muy caro", "no tengo tiempo", "ya usamos otra herramienta", etc.

### Necesidades implícitas detectadas
Cosas que el cliente no dijo pero quedaron claras entre líneas.

### Decision makers identificados
Quién decide, quién influye, quién bloquea.

### Próximos pasos comprometidos
Lo que se prometió hacer y para cuándo.

### Riesgos del deal
Por qué podría no cerrarse.

### Oportunidades adicionales
Productos/servicios extra que podrían ofrecerse.

---

## Transcripción

{transcript}
```

### Sesiones de terapia / coaching personal

(Si lo usás para tus propias notas)

```markdown
Eres un asistente que ayuda a estructurar reflexiones personales de sesiones de coaching/terapia.

## Estructura

### Temas trabajados hoy
Los puntos principales abordados.

### Insights nuevos
Realizaciones o conexiones que aparecieron.

### Patrones identificados
Comportamientos, emociones, situaciones recurrentes.

### Estrategias / herramientas aprendidas
Técnicas concretas para aplicar.

### Tareas / experimentos sugeridos
- [ ] Acción específica - Para cuándo

### Emociones predominantes en la sesión
Cómo me sentí durante.

### Notas para próxima sesión
Cosas que quiero traer la próxima vez.

---

## Transcripción

{transcript}
```

---

## Cambiar el modelo de Whisper

Los modelos disponibles, ordenados de rápido a preciso:

| Modelo | VRAM | Velocidad | Calidad | Recomendado para |
|--------|------|-----------|---------|------------------|
| tiny | 1 GB | Muy rápido | Mala | Tests rápidos |
| base | 1 GB | Rápido | Aceptable | Inglés con audio perfecto |
| small | 2 GB | Rápido | Buena | Notas casuales |
| medium | 2 GB | Medio | **Muy buena** | **Default recomendado** |
| large-v3-turbo | 3 GB | Medio | Excelente | Mejor calidad sin penalización fuerte |
| large-v3 | 4 GB | Lento | Máxima | Audios difíciles, precisión crítica |

Cambiar en `config.yaml`:

```yaml
settings:
  whisper_model: large-v3-turbo
```

Reiniciar:

```bash
sudo systemctl restart whisper-watcher.service
```

**Nota**: la primera vez con un modelo nuevo, lo descarga (~1.5-3 GB). Tardará más en arrancar.

---

## Cambiar el modelo de Claude

Por contexto, podés usar modelos diferentes:

```yaml
contexts:
  trabajo:
    model: claude-opus-4-5      # más caro, mejor calidad

  facultad-clases-generales:
    model: claude-sonnet-4-5    # más barato, calidad muy buena para clases regulares

  notas-rapidas:
    model: claude-haiku-4-5     # más barato aún, suficiente para resúmenes simples
```

Costo aproximado por resumen de 1 hora de audio:
- Opus: ~$0.50
- Sonnet: ~$0.10
- Haiku: ~$0.02

Para volumen alto (varias horas semanales), Sonnet es muy buen balance. Reservá Opus para reuniones críticas.

---

## Ajustar el tiempo de auto-shutdown

En `config.yaml`:

```yaml
settings:
  idle_minutes_before_shutdown: 30  # cambiar el valor
```

Recomendaciones:
- **5-10 min**: agresivo, ahorra al máximo. Útil si la VM está en un server con consumo alto.
- **15 min**: balance recomendado.
- **30-60 min**: conservador, te da margen si te olvidás archivos pendientes.
- **9999 min**: prácticamente desactivado, para cuando estás haciendo desarrollo o testing.

---

## Ajustar el cleanup automático

### Cambiar días de retención

En `watcher.py`:

```python
AUDIO_RETENTION_DAYS = 5  # cambiar
```

Reiniciar servicio.

### Desactivar cleanup completamente

Comentar las líneas de cleanup en `watcher.py`:

```python
# Cleanup inicial al arrancar
# print("🧹 Ejecutando cleanup inicial...")
# deleted = cleanup_old_audios(config)
# ...
```

Pero ojo, los archivos van a acumularse indefinidamente.

### Cleanup que también borra transcripts

Si querés que se borre TODO (audio + .md + .transcript.txt) después de N días:

Modificar `cleanup_old_audios` en `watcher.py`:

```python
def cleanup_old_audios(config: Config) -> int:
    cutoff = time.time() - (AUDIO_RETENTION_DAYS * 86400)
    deleted_count = 0
    # Quitamos el filtro de extensiones
    # audio_extensions = config.settings.audio_extensions

    for context in config.contexts.values():
        if not context.procesados.exists():
            continue

        for file in context.procesados.rglob("*"):
            if not file.is_file():
                continue
            # YA NO FILTRAMOS por extensión

            try:
                mtime = file.stat().st_mtime
                if mtime < cutoff:
                    file.unlink()
                    deleted_count += 1
                    print(f"🗑️  Borrado: {file.name}")
            except OSError as e:
                print(f"⚠️  No se pudo borrar {file.name}: {e}")

    return deleted_count
```

**No recomendado** porque perdés los resúmenes que probablemente quieras mantener.

---

## Personalizar las notificaciones

### Cambiar a Pushover en lugar de ntfy

Reemplazar contenido de `notifier.py` con cliente Pushover. Ejemplo:

```python
import requests

PUSHOVER_USER_KEY = "tu-user-key"
PUSHOVER_API_TOKEN = "tu-app-token"

def send_notification(title, message, priority=0):
    requests.post("https://api.pushover.net/1/messages.json", data={
        "token": PUSHOVER_API_TOKEN,
        "user": PUSHOVER_USER_KEY,
        "title": title,
        "message": message,
        "priority": priority,
    })
```

Y adaptar `notify_success`, `notify_error`, `notify_shutdown` para usar esta función.

### Notificar también a Slack

Agregar en `notifier.py`:

```python
SLACK_WEBHOOK = "https://hooks.slack.com/services/..."

def notify_slack(message):
    requests.post(SLACK_WEBHOOK, json={"text": message})
```

Y llamar `notify_slack()` además de `notify_success()` en `watcher.py`.

### Notificar por email

Usar `smtplib` (built-in Python):

```python
import smtplib
from email.mime.text import MIMEText

def notify_email(subject, body):
    msg = MIMEText(body)
    msg['Subject'] = subject
    msg['From'] = "whisper@tudominio.com"
    msg['To'] = "vos@tudominio.com"

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login("usuario", "password")
        server.send_message(msg)
```

---

## Cambiar el directorio raíz

Por default todo está en `/mnt/transcripciones`. Para cambiarlo (ej: usar `/data/grabaciones`):

1. Editar `/etc/fstab` con el nuevo punto de montaje
2. Editar `config.yaml` con los nuevos paths de cada contexto
3. Reiniciar el servicio

---

## Procesar archivos con metadatos en el nombre

Convención recomendada de naming:

```
YYYY-MM-DD_HHMM_descripcion.ext
```

Ejemplos:
- `2026-05-15_1430_planning-Q3.mkv`
- `2026-05-16_0900_clase-12-iso27001.m4a`

Esto te ayuda a:
- Encontrar archivos por fecha
- Identificar el contenido sin abrirlos
- Ordenar alfabéticamente == ordenar cronológicamente

El sistema usa el nombre del archivo (sin extensión) como título del resumen, así que un buen naming hace los resúmenes más útiles.

---

## Integrar con Obsidian

Si usás [Obsidian](https://obsidian.md) como segundo cerebro:

### Opción 1 — Vault directo en el share

1. Montar el share SMB en tu Mac
2. Abrir `/Volumes/transcripciones` como vault en Obsidian
3. Todos tus `.md` quedan navegables, searchables, linkeables

### Opción 2 — Sync a un vault local

Usar `rsync` o un cron job en tu Mac:

```bash
# En crontab
0 * * * * rsync -a /Volumes/transcripciones/ ~/Obsidian/whisper-vault/
```

### Tip: tags automáticos

Modificar el prompt para que Claude agregue tags al final del resumen:

```markdown
## Tags

#contexto/trabajo #empresa/xyz #proyecto/migracion-gcp #2026-05
```

Después en Obsidian podés filtrar por tags.

---

## Optimizar costos de Claude API

### Por contexto, usar el modelo más barato que sirva

- **Reuniones críticas de trabajo**: Opus
- **Clases de facultad**: Sonnet (suele alcanzar)
- **Notas personales**: Haiku

### Reducir el max_tokens

En `transcriber.py`, función `summarize`:

```python
message = client.messages.create(
    model=context.model,
    max_tokens=2000,  # default era 4000
    ...
)
```

Si tus resúmenes nunca son tan largos, reducir esto. **Pero ojo**: si el resumen necesita más tokens, queda truncado.

### Cachear prompts (cuando lo tengas activo)

Anthropic ofrece [prompt caching](https://docs.claude.com/en/docs/build-with-claude/prompt-caching) que reduce costos hasta 90% en partes del prompt que se repiten. Como nuestro prompt es siempre el mismo (solo cambia el `{transcript}`), es candidato perfecto.

Modificar `summarize` en `transcriber.py`:

```python
message = client.messages.create(
    model=context.model,
    max_tokens=4000,
    messages=[{
        "role": "user",
        "content": [
            {
                "type": "text",
                "text": context.prompt_template.split("{transcript}")[0],
                "cache_control": {"type": "ephemeral"}
            },
            {
                "type": "text",
                "text": transcript + context.prompt_template.split("{transcript}")[1]
            }
        ]
    }]
)
```

Esto cachea el prompt fijo y solo paga el transcript dinámico en cada llamada.

---

## Cambiar el idioma de transcripción

Por defecto está en español. Para procesar audio en otros idiomas, editá `config.yaml`:

```yaml
settings:
  whisper_language: en  # inglés
```

Códigos comunes:
- `es`: español
- `en`: inglés
- `pt`: portugués
- `fr`: francés
- `it`: italiano
- `de`: alemán

Para auto-detección:

```yaml
settings:
  whisper_language: null
```

(Whisper detecta automáticamente, pero es ~5% más lento)

### Multi-idioma por contexto

Si tenés contextos en distintos idiomas, la solución más limpia es modificar el código para permitir override por contexto.

En `config.yaml`:

```yaml
contexts:
  trabajo:
    language: es
    # ...
  english-podcasts:
    language: en
    # ...
```

Y modificar `ContextConfig` y `transcribe()` para usar `context.language` en lugar del global. Es un patch de ~10 líneas.

---

## Encontrar info rápido en tus resúmenes

Buscar texto en todos los `.md`:

```bash
grep -r "ISO 27001" /mnt/transcripciones/*/procesados/
```

Buscar por fecha:

```bash
ls /mnt/transcripciones/trabajo/procesados/2026-05/
```

Buscar resúmenes que mencionen una persona:

```bash
grep -lr "Juan" /mnt/transcripciones/*/procesados/
```

Listar action items pendientes (formato `- [ ]`):

```bash
grep -r "^- \[ \]" /mnt/transcripciones/*/procesados/
```

Si esto se vuelve frecuente, considerá indexar con herramientas como `ripgrep`, `fzf`, o un wrapper más cómodo como Obsidian.
