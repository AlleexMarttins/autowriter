"""Assistente visual de transferência, somente leitura do estado e do log."""
import json
import time
import unicodedata
import tempfile
from bisect import bisect_right
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSize, QEventLoop
from PySide6.QtGui import QMovie, QImage, QPixmap
from PySide6.QtWidgets import QApplication, QWidget, QLabel, QVBoxLayout, QMenu
from PIL import Image, ImageChops
from beatrice_events import NewPetEvents, event_from_log

ASSETS = {
    key: f'assets/animations/production-v2/beatrice-{key}-v2.gif'
    for key in ('greeting', 'inspection', 'concern')
}
ASSETS['success'] = 'assets/animations/production-v2/beatrice-success-v3.gif'


def transparent_frame(source, *, background_cutoff=None):
    """Remove somente o branco ligado à borda, preservando áreas brancas fechadas."""
    rgb = source.convert('RGB')
    channels = rgb.split()
    low = ImageChops.darker(ImageChops.darker(channels[0], channels[1]), channels[2])
    high = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])
    cutoff = 240 if background_cutoff is None else background_cutoff
    bright = low.point([255 if i >= cutoff else 0 for i in range(256)])
    neutral = ImageChops.subtract(high, low).point(
        [int(i <= (15 if background_cutoff is None else 45)) for i in range(256)])
    candidates = bytearray(ImageChops.multiply(bright, neutral).tobytes())
    width, height = rgb.size
    alpha = bytearray([255]) * (width * height)
    levels = low.tobytes()
    stack = [y * width for y in range(height)] + [y * width + width - 1 for y in range(height)]
    stack += list(range(width)) + list(range((height - 1) * width, height * width))
    while stack:
        point = stack.pop()
        if not candidates[point]:
            continue
        row = point // width * width
        left = candidates.rfind(b'\x00', row, point) + 1
        left = max(row, left)
        right = candidates.find(b'\x00', point, row + width)
        if right < 0:
            right = row + width
        candidates[left:right] = bytes(right - left)
        for index in range(left, right):
            alpha[index] = (max(0, min(255, (250 - levels[index]) * 25))
                            if background_cutoff is None else 0)
        for offset in (-width, width):
            start, end = left + offset, right + offset
            if start < 0 or end > len(candidates):
                continue
            cursor = start
            while cursor < end:
                cursor = candidates.find(b'\x01', cursor, end)
                if cursor < 0:
                    break
                stack.append(cursor)
                stop = candidates.find(b'\x00', cursor, end)
                cursor = end if stop < 0 else stop
    mask = Image.frombytes('L', rgb.size, bytes(alpha))
    if 'A' in source.getbands():
        mask = ImageChops.multiply(mask, source.getchannel('A'))
    rgb.putalpha(mask)
    return rgb


def animation_for_status(status):
    kind = str(status.get('current_kind') or '').casefold()
    if (status.get('busy') and status.get('current_file') and status.get('pet_analysis_active', True)
            and kind in {'pdf', 'xml', 'boleto', 'xml em zip', 'xml em pasta', 'item xml',
                         'xml arquivado', 'pdf arquivado', 'boleto arquivado'}):
        return 'inspection'
    return 'greeting'


def transfer_warning(line):
    text = ''.join(c for c in unicodedata.normalize('NFKD', line.casefold())
                   if not unicodedata.combining(c))
    return any(marker in text for marker in (
        'erro ao mover ', 'falha ao mover ', 'nao foi possivel mover ',
        'diretorio nao encontrado', 'erro lendo diretorio', 'erro processando zip de xml',
    ))


class NewLogLines:
    """Lê apenas novas linhas, com limite de memória e tolerância à rotação."""
    def __init__(self, path):
        self.path = Path(path)
        self.position = self.path.stat().st_size if self.path.exists() else 0
        self.pending = b''

    def read(self):
        try:
            size = self.path.stat().st_size
            if size < self.position:
                self.position = 0
                self.pending = b''
            skip_partial = size - self.position > 65536
            with self.path.open('rb') as stream:
                stream.seek(max(self.position, size - 65536))
                data = stream.read(65536)
                self.position = stream.tell()
            if skip_partial:
                self.pending = b''
                data = data.partition(b'\n')[2]
            chunks = (self.pending + data).split(b'\n')
            self.pending = chunks.pop()[-65536:]
            return [line.decode('utf-8', errors='replace').strip() for line in chunks]
        except OSError:
            return []


