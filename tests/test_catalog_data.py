"""Offline catalog checks; passing them does not establish website truth."""

import csv
import json
import unittest
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1] / 'data' / 'catalog'
FIELDS = ('product_id','model_group_id','category','brand','model','variant','display_name','cpu','ram_gb','storage_gb','other_specs','listed_price','listed_currency','listed_price_display','currency_status','retailer_name','source_stock_label','local_listing_url','manufacturer_spec_url','checked_on','price_checked_on','verification_status','usage_notes','reviewed_by')
TARGET = {'laptop':16,'smartphone':10,'tablet':6,'accessory':8}
RETAILERS = {'bluetech.ps','cobrashop.ps','officeone.ps','atoz.ps'}
MANUFACTURERS = {'apple.com','support.apple.com','hp.com','support.hp.com','pcb.inc.hp.com','asus.com','mi.com','razer.com','anker.com','logitechg.com','psref.lenovo.com','samsung.com','news.xbox.com','xbox.com'}


def read(name):
    with (ROOT / name).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)


def host(url):
    parsed = urlparse(url)
    assert parsed.scheme == 'https' and parsed.netloc and parsed.path not in ('','/'), url
    return parsed.netloc.casefold().removeprefix('www.')


def listing_key(url):
    parsed = urlparse(url)
    return host(url), parsed.path.rstrip('/').casefold(), parsed.query


class CatalogDataTests(unittest.TestCase):
    def test_schema_values_and_provenance(self):
        for name in ('products_candidates.csv','products_verified.csv'):
            with self.subTest(name=name):
                fields, rows = read(name)
                self.assertEqual(fields, list(FIELDS))
                self.assertEqual(len(rows), len({r['product_id'] for r in rows}))
                for row in rows:
                    self.assertNotIn(None, row)
                    for field in ('product_id','model_group_id','category','brand','model','variant','display_name','retailer_name','usage_notes'):
                        self.assertTrue(row[field].strip(), (row['product_id'], field))
                    self.assertIn(row['category'], TARGET)
                    self.assertIn(row['verification_status'], {'candidate','verified','rejected'})
                    self.assertIn(host(row['local_listing_url']), RETAILERS)
                    if row['manufacturer_spec_url']:
                        self.assertIn(host(row['manufacturer_spec_url']), MANUFACTURERS)
                    checked = date.fromisoformat(row['checked_on'])
                    self.assertLessEqual(checked, date.today())
                    self.assertIsInstance(json.loads(row['other_specs']), dict)
                    for field in ('ram_gb','storage_gb'):
                        if row[field]:
                            self.assertGreater(int(row[field]), 0)
                    if row['listed_price']:
                        self.assertGreater(Decimal(row['listed_price']), 0)
                        self.assertEqual(date.fromisoformat(row['price_checked_on']), checked)
                        self.assertIn(row['currency_status'], {'confirmed','unconfirmed'})
                        if row['currency_status'] == 'confirmed':
                            self.assertIn(row['listed_currency'], {'ILS','USD'})
                        else:
                            self.assertFalse(row['listed_currency'])
                            self.assertTrue(row['listed_price_display'].startswith(row['listed_price']))
                            self.assertIn('$', row['listed_price_display'])
                    else:
                        self.assertFalse(row['listed_currency'] or row['listed_price_display'] or row['price_checked_on'])
                        self.assertEqual(row['currency_status'], 'not_applicable')
                    if row['verification_status'] == 'verified':
                        self.assertTrue(row['manufacturer_spec_url'])
                        self.assertTrue(row['listed_price'], row['product_id'])

    def test_candidate_counts_uniqueness_and_groups(self):
        _, rows = read('products_candidates.csv')
        self.assertEqual(len(rows), 40)
        self.assertEqual(Counter(r['category'] for r in rows), TARGET)
        variants = [(r['brand'].casefold(),r['model'].casefold(),r['variant'].casefold()) for r in rows]
        self.assertEqual(len(variants), len(set(variants)))
        self.assertEqual(len(rows), len({listing_key(r['local_listing_url']) for r in rows}))
        by_id = {r['product_id']:r for r in rows}
        for first, second in (('PHN-001','PHN-004'),('PHN-003','PHN-008'),('TAB-002','TAB-005'),('ACC-004','ACC-005'),('ACC-006','ACC-007')):
            self.assertEqual(by_id[first]['model_group_id'], by_id[second]['model_group_id'])

    def test_verified_export_exact_subset(self):
        _, candidates = read('products_candidates.csv')
        _, verified = read('products_verified.csv')
        expected = {r['product_id']:r for r in candidates if r['verification_status']=='verified'}
        self.assertEqual({r['product_id']:r for r in verified}, expected)

    def test_research_snapshot_reports_incomplete_review(self):
        """This version is a 40-row research snapshot, not an approved seed."""
        _, candidates = read('products_candidates.csv')
        _, verified = read('products_verified.csv')
        self.assertEqual(Counter(r['verification_status'] for r in candidates), {'verified':30,'candidate':10})
        self.assertEqual(Counter(r['category'] for r in verified), {'laptop':6,'smartphone':10,'tablet':6,'accessory':8})
        self.assertEqual(sum(bool(r['reviewed_by'].strip()) for r in candidates), 0)

    def test_cobra_currency_is_unconfirmed(self):
        _, candidates = read('products_candidates.csv')
        rows = {r['product_id']:r for r in candidates}
        for pid, displayed in {'LAP-009':'2500.00 $','TAB-003':'2100.00 $','ACC-001':'300.00 $'}.items():
            row = rows[pid]
            self.assertEqual(row['listed_price_display'], displayed)
            self.assertEqual(row['currency_status'], 'unconfirmed')
            self.assertEqual(row['listed_currency'], '')


if __name__ == '__main__':
    unittest.main()
