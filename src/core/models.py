"""Data models for the STTM to SQL conversion system."""

from typing import Dict, List, Optional, Any, Union
from dataclasses import dataclass
from enum import Enum

class MappingType(Enum):
    """Enumeration of mapping types in STTM."""
    DIRECT = "DIRECT"
    FORMULA = "FORMULA"
    NO_UPDATE = "NO_UPDATE"
    ROUTINE = "ROUTINE"
    CONSTANT = "CONSTANT"

@dataclass
class STTMMapping:
    """Represents a single mapping rule from STTM."""
    target_column: str
    mapping_type: MappingType
    source_table: Optional[str] = None
    source_column: Optional[str] = None
    formula: Optional[str] = None
    abap_routine: Optional[str] = None
    description: Optional[str] = None
    target_table:str = None

@dataclass
class STTMDefinition:
    """Represents the complete STTM definition."""
    source_tables: List[str]
    target_table: str
    mappings: List[STTMMapping]
    start_routine: Optional[str] = None
    routine_abap_code: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

@dataclass
class SQLSnippet:
    """Represents a generated SQL snippet for a column."""
    column_name: str
    sql_expression: str
    dependencies: List[str]  # List of source tables/columns used
    mapping_type: MappingType
    target_table: str  # Target table from STTM CSV
    source_table: str  # Source table from STTM CSV
    abap_routine: Optional[str] = None

@dataclass
class ConsolidatedSQL:
    """Represents the final consolidated SQL script."""
    sql_script: str
    source_tables: List[str]
    target_columns: List[str]
    metadata: Optional[Dict[str, Any]] = None

@dataclass
class AgentMessage:
    """Represents a message between agents."""
    sender: str
    receiver: str
    message_type: str
    payload: Dict[str, Any]
    timestamp: Optional[str] = None

@dataclass
class AgentState:
    """Represents the state of an agent in the workflow."""
    agent_id: str
    status: str
    current_task: Optional[str] = None
    results: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None