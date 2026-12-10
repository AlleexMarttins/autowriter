"""Alternância de presença; não confunde uma animação com prova de saúde."""


class PresenceSchedule:
    INTERVAL = 3600

    def __init__(self, now):
        self.next_due = now + self.INTERVAL
        self.index = 0

    def choose(self, now, *, idle, healthy):
        if not idle or not healthy or now < self.next_due:
            return None
        return ('peek_taskbar', 'peek_window')[self.index]

    def shown(self, now):
        # Sem compensar horas passadas em suspensão com aparições consecutivas.
        self.next_due = now + self.INTERVAL
        self.index = 1 - self.index


def presence_position(pose, area, window, size):
    """Retorna x, y e espelhamento; coordenadas lógicas, limites exclusivos."""
    left, top, right, bottom = area
    width, height = size
    if pose == 'peek_taskbar':
        return max(left, right - width - 20), bottom - height, False
    if not window or right - left < width or bottom - top < height:
        return None
    wl, wt, wr, wb = window
    y = max(top, min(wt + 32, bottom - height))
    if right - wr >= width:
        return wr - 2, y, False
    # Se não há espaço fora da janela, a personagem espia para dentro da borda.
    return max(left, min(wr, right) - width), y, True


