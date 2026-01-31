"""SQL Consolidator Agent v2 - Fixed implementation for ABAP routine joins using sqlglot."""

import sys
import os
import json
import re
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass
from enum import Enum

sys.path.append(os.path.join(os.path.dirname(__file__), "../.."))

from langchain_core.messages import HumanMessage, SystemMessage
import sqlglot
from sqlglot import expressions as exp

from src.core.base_agent import BaseAgent
from src.core.models import SQLSnippet, MappingType


class SQLConsolidatorAgentV2(BaseAgent):
    """
    SQL Consolidator Agent v2 - Fixed implementation that properly handles ABAP routines as joins.

    Key improvements:
    1. Properly extracts join conditions from ABAP routine WHERE clauses
    2. Handles TRAN_STRUCTURE references correctly
    3. Creates proper subqueries with all necessary columns
    4. Maintains non-join WHERE conditions inside subqueries
    """

    def __init__(self):
        super().__init__(
            agent_id="sql_consolidator_v2",
            description="Fixed SQL consolidator that properly handles ABAP routine joins using sqlglot",
        )

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Main processing method for SQL consolidation."""
        try:
            sql_snippets = input_data["sql_snippets"]
            column_transformations = []

            for snippet in sql_snippets:
                column_transformations.append({
                    "target_column": snippet["column_name"],
                    "expression": snippet["sql_expression"],
                    "dependencies": snippet.get("dependencies", []),
                    "source_table": snippet.get("source_table"),
                    "target_table": snippet.get("target_table"),
                    "rule_type": snippet.get("mapping_type"),
                    "abap_routine": snippet.get("abap_routine")
                })
            
            self.update_state(
                "processing", "Consolidating SQL snippets with fixed ABAP routine logic"
            )

            sql_snippets: List[Dict] = input_data.get("sql_snippets", [])
            self.log_info(f"***** SQL SNIPPET ****, {sql_snippets}")

            if not sql_snippets:
                return {
                    "success": False,
                    "error": "No SQL snippets provided for consolidation",
                }

            # Convert to SQLSnippet objects
            snippet_objs = self._convert_to_snippet_objects(sql_snippets)

            # Build consolidated SQL using fixed logic
            consolidated_result = self._build_consolidated_sql_fixed(snippet_objs)

            if consolidated_result["success"]:
                # --- New Step: Validate and refine SQL iteratively ---
                print(consolidated_result["sql_script"],"sqlscript")
                validation_result = self.validate_and_refine_sql(
                    consolidated_result["sql_script"]
                    
                )

                if not validation_result["success"]:
                    self.log_error(
                        "SQL validation failed: " + validation_result.get("error", "Unknown")
                    )
                    return {"success": False, "error": "SQL validation failed"}

                refined_sql = validation_result["refined_sql"]

                # Update orchestrator state with final refined SQL
                self.update_state(
                    "completed",
                    results={
                        "consolidated_sql": refined_sql,
                        "snippets_count": len(sql_snippets),
                    },
                )

                return {
                    "success": True,
                    "consolidated_sql": refined_sql,
                    "column_transformations": column_transformations,
                    "metadata": {
                        "snippets_processed": len(sql_snippets),
                        "consolidation_method": "fixed_v2",
                        "validation_iterations": validation_result.get("iterations", 0),
                        "issues_history": validation_result.get("issues_history", []),
                    },
                }

            else:
                return consolidated_result

        except Exception as e:
            error_msg = f"Error consolidating SQL: {str(e)}"
            self.update_state("error", error_message=error_msg)
            return {"success": False, "error": error_msg}

    def _convert_to_snippet_objects(self, sql_snippets: List[Dict]) -> List[SQLSnippet]:
        """Convert dictionary snippets to SQLSnippet objects."""
        snippet_objs = []

        for snippet in sql_snippets:
            if isinstance(snippet, SQLSnippet):
                snippet_objs.append(snippet)
            else:
                snippet_objs.append(
                    SQLSnippet(
                        column_name=snippet.get("column_name"),
                        sql_expression=snippet.get("sql_expression"),
                        dependencies=snippet.get("dependencies", []),
                        mapping_type=MappingType(snippet.get("mapping_type", "DIRECT")),
                        target_table=snippet.get("target_table"),
                        source_table=snippet.get("source_table"),
                        abap_routine=snippet.get("abap_routine"),
                    )
                )

        return snippet_objs

    def _build_consolidated_sql_fixed(
        self, sql_snippets: List[SQLSnippet]
    ) -> Dict[str, Any]:
        """Build consolidated SQL with fixed ABAP routine join logic."""
        try:
            # Separate snippets by mapping type
            direct_snippets = []
            formula_snippets = []
            routine_snippets = []
            no_update_snippets = []
            constant_snippets = []
            for snippet in sql_snippets:
                if snippet.mapping_type == MappingType.DIRECT:
                    direct_snippets.append(snippet)
                elif snippet.mapping_type == MappingType.FORMULA:
                    formula_snippets.append(snippet)
            
                elif snippet.mapping_type == MappingType.ROUTINE:
                    routine_snippets.append(snippet)
                elif snippet.mapping_type == MappingType.NO_UPDATE:
                    no_update_snippets.append(snippet)
                    # self.log_info(no_update_snippets,"no_update")
                elif snippet.mapping_type == MappingType.CONSTANT:
                    constant_snippets.append(snippet)
                    self.log_info(f"NO UPDATE SNIPPET: {snippet}")
            # Get the main source table (should be consistent across snippets)
            main_source_table = self._get_main_source_table(sql_snippets)

            # Build the main SELECT statement
            select_columns = []
            join_clauses = []

            # Add DIRECT columns
            for snippet in direct_snippets:
                select_columns.append(self._build_select_column(snippet))

            # Add FORMULA columns
            for snippet in formula_snippets:
                select_columns.append(self._build_select_column(snippet))

            # Add NO_UPDATE columns
            for snippet in no_update_snippets:
                select_columns.append(self._build_select_column(snippet))
            # Add CONSTANT columns
            for snippet in constant_snippets:
                select_columns.append(self._build_select_column(snippet))
            # Process ROUTINE snippets and create joins
            subquery_alias_counter = 0
            for snippet in routine_snippets:
                join_info = self._process_routine_snippet(
                    snippet, subquery_alias_counter
                )
                if join_info:
                    select_columns.append(
                        f"{join_info['alias']}.{join_info['select_column']} AS {snippet.column_name}"
                    )
                    join_clauses.append(join_info["join_clause"])
                    subquery_alias_counter += 1

            # Build the final SQL
            select_clause = "SELECT\n  " + ",\n  ".join(select_columns)
            from_clause = f"FROM {main_source_table}"

            sql_parts = [select_clause, from_clause]
            if join_clauses:
                sql_parts.extend(join_clauses)

            consolidated_sql = "\n".join(sql_parts)

            return {
                "success": True,
                "sql_script": consolidated_sql,
                "method": "fixed_v2",
            }

        except Exception as e:
            self.log_error(f"Fixed consolidation failed: {str(e)}")
            return {"success": False, "error": str(e)}

    def _get_main_source_table(self, snippets: List[SQLSnippet]) -> str:
        self.log_info(f"INSIDE GET MAIN SORUCE TABLE {snippets}")
        """Extract the main source table from snippets."""
        # Look for the most common source_table
        source_tables = [s.source_table for s in snippets if s.source_table]
        if source_tables:
            self.log_info("INSIDE if source tables")
            # Return the most common source table
            from collections import Counter

            return source_tables[0]
            # return Counter(source_tables).most_common(1)[0][0]
        return "SOURCE_TABLE_RSDS"  # fallback

    def _build_select_column(self, snippet: SQLSnippet) -> str:
        """Build a SELECT column expression for direct/formula snippets."""
        sql_expr = snippet.sql_expression

        # If the expression already has an alias, use it as-is
        if " AS " in sql_expr.upper():
            return sql_expr

        # Otherwise, add the column name as alias
        return f"{sql_expr} AS {snippet.column_name}"

    def _process_routine_snippet(
        self, snippet: SQLSnippet, alias_counter: int
    ) -> Optional[Dict[str, Any]]:
        """
        Process a ROUTINE snippet and extract join information.

        The logic:
        1. Parse the ABAP routine SQL
        2. Extract WHERE conditions
        3. Identify join conditions (references to TRAN_STRUCTURE or source fields)
        4. Keep other WHERE conditions in the subquery
        5. Build the join clause
        """
        try:
            sql_expr = snippet.sql_expression.strip()
            if sql_expr.endswith(";"):
                sql_expr = sql_expr[:-1]

            # Remove outer parentheses and AS clause if present
            sql_expr = self._clean_routine_expression(sql_expr)

            # Parse the SQL
            try:
                parsed = sqlglot.parse_one(sql_expr, read="tsql")
            except Exception as e:
                self.log_error(f"Failed to parse routine SQL: {sql_expr}, error: {e}")
                return None

            # Handle case where we get a subquery instead of select
            if isinstance(parsed, exp.Subquery):
                parsed = parsed.this

            if not isinstance(parsed, exp.Select):
                self.log_error(f"Expected SELECT statement, got: {type(parsed)}")
                return None

            # Extract join conditions and remaining WHERE conditions
            join_condition, remaining_where, join_column_info = (
                self._extract_join_conditions(parsed, snippet)
            )

            # if not join_condition:
            #     self.log_error(
            #         f"No join condition found for routine: {snippet.column_name}"
            #     )
            #     return None

            # Build the subquery with remaining WHERE conditions
            subquery_alias = f"tmp_tbl{alias_counter}"
            subquery = self._build_subquery(parsed, remaining_where, join_column_info)

            # Build the join clause
            join_clause = (
                f"JOIN (\n{subquery}\n) AS {subquery_alias}\n  ON {join_condition}"
            )

            # Determine which column to select from the subquery
            select_column = self._get_subquery_select_column(parsed)

            return {
                "alias": subquery_alias,
                "select_column": select_column,
                "join_clause": join_clause,
            }

        except Exception as e:
            self.log_error(
                f"Error processing routine snippet {snippet.column_name}: {str(e)}"
            )
            return None

    def _clean_routine_expression(self, sql_expr: str) -> str:
        """Clean the routine expression by removing outer parentheses and AS clauses."""
        # Remove leading/trailing parentheses and AS clauses
        sql_expr = sql_expr.strip()

        # Remove AS clause at the end (including alias)
        as_pattern = r"\)\s+AS\s+\w+\s*$"
        sql_expr = re.sub(as_pattern, ")", sql_expr, flags=re.IGNORECASE)

        # Remove leading/trailing parentheses
        if sql_expr.startswith("(") and sql_expr.endswith(")"):
            sql_expr = sql_expr[1:-1].strip()

        return sql_expr

    def _extract_join_conditions(
        self, parsed_select: exp.Select, snippet: SQLSnippet
    ) -> Tuple[Optional[str], Optional[exp.Expression], Dict[str, str]]:
        """
        Extract join conditions from the WHERE clause.

        Returns:
        - join_condition: SQL string for the ON clause
        - remaining_where: sqlglot expression for remaining WHERE conditions
        - join_column_info: Dictionary with column information for subquery
        """
        where_clause = parsed_select.find(exp.Where)
        if not where_clause:
            return None, None, {}

        # Split WHERE conditions
        conditions = self._split_where_conditions(where_clause.this)

        join_conditions = []
        other_conditions = []
        join_column_info = {}

        for condition in conditions:
            condition_sql = condition.sql()

            # Check if this condition references TRAN_STRUCTURE or source fields
            if self._is_join_condition(condition_sql, snippet):
                # Extract the join information
                join_info = self._extract_join_info(condition,snippet)
                if join_info:
                    join_conditions.append(join_info["condition"])
                    join_column_info.update(join_info["columns"])
            else:
                other_conditions.append(condition)

        # Build final join condition
        if not join_conditions:
            return None, None, {}

        join_condition_sql = " AND ".join(join_conditions)

        # Build remaining WHERE expression
        remaining_where = None
        if other_conditions:
            remaining_where = other_conditions[0]
            for cond in other_conditions[1:]:
                remaining_where = exp.And(this=remaining_where, expression=cond)
        self.log_info(
            f"extracted result {join_condition_sql} :: {remaining_where} :: {join_column_info}"
        )
        return join_condition_sql, remaining_where, join_column_info

    def _split_where_conditions(
        self, where_expr: exp.Expression
    ) -> List[exp.Expression]:
        """Split WHERE expression into individual conditions."""
        if isinstance(where_expr, exp.And):
            return self._split_where_conditions(
                where_expr.this
            ) + self._split_where_conditions(where_expr.expression)
        elif isinstance(where_expr, exp.Paren):
            return self._split_where_conditions(where_expr.this)
        else:
            return [where_expr]

    def _is_join_condition(self, condition_sql: str, snippet: SQLSnippet) -> bool:
        """Check if a condition is a join condition."""
        condition_upper = condition_sql.upper()

        # Check for TRAN_STRUCTURE reference
        if "TRAN_STRUCTURE" in condition_upper or "SOURCE_FIELDS" in condition_upper:
            return True

        # Check for source table reference (if available)
        if snippet.source_table.upper() in condition_upper:
            # Additional check: should have a column reference that could be a join key
            return True

        return False

    def _extract_join_info(self, condition: exp.Expression, snippet: SQLSnippet) -> Optional[Dict[str, Any]]:
        """Extract join information from a condition."""
        try:
            # if isinstance(condition, exp.In):
            self.log_info(f"INSIDE IN CONDITION {condition}")
            # Handle IN conditions like: BIC_BW_EANUPC IN (SELECT zzean11 FROM TRAN_STRUCTURE)
            lhs = condition.this.sql()

            # Check if RHS is a subquery referencing TRAN_STRUCTURE
            subqueries = list(condition.find_all(exp.Subquery))
            if subqueries:
                subquery = subqueries[0]
                subquery_sql = subquery.sql()
                self.log_info(f"SUBQUERY SQL: {subquery_sql}")
                if "TRAN_STRUCTURE" in subquery_sql.upper():
                    # Extract the column from the subquery
                    select_stmt = subquery.this
                    self.log_info(
                        f"SELECT STMT: {select_stmt} ::: {isinstance(select_stmt, exp.Select)} ::: { select_stmt.expressions}"
                    )
                    if isinstance(select_stmt, exp.Select) and select_stmt.expressions:
                        rhs_column = select_stmt.expressions[0].sql()

                        # Build the join condition using source table
                        # The pattern is: subquery_column = main_table.column
                        # Based on the example: BIC_BW_EANUPC = RSDS.zzean11
                        join_condition = f"{lhs} = RSDS.{rhs_column}"
                        self.log_info(
                            f"JOIN CONDITION: {join_condition} ::: {rhs_column} ::: {lhs}"
                        )

                        return {
                            "condition": join_condition,
                            "columns": {"lhs": lhs, "rhs": rhs_column},
                        }

            # elif isinstance(condition, (exp.EQ, exp.Binary)):
            else:
                # Handle equality conditions
                lhs = condition.this.sql()
                rhs = condition.expression.sql()
                self.log_info(f"EQ CONDITION LHS: {lhs}, RHS: {rhs}")

                # Check if one side references source table/fields
                if "TRAN_STRUCTURE" in lhs.upper() or "TRAN_STRUCTURE" in rhs.upper() or "SOURCE_FIELDS" in lhs.upper() or "SOURCE_FIELDS" in rhs.upper() or snippet.source_table.upper() in lhs.upper() or snippet.source_table.upper() in rhs.upper():
                    self.log_info("FOUND TRAN_STRUCTURE in condition")
                    return {
                        "condition": f"{lhs} = {rhs}",
                        "columns": {"lhs": lhs, "rhs": rhs},
                    }

        except Exception as e:
            self.log_error(f"Error extracting join info: {str(e)}")

        return None

    def _build_subquery(
        self,
        original_select: exp.Select,
        remaining_where: Optional[exp.Expression],
        join_column_info: Dict[str, str],
    ) -> str:
        """Build the subquery with necessary columns and remaining WHERE conditions."""
        try:
            # Create a copy of the original select
            subquery = original_select.copy()

            # Ensure all necessary columns are in the SELECT list
            current_columns = [expr.sql() for expr in subquery.expressions]

            # Add join columns if not present
            for col_key, col_name in join_column_info.items():
                if col_name not in current_columns:
                    subquery.expressions.append(exp.column(col_name))

            # Update WHERE clause with remaining conditions
            if remaining_where:
                subquery.set("where", exp.Where(this=remaining_where))
            else:
                # Remove WHERE clause if no remaining conditions
                subquery.args.pop("where", None)

            # Format the subquery
            return "  " + "\n  ".join(subquery.sql(pretty=True).split("\n"))

        except Exception as e:
            self.log_error(f"Error building subquery: {str(e)}")
            # Fallback to original SQL
            return "  " + original_select.sql(pretty=True)

    def _get_subquery_select_column(self, parsed_select: exp.Select) -> str:
        """Get the main column to select from the subquery."""
        try:
            # Get the first column in the SELECT list
            if parsed_select.expressions:
                first_expr = parsed_select.expressions[0]
                if isinstance(first_expr, exp.Alias):
                    return first_expr.alias
                else:
                    # Extract column name
                    col_name = first_expr.sql()
                    if "." in col_name:
                        col_name = col_name.split(".")[-1]
                    return col_name
        except Exception:
            pass

        return "*"  # fallback
    def validate_and_refine_sql(self, sql_script: str, max_iterations: int = 5) -> Dict[str, Any]:
        """
        Validates and refines SQL in iterative manner:

        1. Validate syntax via SQLGlot.
        2. Ask LLM for MS SQL dialect feedback (check LIMIT, AGGREGATIONS, etc.)
        - If valid, LLM returns "LGTM"
        - Else LLM returns FIX PLAN.
        3. LLM applies FIX PLAN and rewrites the SQL.
        4. Repeat until LGTM or max iterations.
        """

        import json
        import re
        import sqlglot

        def clean_output(text: str) -> str:
            text = text.strip()
            text = re.sub(r"```(?:sql|json)?", "", text).replace("```", "").strip()
            return text

        prefix = "[sql_consolidator_iterative]"
        refined_sql = sql_script
        iteration = 0

        self.log_info(f"{prefix} Starting refinement process...")
        self.log_info(f"{prefix} Initial SQL:\n{refined_sql}")

        while iteration < max_iterations:
            iteration += 1
            self.log_info(f"{prefix} --- Iteration {iteration}/{max_iterations} ---")

            # ---------------------------------------------
            # Step 1: SYNTAX VALIDATION
            # ---------------------------------------------
            try:
                sqlglot.parse_one(refined_sql, read="tsql")
                self.log_info(f"{prefix} Syntax Check: VALID ✅")
                syntax_ok = True
            except Exception as e:
                syntax_ok = False
                self.log_info(f"{prefix} Syntax Check: INVALID ❌ - {e}")

            # ---------------------------------------------
            # Step 2: LLM generates VALIDATION FEEDBACK
            # ---------------------------------------------
            system_prompt_feedback = f"""
    You are a strict SQL Validator for Microsoft SQL Server (TSQL).

    Check the SQL for:
    - Syntax correctness
    - Whether syntax follows MS SQL Server rules
    - Detect LIMIT, OFFSET, unsupported dialect constructs
    - Ensure GROUP BY usage is correct
    - Use ROW_NUMBER() instead of LIMIT/TOP when required

    ⚠️ Formatting Rules:
    - Do NOT use square brackets [] for identifiers or aliases.
    - ❌ Never create CTE Query for the SQL generation.
    - DO NOT change the field names or table names.
    - Do NOT rewrite alias names unless needed for correctness.

    Return exactly one response:

    1️⃣  "LGTM"  → if the query is fully valid AND follows formatting rules.

    2️⃣  FIX PLAN → A **list of changes** needed. DO NOT rewrite the SQL here.
    """

            user_message_feedback = f"SQL to validate:\n{refined_sql}"

            messages_feedback = [
                SystemMessage(content=system_prompt_feedback),
                HumanMessage(content=user_message_feedback)
            ]

            feedback = clean_output(self.invoke_llm(messages_feedback))
            self.log_info(f"{prefix} Feedback from LLM:\n{feedback}")

            if feedback.strip().upper() == "LGTM":
                self.log_info(f"{prefix} Query validated successfully 🎉 No changes needed.")
                break

            # ---------------------------------------------
            # Step 3: APPLY FIX USING FEEDBACK
            # ---------------------------------------------
            system_prompt_fix = f"""
    You are a SQL rewriting assistant.

    Apply the FIX PLAN to the provided SQL.

    STRICT Formatting Rules:
    - ❌ Do NOT use square brackets [] around identifiers (NO `[col]`).
    - ❌ Do NOT use quoted identifiers unless mandatory.
    - ❌ Never create CTE Query for the SQL generation.
    - ✔️ Use simple aliasing: alias_name or 0MATERIAL (no []).
    Requirements:
    - Preserve logic and joins exactly.
    - Only modify what the FIX PLAN requires.
    - KEEP ROW_NUMBER() logic if present.
    Return ONLY the corrected SQL. No explanation.
    """

            messages_fix = [
                SystemMessage(content=system_prompt_fix),
                HumanMessage(content=f"Original SQL:\n{refined_sql}\n\nFix Plan:\n{feedback}")
            ]

            corrected_output = clean_output(self.invoke_llm(messages_fix))
            self.log_info(f"{prefix} Revised SQL:\n{corrected_output}")

            refined_sql = corrected_output

            # Validate again after fix
            try:
                sqlglot.parse_one(refined_sql, read="tsql")
                self.log_info(f"{prefix} Post-Fix Syntax: VALID ✅")
            except Exception as e:
                self.log_info(f"{prefix} Post-Fix Syntax: INVALID ❌ - {e}")

        self.log_info(f"{prefix} Refinement Completed.")
        self.log_info(f"{prefix} FINAL OUTPUT:\n{refined_sql}")

        return {
            "success": True,
            "refined_sql": refined_sql,
            "iterations": iteration,
            "feedback": feedback
        }
