import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import downloads_pdf_mover as app


class MonthBoundaryTests(unittest.TestCase):
    def test_previous_month_pdf_completes_current_month_trio(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pdf = root / 'pdf' / '2026' / 'OUTUBRO' / 'PDF NF24026 TESTE.pdf'
            xml = root / 'xml' / '2026' / 'NOVEMBRO' / 'nota.xml'
            boleto = root / 'boleto' / '11-2026' / 'BOLETO NF24026 TESTE.pdf'
            ancient = root / 'pdf' / '2026' / 'SETEMBRO' / 'PDF NF99999 OLD.pdf'
            for path in (pdf, xml, boleto, ancient):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'fixture')
            xml.write_text('<NFe><infNFe><ide><nNF>24026</nNF><natOp>Venda a prazo</natOp></ide></infNFe></NFe>', encoding='utf-8')
            seen = {}
            with patch.object(app, 'datetime', wraps=datetime) as clock, \
                 patch.object(app, '_extrair_texto_pdf', return_value='Venda normal'):
                clock.now.return_value = datetime(2026, 11, 3)
                events = app._coletar_eventos_existentes_mes_atual([root/'pdf'], [root/'xml'], [root/'boleto'], log=lambda *a: None, seen_files=seen)
                types = {event['tipo'] for event in events if event['nf'] == '24026'}
                self.assertEqual(types, {'pdf', 'xml', 'boleto'})
                self.assertFalse(any(event['nf'] == '99999' for event in events))
                self.assertEqual(app._coletar_eventos_existentes_mes_atual([root/'pdf'], [root/'xml'], [root/'boleto'], log=lambda *a: None, seen_files=seen, only_new=True), [])
            self.assertTrue(pdf.exists())
            self.assertTrue(xml.exists())
            self.assertTrue(boleto.exists())

    def test_january_includes_december_of_previous_year_only(self):
        with patch.object(app, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime(2027, 1, 3)
            self.assertEqual(app._pastas_historico_recentes(Path('base')),
                             [Path('base/2026/DEZEMBRO'), Path('base/2027/JANEIRO')])
            self.assertEqual(app._pastas_historico_recentes(Path('base'), boleto=True),
                             [Path('base/12-2026'), Path('base/01-2027')])
