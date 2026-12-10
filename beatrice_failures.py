"""Falhas do trabalhador, sem conteúdo de documentos, segredos ou repetição automática."""
import json
import os
import tempfile
import traceback
from datetime import datetime
from pathlib import Path


def exception_record(error):
    # Não serializar mensagem, locals ou linha fonte: podem conter documentos/tokens.
    return {
        'recorded_at': datetime.now().isoformat(timespec='seconds'),
        'exception_type': type(error).__name__,
        'errno': getattr(error, 'errno', None),
        'winerror': getattr(error, 'winerror', None),
        'frames': [{'module': Path(frame.filename).name, 'function': frame.name,
                    'line': frame.lineno}
                   for frame in traceback.extract_tb(error.__traceback__)[-24:]],
    }


def save_failure(path, error):
    path = Path(path)
    record = exception_record(error)
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                         dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(record, stream, ensure_ascii=False)
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
    return record


def run_guarded(worker, stop_event, failure_path, log=None):
    try:
        worker(stop_event, log)
        return True
    except Exception as error:
        try:
            save_failure(failure_path, error)
        except OSError:
            pass
        return False