class PetWindow(QWidget):
    def __init__(self, asset_root, status_path, log_path, open_status=None):
        super().__init__()
        self.asset_root = Path(asset_root)
        self.status_path = Path(status_path)
        self.reader = NewLogLines(log_path)
        self.events = NewPetEvents(self.status_path.with_name('pet-events.json'))
        self.event_until = 0.0
        self.last_item = None
        self.last_warning = ''
        self.warning_until = 0.0
        self.visible_until = time.monotonic() + 6
        self.key = None
        self.movie = None
        self.frame_cache = {}
        self.open_status = open_status
        self.setWindowTitle('Beatrice — Assistente de transferência')
        self.setWindowFlags(Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(270, 270)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.image = QLabel()
        self.image.setFixedSize(270, 270)
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setAccessibleName('Personagem animada Beatrice')
        layout.addWidget(self.image, alignment=Qt.AlignCenter)
        self.message = QLabel(self)
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignCenter)
        self.message.hide()
        self.anchor_screen = QApplication.instance().primaryScreen()
        self.anchor_screen.availableGeometryChanged.connect(self.anchor_to_taskbar)
        self.anchor_screen.geometryChanged.connect(self.anchor_to_taskbar)
        self.pose_frames = {}
        self.pose_movies = {}
        self.pose_times = {}
        self.playback_elapsed = 0.0
        self.playback_started = None
        self.animation_timer = QTimer(self)
        self.animation_timer.setTimerType(Qt.PreciseTimer)
        self.animation_timer.setInterval(50)  # 20 atualizações/s, independentes da duração do GIF.
        self.animation_timer.timeout.connect(self.advance_animation)
        self.prepare_animations()
        self.render('greeting', 'Olá! Estou acompanhando a transferência dos arquivos.')
        self.timer = QTimer(self)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    def render(self, key, message):
        if key != self.key:
            self.key = key
            self.frame_cache = self.pose_frames[key]
            self.movie = self.pose_movies[key]
            self.playback_elapsed = 0.0
            self.playback_started = time.monotonic() if self.isVisible() else None
            if self.movie.isValid():
                self.movie.jumpToFrame(0)
                self.display_frame(0)
            else:
                self.image.setText('Animação indisponível')
        self.message.setText(message[:700])
        # Plain text do not become HTML when a filename contains <, &, ^ or ~.
        self.setAccessibleDescription(message[:700])

    def prepare_animations(self):
        """Prepara as três poses antes de aparecer, sem trabalho de recorte na reprodução."""
        for key, relative in ASSETS.items():
            self.movie = QMovie(str(self.asset_root / relative), parent=self)
            self.movie.setScaledSize(QSize(270, 270))
            self.movie.setCacheMode(QMovie.CacheAll)
            self.frame_cache = {}
            times = [0.0]
            if self.movie.isValid():
                with Image.open(self.asset_root / relative) as source:
                    for number in range(source.n_frames):
                        source.seek(number)
                        if not self.movie.jumpToFrame(number):
                            break
                        self.display_frame(number)
                        times.append(times[-1] + max(10, source.info.get('duration', 40)) / 1000)
            self.pose_frames[key] = self.frame_cache
            self.pose_movies[key] = self.movie
            self.pose_times[key] = times
        self.movie = None
        self.frame_cache = {}

    def advance_animation(self):
        if self.playback_started is None or not self.frame_cache:
            return
        # O tempo real escolhe o quadro: um atraso não alonga o clipe inteiro.
        times = self.pose_times[self.key]
        elapsed = (self.playback_elapsed + time.monotonic() - self.playback_started) * 1.2
        number = max(0, bisect_right(times, elapsed % times[-1]) - 1)
        self.movie.jumpToFrame(number)
        self.display_frame(number)

    def display_frame(self, number):
        if number not in self.frame_cache:
            image = self.movie.currentImage().convertToFormat(QImage.Format_RGBA8888)
            source = Image.frombytes('RGBA', (image.width(), image.height()),
                                     bytes(image.constBits()), 'raw', 'RGBA', image.bytesPerLine())
            frame = transparent_frame(source)
            result = QImage(frame.tobytes(), frame.width, frame.height,
                            frame.width * 4, QImage.Format_RGBA8888).copy()
            self.frame_cache[number] = QPixmap.fromImage(result)
        self.image.setPixmap(self.frame_cache[number])

    def anchor_to_taskbar(self, *_):
        available = self.anchor_screen.availableGeometry()
        self.move(available.right() - self.width() - 20,
                  available.bottom() - self.height() + 1)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        status = menu.addAction('Ver status')
        status.setEnabled(self.open_status is not None)
        if self.open_status:
            status.triggered.connect(self.open_status)
        menu.addAction('Ocultar', self.hide)
        menu.addAction('Fechar pet', self.close)
        menu.exec(event.globalPos())

    def refresh(self):
        now = time.monotonic()
        events = self.events.read()
        # Compatibilidade com o monitor anterior, que ainda não publica eventos.
        for line in self.reader.read():
            event = event_from_log(line)
            if event and not any(item.get('message') == event['message'] for item in events):
                events.append(event)
        problems = [item for item in events if item.get('type') in {'problem', 'duplicate'}]
        chosen = problems[-1] if problems else (events[-1] if events else None)
        if chosen and isinstance(chosen.get('message'), str):
            kind, message = chosen.get('type'), chosen['message']
            if kind in {'problem', 'duplicate'} and message != self.last_warning:
                self.last_warning = message
                self.warning_until = now + 12
                self.render('concern', message)
                self.show()
            elif now >= self.warning_until and kind in {'analysis', 'moving', 'transferred'}:
                self.event_until = now + (3 if kind == 'transferred' else 4)
                self.visible_until = self.event_until
                self.render('success' if kind == 'transferred' else 'inspection', message)
                self.show()
        if now < self.warning_until:
            return
        if now < self.event_until:
            return
        try:
            status = json.loads(self.status_path.read_text(encoding='utf-8'))
            if not isinstance(status, dict):
                status = {}
        except (OSError, ValueError):
            status = {}
        from beatrice_health import assess_health
        health = assess_health(status)
        if health['state'] == 'stalled':
            self.render('concern', health['message'])
            if self.last_warning != health['message']:
                self.last_warning = health['message']
                self.visible_until = now + 12
                self.show()
            if now >= self.visible_until:
                self.hide()
            return
        if health['state'] == 'healthy' and self.last_warning.startswith('Monitor sem atualização'):
            self.last_warning = ''
        # Não apresenta estado de um monitor que já deixou de atualizar.
        try:
            if time.time() - self.status_path.stat().st_mtime > 30:
                status = {}
        except OSError:
            status = {}
        key = animation_for_status(status)
        item = str(status.get('current_file') or '') if key == 'inspection' else ''
        if item:
            self.render(key, f'Analisando: {item}')
            if item != self.last_item:
                self.show()
                self.visible_until = now + 6
            self.last_item = item
        else:
            self.last_item = None
            self.render('greeting', 'Acompanhando as pastas. Use “Ver status” para conferir o monitor.')
            if now >= self.visible_until:
                self.hide()

    def hideEvent(self, event):
        self.animation_timer.stop()
        if self.playback_started is not None:
            self.playback_elapsed += time.monotonic() - self.playback_started
            self.playback_started = None
        super().hideEvent(event)

    def showEvent(self, event):
        self.anchor_to_taskbar()
        self.playback_started = time.monotonic()
        self.animation_timer.start()
        super().showEvent(event)


