"""
Servicio que monitorea los inboxes de cada contexto, procesa archivos
nuevos y los organiza en procesados/. Auto-apaga la VM cuando no hay
actividad por N minutos.

Uso: uv run watcher.py
"""

import shutil
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path

from transcriber import Config, ContextConfig, GlobalSettings, process_audio
from notifier import notify_success, notify_error, notify_shutdown


# Polling interval para chequear inboxes (segundos)
POLL_INTERVAL_SECONDS = 10

# Tiempo de espera tras detectar un archivo, para asegurarse que la copia terminó
SETTLE_SECONDS = 5

# Tiempo entre chequeos de tamaño para confirmar que el archivo terminó de copiarse
SIZE_CHECK_INTERVAL = 2

# Días que se conservan los archivos de audio en procesados/ antes de borrarse
AUDIO_RETENTION_DAYS = 5

# Cada cuánto correr el cleanup automático (segundos)
CLEANUP_INTERVAL_SECONDS = 3600  # 1 hora

# Bandera global para shutdown limpio (Ctrl+C)
_shutdown_requested = False


def signal_handler(signum, frame):
    global _shutdown_requested
    print("\n🛑 Señal de cierre recibida, terminando...")
    _shutdown_requested = True


def is_audio_file(path: Path, audio_extensions: set[str]) -> bool:
    """Verifica si el archivo tiene extensión de audio/video reconocida."""
    return path.suffix.lower() in audio_extensions


def file_is_settled(path: Path) -> bool:
    """
    Verifica que el archivo terminó de copiarse comparando su tamaño
    en dos lecturas separadas. Útil con SMB donde la transferencia es lenta.
    """
    try:
        size1 = path.stat().st_size
        time.sleep(SIZE_CHECK_INTERVAL)
        size2 = path.stat().st_size
        return size1 == size2 and size1 > 0
    except FileNotFoundError:
        return False


def get_archive_dir(base: Path, archive_by_month: bool) -> Path:
    """Devuelve la carpeta destino, creando subcarpeta YYYY-MM si está habilitado."""
    if archive_by_month:
        month_dir = base / datetime.now().strftime("%Y-%m")
        month_dir.mkdir(parents=True, exist_ok=True)
        return month_dir
    return base


def find_pending_files(context: ContextConfig, audio_extensions: set[str]) -> list[Path]:
    """Lista archivos de audio en el inbox de un contexto."""
    if not context.inbox.exists():
        return []
    return sorted([
        f for f in context.inbox.iterdir()
        if f.is_file() and is_audio_file(f, audio_extensions)
    ])


def process_file(audio_path: Path, context: ContextConfig,
                 settings: GlobalSettings) -> bool:
    """
    Procesa un archivo: lo mueve por las carpetas según el flujo,
    genera transcripción y resumen, y maneja errores.

    Devuelve True si el procesamiento fue exitoso.
    """
    print(f"\n{'='*60}")
    print(f"📥 Detectado: {audio_path.name} (contexto: {context.name})")
    print(f"{'='*60}")

    # Esperar a que termine la copia (settle)
    print(f"⏸️  Esperando {SETTLE_SECONDS}s para confirmar copia completa...")
    time.sleep(SETTLE_SECONDS)

    if not file_is_settled(audio_path):
        print(f"⚠️  El archivo aún se está copiando, esperando otro ciclo...")
        return False  # se reintenta en el próximo poll

    start_time = time.time()
    procesando_path = context.procesando / audio_path.name

    try:
        # Mover a procesando/
        shutil.move(str(audio_path), str(procesando_path))
        print(f"➡️  Movido a procesando/")

        # Transcribir + resumir
        transcript, summary = process_audio(procesando_path, context, settings)

        # Generar archivos de salida en procesando/ (al lado del audio)
        md_path = procesando_path.with_suffix(".md")
        txt_path = procesando_path.with_suffix(".transcript.txt")

        md_path.write_text(
            f"# Resumen: {procesando_path.stem}\n\n{summary}\n"
        )
        txt_path.write_text(transcript)

        # Mover todo (audio + md + txt) a procesados/YYYY-MM/
        archive_dir = get_archive_dir(context.procesados, True)
        for f in [procesando_path, md_path, txt_path]:
            shutil.move(str(f), str(archive_dir / f.name))

        elapsed_minutes = (time.time() - start_time) / 60
        print(f"✅ Listo en {elapsed_minutes:.1f} min → {archive_dir}")

        # Notificar éxito
        notify_success(
            topic=settings.ntfy_topic,
            context_name=context.name,
            audio_filename=audio_path.name,
            elapsed_minutes=elapsed_minutes,
            base_url=settings.ntfy_url,
        )
        return True

    except Exception as e:
        error_msg = f"{type(e).__name__}: {e}"
        print(f"❌ ERROR: {error_msg}")

        # Mover archivo a errores/ con un .error.log al lado
        error_dir = context.errores
        error_dir.mkdir(parents=True, exist_ok=True)

        # El archivo puede estar en procesando/ si llegó hasta ahí, o todavía en inbox
        for source in [procesando_path, audio_path]:
            if source.exists():
                try:
                    shutil.move(str(source), str(error_dir / source.name))
                except Exception:
                    pass
                break

        # Guardar log del error
        error_log = error_dir / f"{audio_path.stem}.error.log"
        error_log.write_text(f"Error procesando {audio_path.name}\n\n{error_msg}\n")

        # Notificar error
        notify_error(
            topic=settings.ntfy_topic,
            context_name=context.name,
            audio_filename=audio_path.name,
            error_message=error_msg,
            base_url=settings.ntfy_url,
        )
        return False


