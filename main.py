"""
CLI manual para procesar un archivo de audio en un contexto específico.
Útil para testing, debugging, o procesamiento ad-hoc sin el watcher.

Uso: uv run main.py <contexto> <archivo_audio>
Ejemplo: uv run main.py trabajo /mnt/transcripciones/trabajo/inbox/reunion.mkv
"""

import sys
from pathlib import Path

from transcriber import Config, process_audio


def main():
    if len(sys.argv) != 3:
        print("Uso: uv run main.py <contexto> <archivo_audio>")
        print()
        print("Contextos disponibles:")
        config = Config()
        for name in config.contexts:
            print(f"  - {name}")
        sys.exit(1)

    context_name = sys.argv[1]
    audio_path = Path(sys.argv[2])

    if not audio_path.exists():
        print(f"❌ No existe el archivo: {audio_path}")
        sys.exit(1)

    config = Config()

    if context_name not in config.contexts:
        print(f"❌ Contexto desconocido: {context_name}")
        print(f"Disponibles: {list(config.contexts.keys())}")
        sys.exit(1)

    context = config.contexts[context_name]

    transcript, summary = process_audio(audio_path, context, config.settings)

    # Guardar resumen al lado del archivo de audio
    output_md = audio_path.with_suffix(".md")
    output_md.write_text(f"# Resumen: {audio_path.stem}\n\n{summary}\n")

    output_txt = audio_path.with_suffix(".transcript.txt")
    output_txt.write_text(transcript)

    print(f"📄 Resumen: {output_md}")
    print(f"📝 Transcripción: {output_txt}")


if __name__ == "__main__":
    main()
