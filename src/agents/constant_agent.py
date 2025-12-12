"""Constant Agent for handling fields assigned a static, constant value."""

import sys
import os
from typing import Dict, Any

# Assuming src.core.base_agent exists
sys.path.append(os.path.join(os.path.dirname(__file__), '../..'))
from src.core.base_agent import BaseAgent

class ConstantAgent(BaseAgent):
    """
    Constant Agent handles mappings where the target column is assigned a 
    static value specified in the Rule Context.
    """

    def __init__(self):
        super().__init__(
            agent_id="constant_agent",
            description="Handles target fields explicitly set to a static constant value"
        )

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process a CONSTANT mapping rule and generate SQL expression: 'Value' AS target_column.

        Args:
            input_data: Dictionary containing:
                - constant_value: The static value
                - target_column: Target column name 

        Returns:
            Dictionary with success status, SQL expression, and dependencies
        """
        try:
            self.update_state("processing", f"Processing CONSTANT mapping for {input_data.get('target_column')}")

            constant_value = input_data.get("constant_value")
            target_column = input_data.get("target_column")
            
            if constant_value is None or not target_column:
                return {
                    "success": False,
                    "error": "Missing required fields: constant_value or target_column"
                }

            # Generate SQL expression: wrap constant in single quotes for safety
            sql_expression = f"'{constant_value}' AS {target_column}"

            self.update_state("completed", results={
                "sql_expression": sql_expression,
                "dependencies": []
            })

            return {
                "success": True,
                "sql_expression": sql_expression,
                "dependencies": [],
                "mapping_type": "CONSTANT"
            }

        except Exception as e:
            error_msg = f"Error processing CONSTANT mapping: {str(e)}"
            self.update_state("error", error_message=error_msg)
            return {"success": False, "error": error_msg}