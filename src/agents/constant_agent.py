"""Constant Agent for handling fields assigned a static, constant value."""

import sys
import os
from typing import Dict, Any

sys.path.append(os.path.join(os.path.dirname(__file__), '../..'))
from src.core.base_agent import BaseAgent


class ConstantAgent(BaseAgent):
    """
    Constant Agent handles mappings where the target column
    is assigned a static value extracted from STTM Description
    (e.g. 'Constant: XY').

    NOTE:
    - Validation & extraction are done in Orchestrator
    - This agent ONLY generates SQL
    """

    def __init__(self):
        super().__init__(
            agent_id="constant_agent",
            description="Formats SQL for constant value mappings"
        )

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            target_column = input_data.get("target_column")
            constant_value = input_data.get("constant_value")

            self.update_state(
                "processing",
                f"Processing CONSTANT mapping for {target_column}"
            )

            if not target_column or constant_value is None:
                return {
                    "success": False,
                    "error": "Missing required fields: constant_value or target_column"
                }

            # Generate SQL expression
            value_str = str(constant_value)
            if value_str.isdigit() and not value_str.startswith("0"):
                sql_expression = f"{constant_value} AS \"{target_column}\""
            else:
                sql_expression = f"'{constant_value}' AS \"{target_column}\""

            self.update_state(
                "completed",
                results={
                    "sql_expression": sql_expression,
                    "dependencies": []
                }
            )

            return {
                "success": True,
                "sql_expression": sql_expression,
                "dependencies": [],
                "mapping_type": "CONSTANT"
            }

        except Exception as e:
            error_msg = f"Error processing CONSTANT mapping: {str(e)}"
            self.update_state("error", error_message=error_msg)
            return {
                "success": False,
                "error": error_msg
            }