def run_pet(asset_root, status_path, log_path, open_status=None):
    app = QApplication.instance() or QApplication([])
    # Ocultar não encerra o observador; Fechar pet encerra explicitamente.
    app.setQuitOnLastWindowClosed(False)
    pet = PetWindow(asset_root, status_path, log_path, open_status)
    pet.destroyed.connect(app.quit)
    pet.setAttribute(Qt.WA_DeleteOnClose)
    pet.show()
    return app.exec()


def validate_assets(asset_root, report_path=None):
    """Verifica também os recursos embutidos no executável, sem abrir o monitor."""
    app = QApplication.instance() or QApplication([])
    results = []
    for relative in ASSETS.values():
        movie = QMovie(str(Path(asset_root) / relative))
        advanced = []
        loop = QEventLoop()
        def on_frame(frame):
            advanced.append(frame)
            if frame > 0:
                loop.quit()
        movie.frameChanged.connect(on_frame)
        valid = movie.isValid()
        if valid:
            movie.start()
            QTimer.singleShot(2000, loop.quit)
            loop.exec()
        decoded = movie.currentImage().convertToFormat(QImage.Format_RGBA8888)
        transparent = False
        if not decoded.isNull():
            source = Image.frombytes('RGBA', (decoded.width(), decoded.height()),
                                     bytes(decoded.constBits()), 'raw', 'RGBA', decoded.bytesPerLine())
            transparent = transparent_frame(source).getchannel('A').getextrema() == (0, 255)
        movie.stop()
        results.append({'asset': relative, 'exists': (Path(asset_root) / relative).is_file(),
                        'valid': valid, 'advanced': any(frame > 0 for frame in advanced),
                        'transparent_background': transparent,
                        'error': movie.lastErrorString()})
    # Confere também o relógio e o cache usados pela personagem, sem abrir a janela.
    with tempfile.TemporaryDirectory(prefix='beatrice-check-') as directory:
        root = Path(directory)
        pet = PetWindow(asset_root, root / 'status.json', root / 'watcher.log')
        pet.timer.stop()
        for key, result in zip(ASSETS, results):
            pet.render(key, 'Verificação local')
            pet.playback_started = time.monotonic()
            pet.animation_timer.start()
            loop = QEventLoop()
            QTimer.singleShot(160, loop.quit)
            loop.exec()
            pet.animation_timer.stop()
            result['timeline_advanced'] = pet.movie.currentFrameNumber() > 0
            result['cached_frames'] = len(pet.pose_frames[key])
            result['display_fps'] = 20
            result['speed_multiplier'] = 1.2
        pet.close()
    if report_path:
        Path(report_path).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    return all(item['valid'] and item['advanced'] and item['transparent_background']
               and item['timeline_advanced'] for item in results)
