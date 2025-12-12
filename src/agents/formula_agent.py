"""Formula Agent for translating SAP BW formulas into standard SQL expressions."""

import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), '../..'))
import json
import re
from typing import Dict, List, Any, Optional
from langchain_core.messages import HumanMessage, SystemMessage
import sqlglot
from sqlglot import expressions as exp

from src.core.base_agent import BaseAgent

class FormulaAgent(BaseAgent):
    """
    Formula Agent translates SAP BW formulas into standard SQL expressions.
    Handles function mapping from SAP syntax to standard SQL syntax.
    """

    def __init__(self):
        super().__init__(
            agent_id="formula_agent",
            description="Translates SAP BW formulas into standard SQL expressions using function mappings"
        )

        # Initialize SAP to SQL function mappings
        self.function_mappings = self._initialize_function_mappings()

    def _initialize_function_mappings(self) -> Dict[str, str]:
        """Initialize mapping dictionary from SAP functions to SQL functions."""
        return {
            # String functions
            "CONCAT": "CONCAT",
            "CONCATENATE": "CONCAT",
            "SUBSTRING": "SUBSTRING",
            "LEFT": "LEFT",
            "RIGHT": "RIGHT",
            "LENGTH": "LENGTH",
            "LEN": "LENGTH",
            "UPPER": "UPPER",
            "LOWER": "LOWER",
            "LTRIM": "LTRIM",
            "RTRIM": "RTRIM",
            "TRIM": "TRIM",
            "REPLACE": "REPLACE",

            # Date functions
            "DATE_ADD": "DATEADD",
            "DATE_SUB": "DATEADD",  # Will need negation
            "DATEDIFF": "DATEDIFF",
            "YEAR": "YEAR",
            "MONTH": "MONTH",
            "DAY": "DAY",
            "GETDATE": "GETDATE",
            "NOW": "NOW",

            # Numeric functions
            "ROUND": "ROUND",
            "FLOOR": "FLOOR",
            "CEIL": "CEILING",
            "ABS": "ABS",
            "MOD": "MOD",

            # Conditional functions
            "CASE": "CASE",
            "WHEN": "WHEN",
            "IF": "CASE",
            "IIF": "CASE",

            # Aggregation functions
            "SUM": "SUM",
            "AVG": "AVG",
            "COUNT": "COUNT",
            "MIN": "MIN",
            "MAX": "MAX",

            # Null handling
            "ISNULL": "ISNULL",
            "COALESCE": "COALESCE",
            "NULLIF": "NULLIF"
        }

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process a formula mapping rule and generate SQL expression.

        Args:
            input_data: Dictionary containing:
                - formula: SAP BW formula string
                - target_column: Target column name

        Returns:
            Dictionary with success status, SQL expression, and dependencies
        """
        try:
            self.update_state("processing", f"Processing formula for {input_data.get('target_column')}")

            formula = input_data.get("formula")
            target_column = input_data.get("target_column")

            if not formula or not target_column:
                return {
                    "success": False,
                    "error": "Missing required fields: formula or target_column"
                }

            # First attempt: Rule-based conversion
            sql_expression, dependencies = self._convert_formula_rule_based(formula, target_column)

            # If rule-based conversion fails or is incomplete, use LLM
            if not sql_expression or "UNKNOWN_FUNCTION" in sql_expression:
                llm_result = self._convert_formula_with_llm(formula, target_column)
                if llm_result["success"]:
                    sql_expression = llm_result["sql_expression"]
                    dependencies.extend(llm_result.get("dependencies", []))

            # Validate the generated SQL
            validation_result = self._validate_sql_expression(sql_expression)
            if not validation_result["is_valid"]:
                # Try LLM conversion as fallback
                llm_result = self._convert_formula_with_llm(formula, target_column)
                if llm_result["success"]:
                    sql_expression = llm_result["sql_expression"]
                    dependencies = llm_result.get("dependencies", [])

            self.update_state("completed", results={
                "sql_expression": sql_expression,
                "dependencies": dependencies
            })

            return {
                "success": True,
                "sql_expression": sql_expression,
                "dependencies": list(set(dependencies)),  # Remove duplicates
                "mapping_type": "FORMULA"
            }

        except Exception as e:
            error_msg = f"Error processing formula: {str(e)}"
            self.update_state("error", error_message=error_msg)
            return {"success": False, "error": error_msg}

    def _convert_formula_rule_based(self, formula: str, target_column: str) -> tuple[str, List[str]]:
        """Convert SAP formula to SQL using rule-based approach."""
        try:
            # Extract dependencies (table.column references)
            dependencies = self._extract_dependencies(formula)

            # Convert SAP functions to SQL functions
            converted_formula = formula
            for sap_func, sql_func in self.function_mappings.items():
                # Case-insensitive replacement
                pattern = rf'\b{re.escape(sap_func)}\b'
                converted_formula = re.sub(pattern, sql_func, converted_formula, flags=re.IGNORECASE)

            # Handle specific SAP syntax conversions
            converted_formula = self._handle_special_sap_syntax(converted_formula)

            # Create aliased expression
            try:
                # Parse and validate using sqlglot
                parsed_expr = sqlglot.parse_one(converted_formula)
                aliased_expr = exp.alias_(parsed_expr, target_column)
                sql_expression = aliased_expr.sql(pretty=True)
            except:
                # Fallback to simple aliasing
                sql_expression = f"({converted_formula}) AS {target_column}"

            return sql_expression, dependencies

        except Exception as e:
            self.log_error(f"Rule-based conversion failed: {str(e)}")
            return "", []

    def _extract_dependencies(self, formula: str) -> List[str]:
        """Extract table.column dependencies from formula."""
        dependencies = []

        # Pattern to match table.column references
        pattern = r'\b([A-Z][A-Z0-9_]*\.[A-Z][A-Z0-9_]*)\b'
        matches = re.findall(pattern, formula, re.IGNORECASE)

        for match in matches:
            dependencies.append(match)

        return dependencies

    def _handle_special_sap_syntax(self, formula: str) -> str:
        """Handle special SAP syntax conversions."""
        # Handle SAP concatenation operator
        formula = formula.replace("&&", "+")

        # Handle SAP IF statements - convert to CASE
        if_pattern = r'IF\s*\(\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^)]+)\s*\)'
        formula = re.sub(if_pattern, r'CASE WHEN \1 THEN \2 ELSE \3 END', formula, flags=re.IGNORECASE)

        # Handle DATE_SUB function (convert to DATEADD with negative value)
        date_sub_pattern = r'DATE_SUB\s*\(\s*([^,]+)\s*,\s*([^)]+)\s*\)'
        formula = re.sub(date_sub_pattern, r'DATEADD(day, -(\2), \1)', formula, flags=re.IGNORECASE)

        return formula

    def _convert_formula_with_llm(self, formula: str, target_column: str) -> Dict[str, Any]:
        """Convert SAP formula to SQL using LLM."""
        try:
            system_prompt = self.get_system_prompt() + """
