"""No Update Agent for handling fields that should be explicitly set to NULL."""

import sys
import os
from typing import Dict, Any

# Assuming src.core.base_agent exists
sys.path.append(os.path.join(os.path.dirname(__file__), '../..'))
from src.core.base_agent import BaseAgent

class NoUpdateAgent(BaseAgent):
    """
    NoUpdate Agent handles mappings where the target column should be explicitly
    set to NULL or a static default value, bypassing source data retrieval.
    """

    def __init__(self):
        super().__init__(
            agent_id="no_update_agent",
            description="Handles target fields explicitly marked as NO_UPDATE (NULL)"
        )

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        self.log_info("INSIDE NOPDATE")
        """
        Process a NO_UPDATE mapping rule and generate SQL expression: NULL AS target_column.

        Args:
            input_data: Dictionary containing:
                - target_column: Target column name (e.g., '0BBP_PROD')

        Returns:
            Dictionary with success status, SQL expression, and dependencies
        """
        try:
            self.update_state("processing", f"Processing NO_UPDATE mapping for {input_data.get('target_column')}")

            target_column = input_data.get("target_column")
            
            if not target_column:
                return {
                    "success": False,
                    "error": "Missing required field: target_column"
                }

            # The standard expression for NO_UPDATE is NULL
            sql_expression = f"NULL AS {target_column}"

            self.update_state("completed", results={
                "sql_expression": sql_expression,
                "dependencies": []
            })

            return {
                "success": True,
                "sql_expression": sql_expression,
                "dependencies": [],
                "mapping_type": "NO_UPDATE"
            }

        except Exception as e:
            error_msg = f"Error processing NO_UPDATE mapping: {str(e)}"
            self.update_state("error", error_message=error_msg)
            return {"success": False, "error": error_msg}
