import unittest

from beatrice_presence import PresenceSchedule, presence_position


class PresenceScheduleTests(unittest.TestCase):
    def test_first_clip_decodes_with_real_frames_and_transparency(self):
        from pathlib import Path
        from PIL import Image
        from PySide6.QtCore import QEventLoop, QTimer
        from PySide6.QtGui import QMovie
        from PySide6.QtWidgets import QApplication
        qt = QApplication.instance() or QApplication([])
        path = Path(__file__).resolve().parents[1] / 'assets/animations/production-v2/beatrice-peek-taskbar-v1.gif'
        with Image.open(path) as gif:
            self.assertEqual(gif.n_frames, 69)
            samples = []
            for number in range(gif.n_frames):
                gif.seek(number)
                frame = gif.convert('RGBA')
                self.assertEqual(frame.getchannel('A').getextrema(), (0, 255))
                # O fundo nativo do vídeo começa em y=160, depois do preenchimento.
                self.assertEqual(frame.getpixel((0, 180))[3], 0)
                if number in (0, 24, 48):
                    samples.append(frame.tobytes())
            self.assertEqual(len(set(samples)), 3)
        movie = QMovie(str(path))
        self.assertTrue(movie.isValid())
        movie.start()
        loop = QEventLoop()
        QTimer.singleShot(160, loop.quit)
        loop.exec()
        self.assertGreater(movie.currentFrameNumber(), 0)
        movie.stop()

    def test_geometry_uses_real_window_border_and_taskbar(self):
        area = (0, 0, 1920, 1040)
        self.assertEqual(presence_position('peek_taskbar', area, None, (270, 150)),
                         (1630, 890, False))
        self.assertEqual(presence_position('peek_window', area, (100, 80, 1200, 850), (200, 270)),
                         (1198, 112, False))
        # A maximized window has no room outside: peek inward from its right edge.
        self.assertEqual(presence_position('peek_window', area, area, (200, 270)),
                         (1720, 32, True))

    def test_missing_window_is_deferred_and_negative_monitor_is_supported(self):
        self.assertIsNone(presence_position('peek_window', (0, 0, 1920, 1040), None, (200, 270)))
        self.assertEqual(presence_position('peek_taskbar', (-1920, 0, 0, 1040), None, (270, 150)),
                         (-290, 890, False))

    def test_first_appearance_after_one_hour_and_alternation(self):
        schedule = PresenceSchedule(100)
        self.assertIsNone(schedule.choose(3699, idle=True, healthy=True))
        self.assertEqual(schedule.choose(3700, idle=True, healthy=True), 'peek_taskbar')
        schedule.shown(3700)
        self.assertIsNone(schedule.choose(7299, idle=True, healthy=True))
        self.assertEqual(schedule.choose(7300, idle=True, healthy=True), 'peek_window')
        schedule.shown(7300)
        self.assertEqual(schedule.choose(10900, idle=True, healthy=True), 'peek_taskbar')

    def test_busy_or_stale_monitor_does_not_claim_activity(self):
        schedule = PresenceSchedule(0)
        self.assertIsNone(schedule.choose(4000, idle=False, healthy=True))
        self.assertIsNone(schedule.choose(4000, idle=True, healthy=False))
        self.assertEqual(schedule.choose(4100, idle=True, healthy=True), 'peek_taskbar')

    def test_unavailable_window_does_not_consume_turn_and_resume_has_no_burst(self):
        schedule = PresenceSchedule(0)
        self.assertEqual(schedule.choose(4000, idle=True, healthy=True), 'peek_taskbar')
        # choose is only a proposal; visibility must be confirmed before shown().
        self.assertEqual(schedule.choose(9000, idle=True, healthy=True), 'peek_taskbar')
        schedule.shown(9000)
        self.assertIsNone(schedule.choose(9001, idle=True, healthy=True))
        self.assertEqual(schedule.choose(12600, idle=True, healthy=True), 'peek_window')


if __name__ == '__main__':
    unittest.main()
