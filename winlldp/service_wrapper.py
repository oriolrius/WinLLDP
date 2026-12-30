#!/usr/bin/env python
"""Windows service wrapper for NSSM - provides a simple entry point for the service"""

import logging
import sys
import os
import time
import traceback

# Only add to path if not frozen
if not getattr(sys, 'frozen', False):
    # Add the parent directory to Python path so we can import winlldp
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from winlldp.config import Config
from winlldp.lldp_sender import LLDPSender
from winlldp.lldp_receiver import LLDPReceiver
from winlldp.logger import append_line, file_logging_enabled


def main():
    """Main entry point for NSSM service wrapper"""
    # Import paths module
    from winlldp.paths import get_service_log_file, get_runtime_directory
    
    # Use centralized path for log file
    log_file = get_service_log_file()
    
    def log(msg, severity=logging.INFO):
        """Write to log file"""
        # A log that cannot be written must not stop the service
        try:
            if file_logging_enabled(severity):
                append_line(log_file, f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", encoding='utf-8')
        except OSError:
            pass
    
    try:
        # Before the first log line: LLDP_LOG_LEVEL may come from the .env in the
        # runtime directory (exe directory when frozen)
        initial_dir = os.getcwd()
        runtime_dir = get_runtime_directory()
        if initial_dir != runtime_dir:
            os.chdir(runtime_dir)
        config = Config()
        
        log("=" * 60)
        log("Starting NSSM service wrapper")
        log(f"Python: {sys.executable}")
        log(f"Working directory: {initial_dir}")
        
        if initial_dir != runtime_dir:
            log(f"Changed directory to: {runtime_dir}")
        
        # Create components
        log("Creating components...")
        receiver = LLDPReceiver(config)
        sender = LLDPSender(config)
        
        # Check/start capture
        if receiver.is_capture_running():
            log("Capture subprocess already running")
        else:
            log("Starting capture subprocess...")
            if receiver.start_capture():
                log("Capture started successfully")
            else:
                log(f"WARNING: Failed to start capture subprocess: {receiver.last_error}", logging.WARNING)
        
        # Start sender
        log("Starting LLDP sender...")
        sender.start()
        log("Service started successfully")
        
        # Keep running until interrupted
        try:
            while True:
                time.sleep(60)
        except KeyboardInterrupt:
            log("Stopping sender...")
            sender.stop()
            log("Service stopped")
            
    except KeyboardInterrupt:
        log("Received keyboard interrupt")
        log("Service stopped")
    except Exception as e:
        log(f"FATAL ERROR: {e}", logging.ERROR)
        log(traceback.format_exc(), logging.ERROR)
        sys.exit(1)


if __name__ == '__main__':
    main()