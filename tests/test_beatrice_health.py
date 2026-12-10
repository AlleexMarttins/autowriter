import unittest
from datetime import datetime, timedelta

from beatrice_health import assess_health, HealthTransitions


class MonitorHealthTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 10, 26, 13, 0)

    def status(self, age, **extra):
        return {'updated_at': (self.now - timedelta(seconds=age)).isoformat(),
                'busy': True, 'scan_interval_seconds': 5, **extra}

    def test_frozen_xml_reproduces_incident(self):
        result = assess_health(self.status(18000), now=self.now, worker_alive=True)
        self.assertEqual(result['state'], 'stalled')
        self.assertNotIn('current_file', result)

    def test_live_updates_and_long_idle_are_not_stalls(self):
        self.assertEqual(assess_health(self.status(2), now=self.now)['state'], 'healthy')
        self.assertEqual(assess_health(self.status(500, busy=False, scan_interval_seconds=3600), now=self.now)['state'], 'healthy')

    def test_dead_thread_is_distinct_from_stale_status(self):
        self.assertEqual(assess_health(self.status(2), now=self.now, worker_alive=False)['state'], 'stopped')

    def test_missing_malformed_and_future_timestamp_are_unknown(self):
        for value in ({}, {'updated_at': 'not a date'}, self.status(-600), None):
            self.assertEqual(assess_health(value, now=self.now)['state'], 'unknown')

    def test_bad_interval_does_not_crash_observer(self):
        self.assertEqual(assess_health(self.status(900, scan_interval_seconds='^~`'), now=self.now)['state'], 'stalled')

    def test_single_alert_recovery_and_new_incident(self):
        observer = HealthTransitions()
        self.assertFalse(observer.changed('healthy'))
        self.assertTrue(observer.changed('stalled'))
        self.assertFalse(observer.changed('stalled'))
        self.assertFalse(observer.changed('unknown'))
        self.assertFalse(observer.changed('stalled'))
        self.assertTrue(observer.changed('healthy'))
        self.assertTrue(observer.changed('stalled'))

    def test_cli_is_read_only_and_reports_stale_status(self):
        import downloads_pdf_mover as app
        from unittest.mock import patch
        import io
        status = self.status(18000)
        with patch.object(app, '_carregar_status', return_value=status), \
             patch.object(app, '_run_tray') as monitor, \
             patch.object(app, '_single_instance_guard') as guard, \
             patch('sys.argv', ['PdfWatcher', '--health-check']), \
             patch('sys.stdout', new_callable=io.StringIO) as output:
            with self.assertRaises(SystemExit) as result:
                app.main()
            self.assertEqual(result.exception.code, 1)
            self.assertIn('stalled', output.getvalue())
            monitor.assert_not_called()
            guard.assert_not_called()

    def test_status_window_shows_stall_as_plain_text(self):
        import downloads_pdf_mover as app
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication, QDialog, QLabel
        qt = QApplication.instance() or QApplication([])
        def inspect(dialog):
            texts = [label.text() for label in dialog.findChildren(QLabel)]
            self.assertTrue(any('Monitor sem atualização' in text for text in texts))
            return 0
        with patch.object(app, '_carregar_status', return_value=self.status(18000)), \
             patch.object(QDialog, 'exec', inspect):
            app._abrir_status(app._base_dir(), log=lambda *a: None)


if __name__ == '__main__':
    unittest.main()
