"""Tests de collect_common (fusion des fichiers CSV des collecteurs).

    python3 -m unittest discover -s tests
"""
import datetime as dt
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
import collect_common  # noqa: E402


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read().splitlines()


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(collect_common, 'MEDIA', self.tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, 'transformed', 'Src', 'Station', '2025_Station.csv')

    def test_writes_sorted_rows_per_year(self):
        rows = {dt.datetime(2025, 1, 1, 1): {'A': 2.5}, dt.datetime(2025, 1, 1, 0): {'A': 1.0},
                dt.datetime(2026, 1, 1, 0): {'A': 3}}
        self.assertEqual(collect_common.store('Src', 'Station', rows, ['A']), 3)
        self.assertEqual(read(self.path), ['gmt,A', '2025-01-01 00:00:00,1', '2025-01-01 01:00:00,2.5'])
        self.assertTrue(os.path.isfile(self.path.replace('2025_', '2026_')))
        # rien dans le dossier de la station à part les CSV (l'API y lit les années)
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.path))), ['2025_Station.csv', '2026_Station.csv'])

    def test_merge_keeps_old_columns_and_adds_new_ones_at_the_end(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write('localtime,DEB,HLM*\n2025-01-01 00:00:00,1,0.5\n2025-01-01 01:00:00,2,0.6\n')
        rows = {dt.datetime(2025, 1, 1, 1): {'DEB': None, 'Teau_Avg': 7.25},
                dt.datetime(2025, 1, 1, 2): {'DEB': 3}}
        collect_common.store('Src', 'Station', rows, ['DEB', 'HLM', 'Teau_Avg'], time_column='localtime')
        self.assertEqual(read(self.path), [
            'localtime,DEB,HLM*,Teau_Avg',      # en-tête existant gardé, nouvelle colonne à la fin
            '2025-01-01 00:00:00,1,0.5,',       # ligne non touchée
            '2025-01-01 01:00:00,,0.6,7.25',    # None efface, colonne absente (HLM) gardée
            '2025-01-01 02:00:00,3,,',
        ])

    def test_no_folder_without_rows(self):
        self.assertEqual(collect_common.store('Src', 'Vide', {}, ['A']), 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, 'transformed', 'Src', 'Vide')))

    def test_last_moment(self):
        collect_common.store('Src', 'Station', {dt.datetime(2025, 3, 1, 5): {'A': 1}}, ['A'])
        self.assertEqual(collect_common.last_moment('Src', 'Station'), dt.datetime(2025, 3, 1, 5))


class HelpersTest(unittest.TestCase):
    def test_fmt(self):
        self.assertEqual(collect_common.fmt(1.0), '1')
        self.assertEqual(collect_common.fmt(0.1234567), '0.123457')
        self.assertEqual(collect_common.fmt(None), '')
        self.assertEqual(collect_common.fmt(float('nan')), '')

    def test_aggregate(self):
        self.assertEqual(collect_common.aggregate([1, 2, 3], 'sum'), 6)
        self.assertAlmostEqual(collect_common.aggregate([1, 2], 'mean'), 1.5)
        self.assertEqual(collect_common.aggregate([1, 5, 2], 'max'), 5)
        # moyenne vectorielle : 350° et 10° donnent le nord, pas 180°
        direction = collect_common.aggregate([350, 10], 'direction')
        self.assertTrue(direction < 1 or direction > 359, direction)


if __name__ == '__main__':
    unittest.main()