Your task is to convert SAP BW formulas into standard SQL expressions.

Rules for conversion:
1. Convert SAP functions to their SQL equivalents
2. Handle table.column references properly
3. Ensure proper SQL syntax
4. Add appropriate aliasing
5. Handle SAP-specific operators and syntax

Return a JSON response with:
{
    "success": boolean,
    "sql_expression": "converted SQL expression with alias",
    "dependencies": ["list of table.column references"],
    "explanation": "brief explanation of conversions made"
}
"""

            user_message = f"""
Convert this SAP BW formula to SQL:

Formula: {formula}
Target Column: {target_column}

Available function mappings: {json.dumps(self.function_mappings, indent=2)}

Provide the converted SQL expression with proper aliasing.
"""

            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_message)
            ]

            response = self.invoke_llm(messages)

            try:
                result = json.loads(response)
                return result
            except json.JSONDecodeError:
                return {
                    "success": False,
                    "error": "Failed to parse LLM response as JSON"
                }

        except Exception as e:
            self.log_error(f"LLM conversion failed: {str(e)}")
            return {"success": False, "error": str(e)}

    def _validate_sql_expression(self, sql_expression: str) -> Dict[str, bool]:
        """Validate the generated SQL expression."""
        try:
            # Try parsing with sqlglot
            sqlglot.parse_one(sql_expression)
            return {"is_valid": True}
        except Exception as e:
            self.log_error(f"SQL validation failed: {str(e)}")
            return {"is_valid": False, "error": str(e)}

    def add_custom_function_mapping(self, sap_function: str, sql_function: str):
        """Add a custom function mapping."""
        self.function_mappings[sap_function.upper()] = sql_function
        self.log_info(f"Added custom mapping: {sap_function} -> {sql_function}")

    def get_supported_functions(self) -> List[str]:
        """Get list of supported SAP functions."""
        return list(self.function_mappings.keys())

    def batch_process(self, formulas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Process multiple formulas in batch.

        Args:
            formulas: List of formula dictionaries

        Returns:
            List of processing results
        """
        results = []

        for i, formula_data in enumerate(formulas):
            self.log_info(f"Processing batch formula {i+1}/{len(formulas)}")
            result = self.process(formula_data)
            results.append(result)

        return results