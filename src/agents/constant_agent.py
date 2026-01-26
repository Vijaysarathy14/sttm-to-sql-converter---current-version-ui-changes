"""Constant Agent for handling fields assigned a static, constant value."""

import sys
import os
from typing import Dict, Any

sys.path.append(os.path.join(os.path.dirname(__file__), '../..'))
from src.core.base_agent import BaseAgent


class ConstantAgent(BaseAgent):
    """
    Constant Agent handles mappings where the target column is assigned a
    static value defined in the *source Description column*
    (format: constant:<value>)
    """

    def __init__(self):
        super().__init__(
            agent_id="constant_agent",
            description="Handles target fields explicitly set to a static constant value"
        )

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        print("INSIDE CONSTANT AGENT")
        """
        Process a CONSTANT mapping rule and generate SQL expression.

        Expected input:
            - source_description: e.g. "constant:01"
            - target_column: e.g. "0DISTR_CHAN"
        """
        try:
            target_column = input_data.get("target_column")
            source_description = input_data.get("source_description")

            self.update_state(
                "processing",
                f"Processing CONSTANT mapping for {target_column}"
            )

            if not target_column or not source_description:
                return {
                    "success": False,
                    "error": "Missing required fields: source_description or target_column"
                }

            # desc = source_description.strip()

            # # Validate & extract constant value
            # if not desc.lower().startswith("constant:"):
            #     return {
            #         "success": False,
            #         "error": f"Invalid CONSTANT format: {source_description}"
            #     }

            # constant_value = desc.split("constant:", 1)[1].strip()
            desc = source_description.replace("\xa0", " ").strip()
            desc_lower = desc.lower()

            if not desc_lower.startswith("constant"):
                return {
                    "success": False,
                    "error": f"Invalid CONSTANT format: {source_description}"
                }

            # Split on first colon safely
            parts = desc.split(":", 1)
            if len(parts) != 2:
                return {
                    "success": False,
                    "error": f"Invalid CONSTANT format: {source_description}"
                }

            constant_value = parts[1].strip()

            if constant_value == "":
                return {
                    "success": False,
                    "error": "Constant value is empty"
                }

            # Generate SQL
            if constant_value.isdigit():
                sql_expression = f"{constant_value} AS \"{target_column}\""
            else:
                sql_expression = f"'{constant_value}' AS \"{target_column}\""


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