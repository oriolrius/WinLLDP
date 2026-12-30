"""Logging wrapper for Windows service compatibility"""

import logging
import os
import sys


# Size at which a log file moves to "<name>.1" (replacing the previous one)
MAX_LOG_BYTES = 1024 * 1024

# LLDP_LOG_LEVEL: what is written to the log files ("error" includes warnings)
LOG_LEVELS = {
    'off': logging.CRITICAL + 1,
    'error': logging.WARNING,
    'info': logging.INFO,
    'debug': logging.DEBUG,
}


def parse_log_level(value):
    """Normalize a LLDP_LOG_LEVEL value; empty means the default (info)"""
    level = value.strip().lower() or 'info'
    if level not in LOG_LEVELS:
        raise ValueError(f"LLDP_LOG_LEVEL must be off, error, info or debug, not '{value}'")
    return level


def file_logging_enabled(severity):
    """Whether messages of this severity (logging.INFO, ...) go to the log files

    Config rejects invalid values; until it does, they mean info.
    """
    try:
        level = parse_log_level(os.getenv('LLDP_LOG_LEVEL', ''))
    except ValueError:
        level = 'info'
    return severity >= LOG_LEVELS[level]


def _rotate(path, max_bytes):
    """Keep the last max_bytes in "<path>.1" and empty the file

    Copying (not renaming) also shrinks the huge logs of earlier versions and
    works while another process has the file open.
    """
    with open(path, 'rb') as f:
        start = max(0, os.path.getsize(path) - max_bytes)
        f.seek(start)
        tail = f.read(max_bytes)
    if start > 0:
        # Drop the partial first line
        tail = tail[tail.find(b'\n') + 1:]
    try:
        with open(path + '.1', 'wb') as f:
            f.write(tail)
    finally:
        # Empty the file even when the older part cannot be saved: the limit matters more
        with open(path, 'wb'):
            pass


def append_line(path, line, encoding=None, max_bytes=MAX_LOG_BYTES):
    """Append a line to a log file, keeping its size limited"""
    try:
        if os.path.getsize(path) >= max_bytes:
            _rotate(path, max_bytes)
    except OSError:
        pass
    with open(path, 'a', encoding=encoding, errors='replace') as f:
        f.write(line + '\n')


class LimitedFileHandler(logging.Handler):
    """Writes to a size-limited file, following LLDP_LOG_LEVEL"""

    def __init__(self, path):
        super().__init__()
        self.path = path

    def emit(self, record):
        if not file_logging_enabled(record.levelno):
            return
        try:
            append_line(self.path, self.format(record))
        except Exception:
            self.handleError(record)


class ServiceLogger:
    """Logger that works both in console and Windows service mode"""
    
    def __init__(self, name='WinLLDP', log_file=None):
        self.name = name
        self.log_file = log_file
        self._setup_logger()
    
    def _setup_logger(self):
        """Setup logging configuration"""
        self.logger = logging.getLogger(self.name)
        self.logger.setLevel(logging.DEBUG)
        
        # Clear existing handlers
        self.logger.handlers = []
        
        # Format
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        
        # File handler if log file specified
        if self.log_file:
            fh = LimitedFileHandler(self.log_file)
            fh.setLevel(logging.DEBUG)
            fh.setFormatter(formatter)
            self.logger.addHandler(fh)
        
        # Console handler only if we have a console
        if hasattr(sys.stdout, 'isatty') and sys.stdout.isatty():
            ch = logging.StreamHandler()
            ch.setLevel(logging.INFO)
            ch.setFormatter(formatter)
            self.logger.addHandler(ch)
    
    def info(self, message):
        """Log info message"""
        self.logger.info(message)
        # Also try to log to Windows Event Log if available
        try:
            import servicemanager
            servicemanager.LogInfoMsg(f"{self.name}: {message}")
        except Exception:
            pass
    
    def error(self, message):
        """Log error message"""
        self.logger.error(message)
        # Also try to log to Windows Event Log if available
        try:
            import servicemanager
            servicemanager.LogErrorMsg(f"{self.name}: {message}")
        except Exception:
            pass
    
    def debug(self, message):
        """Log debug message"""
        self.logger.debug(message)
    
    def warning(self, message):
        """Log warning message"""
        self.logger.warning(message)


# Create a default logger instance
default_logger = None

def get_logger(log_file=None):
    """Get the default logger instance"""
    global default_logger
    if default_logger is None:
        # Default log file in temp directory
        if log_file is None:
            import tempfile
            log_file = os.path.join(tempfile.gettempdir(), 'winlldp_service.log')
        default_logger = ServiceLogger(log_file=log_file)
    return default_logger