"""Temporary Directory Manager for STTM to SQL Conversion System.

This module provides a centralized way to manage temporary directories
across the application, ensuring cross-platform compatibility and
consistent temporary file handling.
"""

import os
import tempfile
import shutil
import atexit
from pathlib import Path
from typing import Optional, Dict, Any
import logging


class TempDirectoryManager:
    """Centralized manager for temporary directories and files."""

    _instance: Optional['TempDirectoryManager'] = None
    _temp_base: Optional[Path] = None
    _created_directories: Dict[str, Path] = {}

    def __new__(cls) -> 'TempDirectoryManager':
        """Singleton pattern to ensure only one instance."""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        """Initialize the temporary directory manager."""
        if self._initialized:
            return
        print(f"init called again")
        self.logger = logging.getLogger(__name__)
        self._initialize_temp_base()

        # Register cleanup on exit
        # atexit.register(self._cleanup_all)
        self._initialized = True

    def _initialize_temp_base(self) -> None:
        """Initialize the base temporary directory."""
        try:
            # Create a base temporary directory for the application
            # self._temp_base = Path(tempfile.mkdtemp(prefix="sttm_sql_conversion_"))
            self._temp_base = Path(tempfile.gettempdir()) / "sttm_sql_conversion"
            self.logger.info(f"Initialized temporary base directory: {self._temp_base}")

            # Create standard subdirectories
            self._created_directories = {
                'data': self._temp_base / 'data',
                'output': self._temp_base / 'output',
                'temporary-data': self._temp_base / 'temporary-data',
                'abap_inputs': self._temp_base / 'data' / 'abap_inputs',
                'logs': self._temp_base / 'logs',
                'cache': self._temp_base / 'cache'
            }

            # Create all directories
            for name, path in self._created_directories.items():
                print(f"Creating directory: {name} at {path}")
                path.mkdir(parents=True, exist_ok=True)
                self.logger.debug(f"Created temporary directory: {name} -> {path}")

        except Exception as e:
            self.logger.error(f"Failed to initialize temporary base directory: {e}")
            # Fallback to system temp directory
            self._temp_base = Path(tempfile.gettempdir()) / "sttm_sql_conversion"
            self._temp_base.mkdir(exist_ok=True)

    def get_temp_base(self) -> Path:
        """Get the base temporary directory path."""
        # if self._temp_base is None:
        #     self._initialize_temp_base()
        return self._temp_base

    def get_directory(self, directory_type: str) -> Path:
        """
        Get a specific temporary directory path.

        Args:
            directory_type: Type of directory ('data', 'output', 'temporary-data',
                          'abap_inputs', 'logs', 'cache')

        Returns:
            Path object for the requested directory
        """
        if directory_type in self._created_directories:
            return self._created_directories[directory_type]
        print(f"directory not found so creating new")
        # Create custom directory if not in predefined list
        custom_path = self.get_temp_base() / directory_type
        custom_path.mkdir(parents=True, exist_ok=True)
        self._created_directories[directory_type] = custom_path

        self.logger.debug(f"Created custom temporary directory: {directory_type} -> {custom_path}")
        return custom_path

    def get_file_path(self, directory_type: str, filename: str) -> Path:
        """
        Get a full file path within a temporary directory.

        Args:
            directory_type: Type of directory
            filename: Name of the file

        Returns:
            Path object for the file
        """
        directory = self.get_directory(directory_type)
        return directory / filename

    def create_temp_file(self, directory_type: str, filename: str, content: str = None) -> Path:
        """
        Create a temporary file with optional content.

        Args:
            directory_type: Type of directory
            filename: Name of the file
            content: Optional content to write to the file

        Returns:
            Path object for the created file
        """
        file_path = self.get_file_path(directory_type, filename)

        if content is not None:
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(content)
                self.logger.debug(f"Created temporary file with content: {file_path}")
            except Exception as e:
                self.logger.error(f"Failed to create temporary file {file_path}: {e}")
                raise
        else:
            # Just ensure the parent directory exists
            file_path.parent.mkdir(parents=True, exist_ok=True)

        return file_path

    def cleanup_directory(self, directory_type: str) -> None:
        """
        Clean up a specific temporary directory.

        Args:
            directory_type: Type of directory to clean up
        """
        if directory_type in self._created_directories:
            directory = self._created_directories[directory_type]
            try:
                if directory.exists():
                    shutil.rmtree(directory)
                    self.logger.debug(f"Cleaned up temporary directory: {directory}")
                del self._created_directories[directory_type]
            except Exception as e:
                self.logger.error(f"Failed to cleanup directory {directory}: {e}")

    def _cleanup_all(self) -> None:
        """Clean up all temporary directories and files."""
        if self._temp_base and self._temp_base.exists():
            try:
                shutil.rmtree(self._temp_base)
                self.logger.info(f"Cleaned up all temporary directories: {self._temp_base}")
            except Exception as e:
                self.logger.error(f"Failed to cleanup temporary base directory: {e}")

    def get_legacy_path_mapping(self) -> Dict[str, str]:
        """
        Get mapping of legacy hardcoded paths to temporary paths.

        Returns:
            Dictionary mapping old paths to new temporary paths
        """
        temp_base_str = str(self.get_temp_base())

        return {
            'data': str(self.get_directory('data')),
            'output': str(self.get_directory('output')),
            'temporary-data': str(self.get_directory('temporary-data')),
            '../output': str(self.get_directory('output')),
            './output': str(self.get_directory('output')),
            'data/abap_inputs': str(self.get_directory('abap_inputs')),
            './data': str(self.get_directory('data')),
            '../data': str(self.get_directory('data')),
        }

    def migrate_legacy_path(self, legacy_path: str) -> str:
        """
        Convert a legacy hardcoded path to a temporary path.

        Args:
            legacy_path: Original hardcoded path

        Returns:
            Converted temporary path
        """
        legacy_path = legacy_path.replace('\\', '/')  # Normalize path separators

        # Handle relative paths and known patterns
        mappings = self.get_legacy_path_mapping()

        # Direct mapping
        if legacy_path in mappings:
            return mappings[legacy_path]

        # Pattern-based mapping
        for old_pattern, new_path in mappings.items():
            if legacy_path.endswith(old_pattern) or old_pattern in legacy_path:
                return legacy_path.replace(old_pattern, new_path)

        # Handle project root relative paths
        if legacy_path.startswith('../'):
            relative_part = legacy_path[3:]  # Remove '../'
            return str(self.get_temp_base() / relative_part)

        if legacy_path.startswith('./'):
            relative_part = legacy_path[2:]  # Remove './'
            return str(self.get_temp_base() / relative_part)

        # Default: treat as subdirectory of temp base
        return str(self.get_temp_base() / legacy_path)


# Global instance
_temp_manager = TempDirectoryManager()


# Convenience functions for easier usage
def get_temp_directory(directory_type: str = 'data') -> Path:
    """Get a temporary directory path."""
    return _temp_manager.get_directory(directory_type)


def get_temp_file_path(directory_type: str, filename: str) -> Path:
    """Get a temporary file path."""
    return _temp_manager.get_file_path(directory_type, filename)


def create_temp_file(directory_type: str, filename: str, content: str = None) -> Path:
    """Create a temporary file."""
    return _temp_manager.create_temp_file(directory_type, filename, content)


def get_output_directory() -> Path:
    """Get the output directory for generated files."""
    return _temp_manager.get_directory('output')


def get_data_directory() -> Path:
    """Get the data directory for input files."""
    return _temp_manager.get_directory('data')


def get_abap_inputs_directory() -> Path:
    """Get the ABAP inputs directory."""
    return _temp_manager.get_directory('abap_inputs')


def migrate_legacy_path(legacy_path: str) -> str:
    """Convert legacy hardcoded path to temporary path."""
    return _temp_manager.migrate_legacy_path(legacy_path)


def cleanup_temp_directories() -> None:
    """Clean up all temporary directories."""
    _temp_manager._cleanup_all()