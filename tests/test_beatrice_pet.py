import unittest
import json
import os
import tempfile
from pathlib import Path

from beatrice_pet import animation_for_status, transfer_warning, ASSETS


class PetStateTests(unittest.TestCase):
    def test_real_transfer_log_events(self):
        from beatrice_events import event_from_log
        self.assertEqual(event_from_log('Arquivo movido: ação ^~`.pdf -> NF1.pdf')['type'], 'transferred')
        self.assertEqual(event_from_log('Arquivo já existe no destino, ignorado: Z:\\NF1.pdf')['type'], 'duplicate')
        self.assertEqual(event_from_log('Erro ao mover NF1.pdf: acesso negado')['type'], 'problem')
        self.assertEqual(event_from_log('XML extraido e movido: nota.xml -> nota.xml')['type'], 'transferred')
        self.assertEqual(event_from_log('PDF movendo para: Z:\\destino')['type'], 'moving')
        self.assertIsNone(event_from_log('Rascunho Gmail removido: NF1'))
        self.assertIsNone(event_from_log('Ciclo concluído em 2s'))

    def test_short_event_history_and_no_replay(self):
        from beatrice_events import publish_event, NewPetEvents
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'events.json'
            publish_event(path, {'type': 'problem', 'message': 'antigo'})
            reader = NewPetEvents(path)
            self.assertEqual(reader.read(), [])
            for number in range(80):
                publish_event(path, {'type': 'analysis', 'message': f'ação ^~` & <nota> {number}'})
            self.assertEqual(len(json.loads(path.read_text(encoding='utf-8'))), 64)
            events = reader.read()
            self.assertEqual(events[-1]['message'], 'ação ^~` & <nota> 79')
            self.assertEqual(reader.read(), [])

    def test_actual_movement_duplicate_and_failure_drive_pet(self):
        import downloads_pdf_mover as app
        from beatrice_pet import PetWindow
        from beatrice_events import publish_event
        from PySide6.QtWidgets import QApplication
        from unittest.mock import patch
        qt = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            destination = root / 'destination'
            destination.mkdir()
            pet = PetWindow(Path(__file__).resolve().parents[1], root / 'status.json', root / 'log')
            pet.timer.stop()
            publish_event(root / 'pet-events.json', {'type': 'analysis', 'message': 'Lendo PDF: ação ^~` & nota.pdf'})
            pet.refresh()
            self.assertEqual(pet.key, 'inspection')
            # O estado já pode estar em repouso: o evento rápido permanece visível.
            pet.refresh()
            self.assertEqual(pet.key, 'inspection')
            observer = app._log_com_eventos_pet(lambda message: None, root / 'pet-events.json')
            source = root / 'ação ^~` & nota.pdf'
            source.write_bytes(b'local-test-content')
            self.assertEqual(app.mover_pdf(source, destination, log=observer), destination / source.name)
            pet.refresh()
            self.assertEqual(pet.key, 'success')
            self.assertIn('Arquivo movido:', pet.message.text())
            self.assertFalse(source.exists())
            self.assertEqual((destination / source.name).read_bytes(), b'local-test-content')
            source.write_bytes(b'duplicate-not-moved')
            self.assertIsNone(app.mover_pdf(source, destination, log=observer))
            pet.refresh()
            self.assertEqual(pet.key, 'concern')
            self.assertIn('já existe', pet.message.text())
            self.assertEqual(source.read_bytes(), b'duplicate-not-moved')
            other = root / 'falha.pdf'
            other.write_bytes(b'preserved-on-failure')
            with patch.object(app.shutil, 'move', side_effect=PermissionError('acesso negado')):
                self.assertIsNone(app.mover_pdf(other, destination, log=observer))
            pet.refresh()
            self.assertEqual(pet.key, 'concern')
            self.assertIn('acesso negado', pet.message.text())
            self.assertEqual(other.read_bytes(), b'preserved-on-failure')
            pet.close()

    def test_background_removal_preserves_enclosed_white(self):
        from PIL import Image, ImageDraw
        from beatrice_pet import transparent_frame
        source = Image.new('RGB', (30, 30), 'white')
        ImageDraw.Draw(source).rectangle((8, 8, 21, 21), outline='black', width=2)
        frame = transparent_frame(source)
        self.assertEqual(frame.getpixel((0, 0))[3], 0)
        self.assertEqual(frame.getpixel((15, 15)), (255, 255, 255, 255))
        self.assertEqual(frame.getpixel((8, 8))[3], 255)
        source.putpixel((0, 0), (250, 250, 250))
        self.assertEqual(transparent_frame(source).getpixel((0, 0))[3], 0)

    def test_existing_alpha_is_not_replaced_with_opaque_black(self):
        from PIL import Image
        from beatrice_pet import transparent_frame
        source = Image.new('RGBA', (20, 20), (0, 0, 0, 0))
        source.putpixel((10, 10), (120, 80, 50, 128))
        frame = transparent_frame(source)
        self.assertEqual(frame.getpixel((0, 0))[3], 0)
        self.assertEqual(frame.getpixel((10, 10))[3], 128)

    def test_generated_cream_background_is_removed_but_eye_white_is_preserved(self):
        from PIL import Image, ImageDraw
        from beatrice_pet import transparent_frame
        source = Image.new('RGB', (30, 30), (240, 237, 225))
        ImageDraw.Draw(source).rectangle((8, 8, 21, 21), outline='black', width=2)
        frame = transparent_frame(source, background_cutoff=210)
        self.assertEqual(frame.getpixel((0, 0))[3], 0)
        self.assertEqual(frame.getpixel((15, 15))[3], 255)

    def test_only_four_accepted_animations(self):
        self.assertEqual(set(ASSETS), {'greeting', 'inspection', 'concern', 'success'})
        self.assertTrue(ASSETS['success'].endswith('beatrice-success-v3.gif'))
        root = Path(__file__).resolve().parents[1]
        for asset in ASSETS.values():
            self.assertTrue((root / asset).is_file())

    def test_actual_transfer_item_uses_inspection(self):
        self.assertEqual(animation_for_status({'busy': True, 'current_kind': 'XML',
                                              'current_file': 'ação ^~` & <nota>.xml',
                                              'current_total': 1}), 'inspection')

    def test_empty_scan_and_email_do_not_trigger_inspection(self):
        self.assertEqual(animation_for_status({'busy': True, 'phase': 'Analisando PDFs'}), 'greeting')
        self.assertEqual(animation_for_status({'busy': True, 'current_kind': 'Gmail',
                                              'current_file': 'NF123', 'current_total': 1}), 'greeting')
        self.assertEqual(animation_for_status({'busy': True, 'current_kind': 'PDF',
                                              'current_file': 'cache.pdf', 'pet_analysis_active': False}), 'greeting')

    def test_warning_scoped_to_transfers(self):
        self.assertTrue(transfer_warning('Falha ao mover arquivo: acesso negado'))
        self.assertTrue(transfer_warning('Diretório não encontrado (PDF): Z:\\ação'))
        self.assertFalse(transfer_warning('Falha ao criar rascunho no Gmail'))
        self.assertFalse(transfer_warning('Falha ao salvar status'))
        self.assertFalse(transfer_warning('Ciclo concluído em 2s'))

    def test_new_log_lines_rotation_and_partial_utf8(self):
        from beatrice_pet import NewLogLines
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'log.txt'
            path.write_text('histórico\n', encoding='utf-8')
            reader = NewLogLines(path)
            self.assertEqual(reader.read(), [])
            with path.open('ab') as stream:
                stream.write('ação'.encode('utf-8')[:2])
            self.assertEqual(reader.read(), [])
            with path.open('ab') as stream:
                stream.write('ação'.encode('utf-8')[2:] + b'\n')
            self.assertEqual(reader.read(), ['ação'])
            path.write_text('novo\n', encoding='utf-8')
            self.assertEqual(reader.read(), ['novo'])

    def test_real_qt_animation_and_read_only_observer(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from beatrice_pet import PetWindow
        qt = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory:
            status = Path(directory) / 'status.json'
            log = Path(directory) / 'watcher.log'
            log.write_text('', encoding='utf-8')
            status.write_text(json.dumps({'busy': True, 'current_kind': 'PDF',
                                         'current_file': 'ação ^~` & <nota>.pdf'}), encoding='utf-8')
            original = status.read_bytes()
            pet = PetWindow(Path(__file__).resolve().parents[1], status, log)
            pet.show()
            self.assertTrue(pet.windowFlags() & Qt.FramelessWindowHint)
            self.assertTrue(pet.testAttribute(Qt.WA_TranslucentBackground))
            self.assertFalse(pet.message.isVisible())
            self.assertEqual(pet.geometry().bottom(), pet.screen().availableGeometry().bottom())
            # Estados são acionados explicitamente abaixo: o polling automático
            # não deve trocar a animação no meio da medição de cada GIF.
            pet.timer.stop()
            self.assertEqual(pet.animation_timer.interval(), 50)
            self.assertEqual(pet.animation_timer.timerType(), Qt.PreciseTimer)
            self.assertEqual(set(pet.pose_frames), set(ASSETS))
            for frames in pet.pose_frames.values():
                self.assertEqual(len(frames), 73)
            pet.refresh()
            self.assertEqual(pet.key, 'inspection')
            self.assertEqual(pet.message.textFormat(), Qt.PlainText)
            self.assertIn('<nota>', pet.message.text())
            self.assertTrue(pet.movie.isValid())
            QTest.qWait(250)
            self.assertGreater(pet.movie.currentFrameNumber(), 0)
            for key in ASSETS:
                pet.render(key, 'Transferência — ação ^~` & <arquivo>')
                self.assertTrue(pet.movie.isValid(), key)
                QTest.qWait(150)
                self.assertGreater(pet.movie.currentFrameNumber(), 0, key)
                rendered = pet.image.pixmap().toImage()
                self.assertEqual(rendered.pixelColor(0, 0).alpha(), 0, key)
            with log.open('a', encoding='utf-8') as stream:
                stream.write('Erro ao mover ação ^~` & <nota>.pdf: acesso negado\n')
            pet.refresh()
            self.assertEqual(pet.key, 'concern')
            self.assertTrue(pet.isVisible())
            self.assertEqual(status.read_bytes(), original)
            screenshot = os.getenv('BEATRICE_PET_SCREENSHOT')
            if screenshot:
                pet.render('inspection', 'Analisando: ação ^~` & <nota>.pdf')
                qt.processEvents()
                self.assertTrue(pet.grab().save(screenshot))
            pet.timer.stop()
            pet.close()
            self.assertFalse(pet.animation_timer.isActive())


if __name__ == '__main__':
    unittest.main()
