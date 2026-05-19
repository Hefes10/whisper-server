"""
Núcleo del sistema: transcripción + resumen.
Carga la configuración global y expone funciones para procesar archivos.
"""

import os
import random
import time
from dataclasses import dataclass
from pathlib import Path

import yaml


def setup_cuda_libs():
    """Agrega las librerías CUDA empaquetadas de nvidia-* al LD_LIBRARY_PATH.

    Necesario porque ctranslate2 (motor de faster-whisper) requiere libcublas
    y libcudnn pero no las trae embebidas. Las instalamos via pip como paquetes
    nvidia-cublas-cu12 y nvidia-cudnn-cu12 y las exponemos aquí.
    """
    import importlib.util
    libs_paths = []
    for pkg in ["nvidia.cublas.lib", "nvidia.cudnn.lib"]:
        spec = importlib.util.find_spec(pkg)
        if spec and spec.submodule_search_locations:
            libs_paths.append(spec.submodule_search_locations[0])
    if libs_paths:
        existing = os.environ.get("LD_LIBRARY_PATH", "")
        new_path = ":".join(libs_paths + ([existing] if existing else []))
        os.environ["LD_LIBRARY_PATH"] = new_path


setup_cuda_libs()

from faster_whisper import WhisperModel  # noqa: E402
import anthropic  # noqa: E402


PROJECT_ROOT = Path(__file__).parent.resolve()
CONFIG_PATH = PROJECT_ROOT / "config.yaml"

# Configuración de reintentos para errores transitorios de la API
MAX_RETRIES = 5
BASE_DELAY_SECONDS = 10
MAX_DELAY_SECONDS = 300  # 5 minutos máximo entre reintentos


@dataclass
class ContextConfig:
    """Configuración de un contexto específico (trabajo, auditoria, etc.)."""
    name: str
    inbox: Path
    procesando: Path
    procesados: Path
    errores: Path
    prompt_template: str
    model: str


@dataclass
class GlobalSettings:
    """Configuración global del sistema."""
    whisper_model: str
    whisper_compute_type: str
    whisper_device: str
    whisper_language: str
    archive_by_month: bool
    idle_minutes_before_shutdown: int
    ntfy_topic: str
    ntfy_url: str
    audio_extensions: set[str]


class Config:
    """Carga y expone la configuración del sistema."""

    def __init__(self, config_path: Path = CONFIG_PATH):
        with open(config_path) as f:
            raw = yaml.safe_load(f)

        s = raw["settings"]
        self.settings = GlobalSettings(
            whisper_model=s["whisper_model"],
            whisper_compute_type=s["whisper_compute_type"],
            whisper_device=s["whisper_device"],
            whisper_language=s["whisper_language"],
            archive_by_month=s["archive_by_month"],
            idle_minutes_before_shutdown=s["idle_minutes_before_shutdown"],
            ntfy_topic=s["ntfy_topic"],
            ntfy_url=s["ntfy_url"],
            audio_extensions=set(s["audio_extensions"]),
        )

        self.contexts: dict[str, ContextConfig] = {}
        for name, cfg in raw["contexts"].items():
            prompt_path = PROJECT_ROOT / cfg["prompt_file"]
            self.contexts[name] = ContextConfig(
                name=name,
                inbox=Path(cfg["inbox"]),
                procesando=Path(cfg["procesando"]),
                procesados=Path(cfg["procesados"]),
                errores=Path(cfg["errores"]),
                prompt_template=prompt_path.read_text(),
                model=cfg["model"],
            )


# Instancia global del modelo Whisper (se carga una vez, se reutiliza)
_whisper_model: WhisperModel | None = None


def get_whisper_model(settings: GlobalSettings) -> WhisperModel:
    """Devuelve el modelo Whisper, cargándolo solo la primera vez."""
    global _whisper_model
    if _whisper_model is None:
        print(f"⏳ Cargando modelo Whisper ({settings.whisper_model}, "
              f"{settings.whisper_compute_type}) en {settings.whisper_device}...")
        _whisper_model = WhisperModel(
            settings.whisper_model,
            device=settings.whisper_device,
            compute_type=settings.whisper_compute_type,
        )
    return _whisper_model


def transcribe(audio_path: Path, settings: GlobalSettings) -> str:
    """Transcribe un archivo de audio a texto."""
    model = get_whisper_model(settings)
    print(f"🎙️  Transcribiendo {audio_path.name}...")
    start = time.time()
    segments, info = model.transcribe(
        str(audio_path),
        language=settings.whisper_language,
        vad_filter=True,
    )
    transcript = " ".join(segment.text.strip() for segment in segments)
    elapsed = time.time() - start
    print(f"✅ Transcripción completada en {elapsed/60:.1f} min "
          f"({len(transcript)} caracteres)")
    return transcript


def summarize(transcript: str, context: ContextConfig) -> str:
    """
    Genera un resumen del transcript usando el prompt del contexto.
    Reintenta automáticamente en errores transitorios (overload, rate limit, red).
    """
    print(f"🤖 Generando resumen con {context.model} (contexto: {context.name})...")
    client = anthropic.Anthropic()

    last_exception = None
    for attempt in range(MAX_RETRIES):
        try:
            message = client.messages.create(
                model=context.model,
                max_tokens=4000,
                messages=[{
                    "role": "user",
                    "content": context.prompt_template.format(transcript=transcript),
                }],
            )
            if attempt > 0:
                print(f"✅ Resumen generado en intento {attempt + 1}")
            return message.content[0].text

        except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
            last_exception = e

            # Determinar si el error es retriable
            status_code = getattr(e, 'status_code', None)
            is_retriable = (
                isinstance(e, anthropic.APIConnectionError) or
                status_code in (429, 500, 502, 503, 529)
            )

            if not is_retriable:
                # Error no recuperable (ej: 401 auth, 400 bad request), abortamos
                raise

            if attempt == MAX_RETRIES - 1:
                # Se agotaron los reintentos
                print(f"❌ Falló después de {MAX_RETRIES} intentos")
                raise

            # Calcular delay con exponential backoff + jitter
            delay = min(
                BASE_DELAY_SECONDS * (2 ** attempt),
                MAX_DELAY_SECONDS
            )
            # Jitter: variación aleatoria del 0-25% para evitar thundering herd
            jitter = random.uniform(0, delay * 0.25)
            actual_delay = delay + jitter

            print(f"⚠️  Error de API (intento {attempt + 1}/{MAX_RETRIES}): {type(e).__name__}")
            print(f"   Reintentando en {actual_delay:.0f}s...")
            time.sleep(actual_delay)

    # Si por alguna razón salimos del loop sin retornar ni rerraisar
    raise last_exception


def process_audio(audio_path: Path, context: ContextConfig,
                  settings: GlobalSettings) -> tuple[str, str]:
    """
    Procesa un archivo de audio: transcribe y genera resumen.
    Devuelve (transcript, summary).
    """
    transcript = transcribe(audio_path, settings)
    summary = summarize(transcript, context)
    return transcript, summary