def has_active_work(config: Config) -> bool:
    """Verifica si hay archivos en algún inbox o procesando de cualquier contexto."""
    for context in config.contexts.values():
        if find_pending_files(context, config.settings.audio_extensions):
            return True
        # Archivos en procesando/ también cuentan como actividad reciente
        if context.procesando.exists() and any(context.procesando.iterdir()):
            return True
    return False


def cleanup_old_audios(config: Config) -> int:
    """
    Borra archivos de audio en procesados/ con más de N días de antigüedad.
    Conserva los .md y .transcript.txt asociados.
    Devuelve la cantidad de archivos borrados.
    """
    cutoff = time.time() - (AUDIO_RETENTION_DAYS * 86400)
    deleted_count = 0
    audio_extensions = config.settings.audio_extensions

    for context in config.contexts.values():
        if not context.procesados.exists():
            continue

        # Recorremos recursivamente (incluye subcarpetas YYYY-MM)
        for audio_file in context.procesados.rglob("*"):
            if not audio_file.is_file():
                continue
            if audio_file.suffix.lower() not in audio_extensions:
                continue

            try:
                mtime = audio_file.stat().st_mtime
                if mtime < cutoff:
                    audio_file.unlink()
                    deleted_count += 1
                    print(f"🗑️  Borrado (>{AUDIO_RETENTION_DAYS} días): {audio_file.name}")
            except OSError as e:
                print(f"⚠️  No se pudo borrar {audio_file.name}: {e}")

    return deleted_count


def shutdown_vm(config: Config):
    """Notifica y apaga la VM."""
    idle = config.settings.idle_minutes_before_shutdown
    print(f"\n💤 Sin actividad por {idle} min. Apagando VM...")
    notify_shutdown(
        topic=config.settings.ntfy_topic,
        idle_minutes=idle,
        base_url=config.settings.ntfy_url,
    )
    # Pequeña pausa para que la notificación salga antes del shutdown
    time.sleep(2)
    subprocess.run(["sudo", "/sbin/shutdown", "-h", "now"], check=False)


def main():
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    print("🚀 Iniciando watcher...")
    config = Config()

    print(f"📁 Contextos monitoreados:")
    for name, ctx in config.contexts.items():
        print(f"   • {name}: {ctx.inbox}")

    print(f"⏱️  Polling cada {POLL_INTERVAL_SECONDS}s")
    print(f"💤 Auto-shutdown tras {config.settings.idle_minutes_before_shutdown} min sin actividad")
    print(f"🔔 Notificaciones a topic: {config.settings.ntfy_topic}\n")

    last_activity_time = time.time()
    last_cleanup_time = time.time()

    # Cleanup inicial al arrancar
    print("🧹 Ejecutando cleanup inicial...")
    deleted = cleanup_old_audios(config)
    if deleted > 0:
        print(f"✅ Cleanup: {deleted} archivo(s) borrado(s)")
    else:
        print("✅ Cleanup: nada que borrar")
    print()

    while not _shutdown_requested:
        any_processed = False

        for context in config.contexts.values():
            if _shutdown_requested:
                break

            pending = find_pending_files(context, config.settings.audio_extensions)
            for audio_path in pending:
                if _shutdown_requested:
                    break
                success = process_file(audio_path, context, config.settings)
                if success:
                    any_processed = True
                    last_activity_time = time.time()

        # Cleanup periódico
        if time.time() - last_cleanup_time >= CLEANUP_INTERVAL_SECONDS:
            print("🧹 Ejecutando cleanup periódico...")
            deleted = cleanup_old_audios(config)
            if deleted > 0:
                print(f"✅ Cleanup: {deleted} archivo(s) borrado(s)")
            last_cleanup_time = time.time()

        # Auto-shutdown check
        if has_active_work(config):
            last_activity_time = time.time()
        else:
            idle_seconds = time.time() - last_activity_time
            idle_threshold = config.settings.idle_minutes_before_shutdown * 60
            if idle_seconds >= idle_threshold:
                shutdown_vm(config)
                break  # por las dudas, aunque shutdown_vm no debería retornar

        # Dormir hasta próximo poll
        for _ in range(POLL_INTERVAL_SECONDS):
            if _shutdown_requested:
                break
            time.sleep(1)

    print("👋 Watcher terminado")


if __name__ == "__main__":
    main()
