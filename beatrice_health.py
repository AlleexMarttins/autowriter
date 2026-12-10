"""Diagnóstico somente de leitura: nunca reinicia ou movimenta documentos."""
from datetime import datetime

MESSAGES = {
    'healthy': 'Monitor respondendo.',
    'stalled': 'Monitor sem atualização há mais de 5 minutos. Pode estar travado; confira Status e os registros antes de reiniciar.',
    'stopped': 'A rotina de monitoramento foi encerrada. O ícone aberto não significa que os arquivos estão sendo processados.',
    'unknown': 'Não foi possível confirmar a atividade do monitor.',
}


def assess_health(status, *, now=None, worker_alive=None):
    now = now or datetime.now()
    if worker_alive is False:
        return {'state': 'stopped', 'message': MESSAGES['stopped'], 'age_seconds': None}
    try:
        if not isinstance(status, dict):
            raise ValueError('invalid status')
        stamp = datetime.fromisoformat(str(status.get('updated_at') or ''))
        age = (now - stamp).total_seconds()
        if age < -60:
            raise ValueError('future timestamp')
        try:
            interval = max(1, min(3600, int(status.get('scan_interval_seconds', 5))))
        except (ValueError, TypeError, OverflowError):
            interval = 5
        limit = 300 if status.get('busy') else max(300, interval + 120)
        state = 'stalled' if age >= limit else 'healthy'
        return {'state': state, 'message': MESSAGES[state], 'age_seconds': max(0, int(age))}
    except (TypeError, ValueError, OverflowError):
        return {'state': 'unknown', 'message': MESSAGES['unknown'], 'age_seconds': None}


class HealthTransitions:
    """Um aviso por incidente, sem repetir a cada consulta ou erro de leitura."""
    def __init__(self):
        self.last = None

    def changed(self, state):
        if state == 'unknown' or state == self.last:
            return False
        previous, self.last = self.last, state
        return state in {'stalled', 'stopped'} or (state == 'healthy' and previous in {'stalled', 'stopped'})
