"""Eventos visuais locais: sem acesso a documentos, destinos ou e-mail."""
import json
import os
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

_LOCK = threading.Lock()
LIVE_KINDS = {'pdf', 'xml', 'boleto', 'xml em zip', 'xml em pasta'}


def event_from_log(line):
    message = str(line)[:700]
    text = ''.join(c for c in unicodedata.normalize('NFKD', message.casefold())
                   if not unicodedata.combining(c))
    if any(marker in text for marker in (
        'erro ao mover ', 'falha ao mover ', 'nao foi possivel mover ',
        'diretorio nao encontrado', 'erro lendo diretorio', 'erro processando zip de xml',
        'erro ao processar pdf ', 'erro ao salvar xml ',
    )):
        return {'type': 'problem', 'message': message}
    if text.startswith('arquivo ja existe no destino, ignorado:'):
        return {'type': 'duplicate', 'message': message}
    if text.startswith(('arquivo movido:', 'xml extraido e movido:')):
        return {'type': 'transferred', 'message': message}
    if text.startswith(('pdf movendo para:', 'xml movendo para:', 'boleto movendo para:')):
        return {'type': 'moving', 'message': message}
    return None


def publish_event(path, event):
    """Histórico limitado e troca atômica; falhas visuais nunca interrompem o monitor."""
    path = Path(path)
    temporary = None
    try:
        with _LOCK:
            try:
                history = json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(history, list):
                    history = []
            except (OSError, ValueError):
                history = []
            record = dict(event)
            record.update(id=str(time.time_ns()), at=time.time())
            record['message'] = str(record.get('message', ''))[:700]
            history = history[-63:] + [record]
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                             prefix=path.name + '.', suffix='.tmp', delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(history, stream, ensure_ascii=False)
            os.replace(temporary, path)
        return True
    except (OSError, TypeError, ValueError):
        return False
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


class NewPetEvents:
    def __init__(self, path):
        self.path = Path(path)
        self.seen = {item.get('id') for item in self._load()}

    def _load(self):
        try:
            if self.path.stat().st_size > 262144:
                return []
            history = json.loads(self.path.read_text(encoding='utf-8'))
            return [item for item in history[-64:] if isinstance(item, dict)
                    and isinstance(item.get('id'), str)] if isinstance(history, list) else []
        except (OSError, ValueError):
            return []

    def read(self):
        history = self._load()
        now = time.time()
        new = [item for item in history if item.get('id') not in self.seen
               and isinstance(item.get('at'), (int, float)) and 0 <= now - item['at'] <= 15]
        self.seen = {item.get('id') for item in history}
        return new
