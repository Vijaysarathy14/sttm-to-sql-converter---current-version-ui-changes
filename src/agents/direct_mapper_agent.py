"""Direct Mapper Agent for handling simple direct column mappings."""

from cmath import log
import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), '../..'))
import json
from typing import Dict, List, Any
from langchain_core.messages import HumanMessage, SystemMessage
from sqlglot import expressions as exp, logger

from src.core.base_agent import BaseAgent

class DirectMapperAgent(BaseAgent):
    """
    Direct Mapper Agent handles simple, direct one-to-one column mappings.
    Generates basic SQL SELECT expressions in the format: source_table.source_column AS target_column.
    """

    def __init__(self):
        super().__init__(
            agent_id="direct_mapper",
            description="Handles simple, direct one-to-one column mappings and generates basic SQL SELECT expressions"
        )

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        logger.info(f"Processing direct mapping for {input_data}")
        """
        Process a direct mapping rule and generate SQL expression.

        Args:
            input_data: Dictionary containing:
                - source_table: Source table name
                - source_column: Source column name
                - target_column: Target column name

        Returns:
            Dictionary with success status, SQL expression, and dependencies
        """
        try:
            self.update_state("processing", f"Processing direct mapping for {input_data.get('target_column')}")

            source_table = input_data.get("source_table")
            logger.info(f"Source table: {source_table}")
            source_column = input_data.get("source_column")
            logger.info(f"Source column: {source_column}")
            logger.info(f"Target column: {input_data.get('target_column')}")
            target_column = input_data.get("target_column")

            if not all([source_table, source_column, target_column]):
                return {
                    "success": False,
                    "error": "Missing required fields: source_table, source_column, or target_column"
                }

            # Generate SQL expression using SQLGlot
            sql_expression = self._generate_direct_mapping_sql(source_table, source_column, target_column)

            # Identify dependencies
            dependencies = [f"{source_table}.{source_column}"]

            self.update_state("completed", results={
                "sql_expression": sql_expression,
                "dependencies": dependencies
            })

            return {
                "success": True,
                "sql_expression": sql_expression,
                "dependencies": dependencies,
                "mapping_type": "DIRECT"
            }

        except Exception as e:
            error_msg = f"Error processing direct mapping: {str(e)}"
            self.update_state("error", error_message=error_msg)
            return {"success": False, "error": error_msg}

    def _generate_direct_mapping_sql(self, source_table: str, source_column: str, target_column: str) -> str:
        """Generate SQL expression for direct mapping using SQLGlot."""
        try:
            # Create column reference with table qualification
            column_ref = exp.column(source_column, table=source_table)

            # Create alias expression
            aliased_column = exp.alias_(column_ref, target_column)

            # Return the SQL representation
            return aliased_column.sql(pretty=True)

        except Exception as e:
            self.log_error(f"Error generating SQL for direct mapping: {str(e)}")
            # Fallback to simple string concatenation
            return f"{source_table}.{source_column} AS {target_column}"

    def validate_mapping(self, source_table: str, source_column: str, target_column: str) -> Dict[str, Any]:
        """
        Validate a direct mapping using LLM for additional checks.

        Args:
            source_table: Source table name
            source_column: Source column name
            target_column: Target column name

        Returns:
            Validation result with recommendations
        """
        try:
            system_prompt = self.get_system_prompt() + """
Your task is to validate a direct column mapping and provide recommendations.

Analyze the mapping for:
1. Naming conventions
2. Data type compatibility considerations
3. Potential data quality issues
4. Best practices

Return a JSON response with:
{
    "is_valid": boolean,
    "warnings": [list of warning messages],
    "recommendations": [list of recommendations],
    "sql_expression": "validated SQL expression"
}
"""

            user_message = f"""
Please validate this direct mapping:
- Source: {source_table}.{source_column}
- Target: {target_column}

Provide validation results and any recommendations for improvement.
"""

            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_message)
            ]

            response = self.invoke_llm(messages)

            try:
                return json.loads(response)
            except json.JSONDecodeError:
                return {
                    "is_valid": True,
                    "warnings": [],
                    "recommendations": ["Unable to parse LLM validation response"],
                    "sql_expression": f"{source_table}.{source_column} AS {target_column}"
                }

        except Exception as e:
            self.log_error(f"Error validating mapping: {str(e)}")
            return {
                "is_valid": True,
                "warnings": [f"Validation error: {str(e)}"],
                "recommendations": [],
                "sql_expression": f"{source_table}.{source_column} AS {target_column}"
            }
        
    def batch_process(self, mappings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Process multiple direct mappings in batch.

        Args:
            mappings: List of mapping dictionaries

        Returns:
            List of processing results
        """
        results = []
        logger.info(f"Starting batch processing for {(mappings)} mappings")
        for i, mapping in enumerate(mappings):
            self.log_info(f"Processing batch mapping {i+1}/{len(mappings)}")
            result = self.process(mapping)
            results.append(result)

        return results