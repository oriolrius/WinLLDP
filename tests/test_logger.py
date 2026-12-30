"""Tests for the log level and the size limit of the log files"""
import logging
import os
import tempfile
import unittest
from unittest.mock import patch

from winlldp.config import Config
from winlldp.logger import LimitedFileHandler, append_line, file_logging_enabled


class TestLogFiles(unittest.TestCase):
    def test_levels(self):
        expected = {
            'off': [], 'error': ['w', 'e'], 'info': ['i', 'w', 'e'], '': ['i', 'w', 'e'],
            'DEBUG': ['d', 'i', 'w', 'e'], 'invalid': ['i', 'w', 'e'],
        }
        severities = {'d': logging.DEBUG, 'i': logging.INFO, 'w': logging.WARNING, 'e': logging.ERROR}
        for value, enabled in expected.items():
            with patch.dict(os.environ, {'LLDP_LOG_LEVEL': value}):
                self.assertEqual([k for k, s in severities.items() if file_logging_enabled(s)], enabled, value)

    def test_config(self):
        with patch.dict(os.environ, {'LLDP_LOG_LEVEL': 'off'}):
            self.assertIn('log_level=off', str(Config()))
        with patch.dict(os.environ, {'LLDP_LOG_LEVEL': 'loud'}):
            with self.assertRaisesRegex(ValueError, 'LLDP_LOG_LEVEL must be'):
                Config()

    def test_size_is_limited(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'x.log')
            # A huge log of an earlier version: only its last whole lines are kept
            with open(path, 'wb') as f:
                f.write(b''.join(b'line %04d\n' % i for i in range(1000)))
            # Another process may have the file open
            with open(path, 'a'):
                append_line(path, 'new', max_bytes=105)
            with open(path) as f:
                self.assertEqual(f.read(), 'new\n')
            with open(path + '.1') as f:
                self.assertEqual(f.read().split('\n'), [f'line {i:04}' for i in range(990, 1000)] + [''])
            for i in range(200):
                append_line(path, f'line {i:04}', max_bytes=105)
                self.assertLessEqual(os.path.getsize(path), 105 + 11)
                self.assertLessEqual(os.path.getsize(path + '.1'), 105)

    def test_handler_off_creates_no_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'x.log')
            record = logging.LogRecord('WinLLDP', logging.ERROR, '', 0, 'message', None, None)
            with patch.dict(os.environ, {'LLDP_LOG_LEVEL': 'off'}):
                LimitedFileHandler(path).emit(record)
            self.assertFalse(os.path.exists(path))
            with patch.dict(os.environ, {'LLDP_LOG_LEVEL': 'error'}):
                LimitedFileHandler(path).emit(record)
            self.assertTrue(os.path.exists(path))


if __name__ == '__main__':
    unittest.main()
