# """SQL Consolidator Agent for merging SQL snippets into a single coherent script."""

# import sys
# import os

# sys.path.append(os.path.join(os.path.dirname(__file__), "../.."))
# import json
# from typing import Dict, List, Any, Optional
# from langchain_core.messages import HumanMessage, SystemMessage
# import sqlglot
# from sqlglot import expressions as exp

# from src.core.base_agent import BaseAgent
# from src.core.models import SQLSnippet, ConsolidatedSQL


# class SQLConsolidatorAgent(BaseAgent):
#     print("INSIDE SQL CONSOLIDATED AGENT")
#     """
#     SQL Consolidator Agent merges all individual SQL column snippets
#     into a single, coherent SQL script using SQLGlot AST manipulation.
#     """

#     def __init__(self):
#         super().__init__(
#             agent_id="sql_consolidator",
#             description="Merges SQL column snippets into a single coherent SQL script using AST manipulation",
#         )

#     def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
#         self.log_info("INSIDE PROCESS")
#         """
#         Process SQL snippets and consolidate into final script.

#         Args:
#             input_data: Dictionary containing:
#                 - sql_snippets: List of SQL snippet dictionaries
#                 - source_tables: List of source table names
#                 - target_table: Target table name (optional)

#         Returns:
#             Dictionary with consolidated SQL and metadata
#         """
#         try:
#             self.update_state("processing", "Consolidating SQL snippets")

#             sql_snippets = input_data.get("sql_snippets", [])
#             source_tables = input_data.get("source_tables", [])
#             target_table = input_data.get("target_table", "TARGET_TABLE")

#             if not sql_snippets:
#                 return {
#                     "success": False,
#                     "error": "No SQL snippets provided for consolidation",
#                 }

#             # Build consolidated SQL using SQLGlot AST
#             consolidated_result = self._build_consolidated_sql_ast(
#                 sql_snippets, source_tables, target_table
#             )

#             if not consolidated_result["success"]:
#                 # Fallback to string-based consolidation
#                 consolidated_result = self._build_consolidated_sql_string(
#                     sql_snippets, source_tables, target_table
#                 )

#             if consolidated_result["success"]:
#                 # Enhance with LLM optimization
#                 enhanced_result = self._enhance_sql_with_llm(
#                     consolidated_result["sql_script"],
#                     sql_snippets,
#                     source_tables,
#                     target_table,
#                 )

#                 final_sql = enhanced_result.get(
#                     "enhanced_sql", consolidated_result["sql_script"]
#                 )

#                 self.update_state(
#                     "completed",
#                     results={
#                         "consolidated_sql": final_sql,
#                         "snippets_count": len(sql_snippets),
#                         "source_tables": source_tables,
#                     },
#                 )

#                 return {
#                     "success": True,
#                     "consolidated_sql": final_sql,
#                     "metadata": {
#                         "snippets_processed": len(sql_snippets),
#                         "source_tables": source_tables,
#                         "target_table": target_table,
#                         "consolidation_method": consolidated_result.get(
#                             "method", "ast"
#                         ),
#                     },
#                 }
#             else:
#                 return consolidated_result

#         except Exception as e:
#             error_msg = f"Error consolidating SQL: {str(e)}"
#             self.update_state("error", error_message=error_msg)
#             return {"success": False, "error": error_msg}

#     def _build_consolidated_sql_ast(
#         self, sql_snippets: List[Dict], source_tables: List[str], target_table: str
#     ) -> Dict[str, Any]:
#         self.log_info("INSIDE BUILD CONSOLIDATED SQL AST")
#         """Build consolidated SQL using SQLGlot AST manipulation."""
#         try:
#             # Parse SQL snippets into column expressions
#             column_expressions = []
#             join_expressions = []
#             where_expressions = []
#             subquery_aliases = set()
#             join_exprs = []
#             select_exprs = []

#             for snippet in sql_snippets:
#                 sql_expr = snippet["sql_expression"]
#                 target_column_name = snippet["column_name"]

#                 # Check if this is a subquery (starts with parenthesis)
#                 # if sql_expr.strip().startswith("("):
#                 #     # Handle subquery expressions
#                 #     subquery_result = self._handle_subquery_expression(
#                 #         sql_expr, snippet["column_name"]
#                 #     )
#                 #     if subquery_result["success"]:
#                 #         if subquery_result.get("is_raw"):
#                 #             # For raw SQL, store as string for later string-based consolidation
#                 #             column_expressions.append(subquery_result["column_expr"])
#                 #         else:
#                 #             column_expressions.append(subquery_result["column_expr"])
#                 #         if subquery_result.get("join_expr"):
#                 #             join_expressions.append(subquery_result["join_expr"])
#                 #             subquery_aliases.add(subquery_result.get("alias", ""))
#                 # else:
#                 #     # Handle regular column expressions
#                 try:
#                     parsed_expr = sqlglot.parse_one(sql_expr, read="tsql")
#                     where_expressions.append(parsed_expr.find(exp.Where))
#                     column_expressions.append(parsed_expr)
#                 except:
#                     # Fallback: create alias expression
#                     column_expressions.append(
#                         exp.alias_(
#                             exp.Anonymous(
#                                 this="UNPARSED",
#                                 expressions=[exp.Literal.string(sql_expr)],
#                             ),
#                             snippet["column_name"],
#                         )
#                     )

#             # Build main SELECT statement
#             if not source_tables:
#                 source_tables = ["SOURCE_TABLE"]

#             main_table = source_tables[0]

#             # Separate AST expressions from raw SQL strings
#             ast_expressions = []
#             raw_expressions = []

#             for expr in column_expressions:
#                 if isinstance(expr, str):
#                     raw_expressions.append(expr)
#                 else:
#                     ast_expressions.append(expr)

#             # Build final SELECT statement
#             """
#             if ast_expressions:
#                 select_stmt = exp.select(*ast_expressions).from_(main_table)
#             else:
#                 # If no AST expressions, create basic select
#                 select_stmt = exp.select().from_(main_table)
#             """
#             import re

#             for i, where_exp in enumerate(where_expressions):
#                 where_match = re.search(
#                     r"WHERE\s+(\w+(?:\.\w+)?)\s+IN\s*\(.*?\)\s*(.*)",
#                     where_exp.sql(),
#                     re.IGNORECASE | re.DOTALL,
#                 )
#                 if where_match:
#                     lhs_field = where_match.group(1)
#                     additional_conditions = where_match.group(2).strip()
#                 else:
#                     lhs_field = raw_expressions[0]
#                     additional_conditions = ""

#                 extra_filters = []
#                 if additional_conditions:
#                     additional_conditions = re.sub(
#                         r"^AND\s+", "", additional_conditions, flags=re.IGNORECASE
#                     )
#                     for cond in re.split(
#                         r"\s+AND\s+", additional_conditions, flags=re.IGNORECASE
#                     ):
#                         cond = cond.strip()
#                         if not cond:
#                             continue
#                         m = re.match(r"(\w+(?:\.\w+)?)\s*=\s*'([^']*)'", cond)
#                         if m:
#                             col, val = m.groups()
#                             extra_filters.append(
#                                 exp.EQ(
#                                     this=exp.column(col.split(".")[-1]),
#                                     expression=exp.Literal.string(val),
#                                 )
#                             )

#                 subquery_select = exp.select(
#                     *[exp.column(f.sql()) for f in column_expressions]
#                 ).from_(main_table)
#                 if extra_filters:
#                     subquery_select = subquery_select.where(exp.and_(*extra_filters))
#                 subquery_select = subquery_select.limit(1)
#                 join_alias = f"sub_{i+1}"
#                 subquery = exp.Subquery(this=subquery_select, alias=join_alias)

#                 main_table_col = column_expressions[0].sql().strip()
#                 join_expr = exp.Join(
#                     this=subquery,
#                     join_type="LEFT",
#                     on=exp.EQ(
#                         this=exp.column(f"{join_alias}.{lhs_field.split('.')[-1]}"),
#                         expression=exp.column(main_table_col, table=main_table),
#                     ),
#                 )

#                 select_expr = exp.alias_(
#                     exp.column(main_table_col, table=join_alias), target_column_name
#                 )
#                 join_exprs.append(join_expr)
#                 select_exprs.append(select_expr)

#             # Add JOINs for additional source tables
#             # for table in source_tables[1:]:
#             #     if table not in subquery_aliases:
#             #         # Create basic JOIN (might need enhancement based on actual relationships)
#             #         join_expr = exp.Join(
#             #             this=exp.to_table(table),
#             #             join_type="LEFT",
#             #             # Note: ON condition would need to be specified based on actual relationships
#             #         )
#             #         select_stmt = select_stmt.join(join_expr)

#             # Add subquery JOINs
#             # for join_expr in join_expressions:
#             #     select_stmt = select_stmt.join(join_expr)

#             # Generate final SQL
#             # if raw_expressions:
#             #     # If we have raw expressions, use string-based consolidation
#             #     return self._build_consolidated_sql_string(
#             #         sql_snippets, source_tables, target_table
#             #     )
#             # else:
#             #     consolidated_sql = select_stmt.sql(pretty=True)
#             #     return {
#             #         "success": True,
#             #         "sql_script": consolidated_sql,
#             #         "method": "ast",
#             #     }
#             select_stmt = exp.select(*select_exprs).from_(source_tables[0])
#             for join in join_exprs:
#                 select_stmt = select_stmt.join(join)

#             insert_stmt = exp.Insert(
#                 this=exp.to_table(target_table),
#                 expression=select_stmt,
#                 columns=[exp.column(c) for c in column_expressions],
#             )
#             return {
#                 "success": True,
#                 "sql_script": insert_stmt.sql(pretty=True),
#                 "method": "ast",
#             }

#         except Exception as e:
#             self.log_error(f"AST consolidation failed: {str(e)}")
#             return {"success": False, "error": str(e)}

#     def _handle_subquery_expression(
#         self, sql_expr: str, column_name: str
#     ) -> Dict[str, Any]:
#         """Handle subquery expressions for JOIN or column selection."""
#         try:
#             # Extract subquery and alias
#             import re

#             subquery_match = re.match(
#                 r"\((.*?)\)\s+AS\s+(\w+)", sql_expr, re.IGNORECASE | re.DOTALL
#             )

#             if subquery_match:
#                 subquery_sql, alias = subquery_match.groups()

#                 try:
#                     # Try to parse the subquery with sqlglot
#                     subquery_ast = sqlglot.parse_one(subquery_sql, read="tsql")

#                     # Create column expression referencing the subquery result
#                     column_expr = exp.alias_(
#                         exp.Subquery(this=subquery_ast), alias or column_name
#                     )

#                     return {
#                         "success": True,
#                         "column_expr": column_expr,
#                         "alias": alias or column_name,
#                     }
#                 except Exception as parse_error:
#                     # If parsing fails (e.g., due to table names with slashes), treat as raw SQL
#                     self.log_error(
#                         f"Subquery parsing failed, using raw SQL: {str(parse_error)}"
#                     )
#                     return {
#                         "success": True,
#                         "column_expr": sql_expr,  # Use raw SQL expression
#                         "alias": alias or column_name,
#                         "is_raw": True,
#                     }
#             else:
#                 # Simple subquery without explicit alias handling
#                 subquery_sql = sql_expr.strip("()")
#                 try:
#                     subquery_ast = sqlglot.parse_one(subquery_sql, read="tsql")
#                     column_expr = exp.alias_(
#                         exp.Subquery(this=subquery_ast), column_name
#                     )
#                 except Exception:
#                     # Fallback to raw SQL
#                     column_expr = f"({subquery_sql}) AS {column_name}"

#                 return {"success": True, "column_expr": column_expr}

#         except Exception as e:
#             self.log_error(f"Subquery handling failed: {str(e)}")
#             return {"success": False, "error": str(e)}

#     def _build_consolidated_sql_string(
#         self, sql_snippets: List[Dict], source_tables: List[str], target_table: str
#     ) -> Dict[str, Any]:
#         """Fallback string-based consolidation."""
#         try:
#             select_clauses = []
#             from_clauses = []
#             join_clauses = []

#             # Process each snippet
#             for snippet in sql_snippets:
#                 sql_expr = snippet["sql_expression"]

#                 # Check if this is a subquery that needs special handling
#                 if sql_expr.strip().startswith("(") and " AS " in sql_expr:
#                     select_clauses.append(sql_expr)
#                 else:
#                     select_clauses.append(sql_expr)

#             # Build FROM clause
#             if not source_tables:
#                 source_tables = ["SOURCE_TABLE"]

#             main_table = source_tables[0]
#             from_clause = f"FROM {main_table}"

#             # Add additional tables as LEFT JOINs (simplified)
#             for table in source_tables[1:]:
#                 join_clauses.append(
#                     f"LEFT JOIN {table} ON 1=1  -- JOIN condition needs to be specified"
#                 )

#             # Construct final SQL
#             select_part = "SELECT\n    " + ",\n    ".join(select_clauses)
#             from_part = from_clause
#             join_part = "\n".join(join_clauses) if join_clauses else ""

#             parts = [select_part, from_part]
#             if join_part:
#                 parts.append(join_part)

#             consolidated_sql = "\n".join(parts)

#             return {"success": True, "sql_script": consolidated_sql, "method": "string"}

#         except Exception as e:
#             self.log_error(f"String consolidation failed: {str(e)}")
#             return {"success": False, "error": str(e)}

#     def _enhance_sql_with_llm(
#         self,
#         base_sql: str,
#         sql_snippets: List[Dict],
#         source_tables: List[str],
#         target_table: str,
#     ) -> Dict[str, Any]:
#         self.log_info("INSIDE ENHANCE WITH LLM")
#         """Enhance consolidated SQL using LLM for optimization and formatting."""
#         try:
#             system_prompt = (
#                 self.get_system_prompt()
#                 + """
# Your task is to enhance and optimize a consolidated SQL script.

# Focus on:
# 1. Proper JOIN conditions (if not specified correctly)
# 2. Query optimization
# 3. Proper formatting and readability
# 4. Handling of subqueries and CTEs
# 5. Ensuring all column references are valid

# Return a JSON response with:
# {
#     "success": boolean,
#     "enhanced_sql": "optimized SQL script",
#     "improvements": ["list of improvements made"],
#     "warnings": ["list of potential issues"]
# }
# """
#             )

#             snippet_summary = []
#             for snippet in sql_snippets:
#                 snippet_summary.append(
#                     {
#                         "column": snippet["column_name"],
#                         "type": snippet.get("mapping_type", "UNKNOWN"),
#                         "dependencies": snippet.get("dependencies", []),
#                     }
#                 )

#             user_message = f"""
# Enhance this consolidated SQL script:

# Base SQL:
# ```sql
# {base_sql}
# ```

# Source Tables: {source_tables}
# Target Table: {target_table}

# Column Mappings Summary: {json.dumps(snippet_summary, indent=2)}

# Please optimize the SQL for:
# - Proper JOIN conditions based on typical SAP table relationships
# - Query performance
# - Readability and formatting
# - Handling of correlated subqueries
# """

#             messages = [
#                 SystemMessage(content=system_prompt),
#                 HumanMessage(content=user_message),
#             ]

#             response = self.invoke_llm(messages)

#             try:
#                 result = json.loads(response)
#                 return result
#             except json.JSONDecodeError:
#                 return {
#                     "enhanced_sql": base_sql,
#                     "improvements": ["LLM enhancement failed"],
#                 }

#         except Exception as e:
#             self.log_error(f"LLM enhancement failed: {str(e)}")
#             return {
#                 "enhanced_sql": base_sql,
#                 "improvements": [f"Enhancement error: {str(e)}"],
#             }

#     def create_insert_statement(
#         self, select_sql: str, target_table: str, target_columns: List[str]
#     ) -> str:
#         self.log_info("INSIDE CREATE INSERT STATEMENT")
#         """Create INSERT statement from SELECT SQL."""
#         try:
#             # Parse the SELECT statement
#             select_ast = sqlglot.parse_one(select_sql, read="tsql")

#             # Create column list for INSERT
#             column_exprs = [exp.column(col) for col in target_columns]

#             # Create INSERT statement
#             insert_stmt = exp.Insert(
#                 this=exp.to_table(target_table),
#                 expression=select_ast,
#                 columns=column_exprs,
#             )

#             return insert_stmt.sql(pretty=True)

#         except Exception as e:
#             self.log_error(f"Error creating INSERT statement: {str(e)}")
#             # Fallback to string construction
#             columns_str = ", ".join(target_columns)
#             return f"INSERT INTO {target_table} ({columns_str})\n{select_sql}"

#     def validate_consolidated_sql(self, sql_script: str) -> Dict[str, Any]:
#         """Validate the consolidated SQL script."""
#         try:
#             # Try parsing the SQL
#             sqlglot.parse_one(sql_script, read="tsql")

#             return {"is_valid": True, "issues": []}

#         except Exception as e:
#             return {"is_valid": False, "issues": [str(e)]}

#     def optimize_sql_performance(self, sql_script: str) -> Dict[str, Any]:
#         """Provide SQL performance optimization suggestions using LLM."""
#         try:
#             system_prompt = """
# You are an SQL optimization expert. Analyze the provided SQL script and suggest performance improvements.

# Focus on:
# 1. Index usage recommendations
# 2. JOIN optimization
# 3. Subquery optimization
# 4. WHERE clause efficiency
# 5. Overall query structure

# Return a JSON response with optimization suggestions.
# """

#             user_message = f"""
# Analyze this SQL script for performance optimization:

# ```sql
# {sql_script}
# ```

# Provide specific recommendations for improving performance.
# """

#             messages = [
#                 SystemMessage(content=system_prompt),
#                 HumanMessage(content=user_message),
#             ]

#             response = self.invoke_llm(messages)

#             try:
#                 return json.loads(response)
#             except json.JSONDecodeError:
#                 return {"recommendations": ["Unable to parse optimization response"]}

#         except Exception as e:
#             return {"recommendations": [f"Optimization analysis failed: {str(e)}"]}

#     def get_consolidation_summary(
#         self, input_data: Dict[str, Any], result: Dict[str, Any]
#     ) -> Dict[str, Any]:
#         """Generate a summary of the consolidation process."""
#         return {
#             "total_snippets": len(input_data.get("sql_snippets", [])),
#             "source_tables": input_data.get("source_tables", []),
#             "target_table": input_data.get("target_table", ""),
#             "consolidation_success": result.get("success", False),
#             "final_sql_length": len(result.get("consolidated_sql", "")),
#             "processing_method": result.get("metadata", {}).get(
#                 "consolidation_method", "unknown"
#             ),
#         }

"""SQL Consolidator Agent for merging SQL snippets into a single coherent script."""

import sys
import os
import json
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from enum import Enum

sys.path.append(os.path.join(os.path.dirname(__file__), "../.."))

from langchain_core.messages import HumanMessage, SystemMessage
import sqlglot
from sqlglot import expressions as exp

from src.core.base_agent import BaseAgent

# ----------------------------
# Dataclasses / Enums for SQL snippets
# ----------------------------
class MappingType(Enum):
    """Enumeration of mapping types in STTM."""
    DIRECT = "DIRECT"
    FORMULA = "FORMULA"
    ROUTINE = "ROUTINE"

@dataclass
class SQLSnippet:
    """Represents a generated SQL snippet for a column."""
    column_name: str
    sql_expression: str
    dependencies: List[str]  # List of source tables/columns used
    mapping_type: MappingType

# ----------------------------
# SQL Consolidator Agent
# ----------------------------
class SQLConsolidatorAgent(BaseAgent):
    """
    SQL Consolidator Agent merges all individual SQL column snippets
    into a single, coherent SQL script using SQLGlot AST manipulation.
    """

    def __init__(self):
        super().__init__(
            agent_id="sql_consolidator",
            description="Merges SQL column snippets into a single coherent SQL script using AST manipulation",
        )

    # ----------------------------
    # Main process
    # ----------------------------
    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            self.update_state("processing", "Consolidating SQL snippets")

            sql_snippets: List[Dict] = input_data.get("sql_snippets", [])
            source_tables: List[str] = input_data.get("source_tables", [])
            target_table: str = input_data.get("target_table", "TARGET_TABLE")

            if not sql_snippets:
                return {"success": False, "error": "No SQL snippets provided for consolidation"}

            # Build consolidated SQL using AST (new approach)
            consolidated_result = self._build_consolidated_sql_ast(
                sql_snippets, source_tables, target_table
            )

            if not consolidated_result["success"]:
                # Fallback to string-based consolidation
                consolidated_result = self._build_consolidated_sql_string(
                    sql_snippets, source_tables, target_table
                )

            if consolidated_result["success"]:
                # Enhance with LLM optimization
                enhanced_result = self._enhance_sql_with_llm(
                    consolidated_result["sql_script"], sql_snippets, source_tables, target_table
                )

                final_sql = enhanced_result.get(
                    "enhanced_sql", consolidated_result["sql_script"]
                )

                self.update_state(
                    "completed",
                    results={
                        "consolidated_sql": final_sql,
                        "snippets_count": len(sql_snippets),
                        "source_tables": source_tables,
                    },
                )

                return {
                    "success": True,
                    "consolidated_sql": final_sql,
                    "metadata": {
                        "snippets_processed": len(sql_snippets),
                        "source_tables": source_tables,
                        "target_table": target_table,
                        "consolidation_method": consolidated_result.get("method", "ast"),
                    },
                }
            else:
                return consolidated_result

        except Exception as e:
            error_msg = f"Error consolidating SQL: {str(e)}"
            self.update_state("error", error_message=error_msg)
            return {"success": False, "error": error_msg}

    # ----------------------------
    # New AST-based consolidation
    # ----------------------------
    def _build_consolidated_sql_ast(
        self, sql_snippets: List[Dict], source_tables: List[str], target_table: str
    ) -> Dict[str, Any]:
        """Build consolidated SQL using SQLGlot AST (dynamic approach)."""
        try:
            # ----------------------------
            # Parse snippets into SQLSnippet dataclasses
            # ----------------------------
            snippet_objs: List[SQLSnippet] = []
            for snippet in sql_snippets:
                if isinstance(snippet, SQLSnippet):
                    snippet_objs.append(snippet)
                else:
                    snippet_objs.append(SQLSnippet(
                        column_name=snippet.get("column_name"),
                        sql_expression=snippet.get("sql_expression"),
                        dependencies=snippet.get("dependencies", []),
                        mapping_type=MappingType(snippet.get("mapping_type", "DIRECT")),
                    ))

            SOURCE_TABLE = source_tables[0] if source_tables else "SOURCE_TABLE"
            LOOKUP_TABLE = "TRAN_STRUCTURE"

            # ----------------------------
            # Collect subqueries, columns, and WHERE conditions
            # ----------------------------
            subquery_expressions = []
            column_expressions = []
            where_expressions = []

            def split_and_conditions(expr: exp.Expression) -> List[exp.Expression]:
                if isinstance(expr, exp.And):
                    return split_and_conditions(expr.this) + split_and_conditions(expr.expression)
                if isinstance(expr, exp.Paren):
                    return split_and_conditions(expr.this)
                return [expr]

            for snippet in snippet_objs:
                sql_expr = snippet.sql_expression.replace(";", "")
                target_column_name = snippet.column_name
                try:
                    parsed_expr = sqlglot.parse_one(sql_expr, read="tsql")
                    # Subqueries
                    for sq in parsed_expr.find_all(exp.Subquery):
                        subquery_expressions.append(sq)
                    # Columns
                    for col in parsed_expr.find_all(exp.Column):
                        column_expressions.append(col)
                    # WHERE conditions
                    where_clause = parsed_expr.find(exp.Where)
                    if where_clause:
                        conditions = split_and_conditions(where_clause.this)
                        for cond in conditions:
                            for b in cond.find_all(exp.Binary):
                                where_expressions.append({"lhs": b.this.sql(), "rhs": b.expression.sql()})
                            for i in cond.find_all(exp.In):
                                rhs_val = [x.sql() for x in i.find_all(exp.Subquery)] if list(i.find_all(exp.Subquery)) else i.expressions
                                where_expressions.append({"lhs": i.this.sql(), "rhs": rhs_val})
                except Exception:
                    # Fallback: treat as literal column expression
                    column_expressions.append(exp.column(target_column_name))

            # ----------------------------
            # Split join conditions vs filter expressions
            # ----------------------------
            def contains_table_name(expr: exp.Expression, table_name: str) -> bool:
                if expr is None:
                    return False
                name_upper = table_name.upper()
                for t in expr.find_all(exp.Table):
                    try:
                        if name_upper == t.this.sql().upper():
                            return True
                    except Exception:
                        pass
                try:
                    if name_upper in expr.sql().upper():
                        return True
                except Exception:
                    pass
                return False

            join_conditions = []
            filter_expressions = []

            for where in where_expressions:
                lhs = where["lhs"]
                rhs = where["rhs"]
                try:
                    lhs_parsed = sqlglot.parse_one(lhs, read="tsql")
                    if isinstance(rhs, list):
                        rhs_parsed = [sqlglot.parse_one(x, read="tsql") if isinstance(x, str) else x for x in rhs]
                    else:
                        rhs_parsed = sqlglot.parse_one(rhs, read="tsql")

                    if contains_table_name(lhs_parsed, target_table) or LOOKUP_TABLE.upper() in lhs.upper():
                        join_conditions.append({"lhs": lhs_parsed, "rhs": rhs_parsed})
                    elif contains_table_name(rhs_parsed, target_table) or LOOKUP_TABLE.upper() in str(rhs).upper():
                        join_conditions.append({"lhs": rhs_parsed, "rhs": lhs_parsed})
                    else:
                        filter_expressions.append({"lhs": lhs_parsed, "rhs": rhs_parsed})
                except Exception:
                    filter_expressions.append(where)

            # ----------------------------
            # Helpers to safely wrap expressions
            # ----------------------------
            def _safe_parse(sql: str) -> exp.Expression:
                try:
                    return sqlglot.parse_one(sql, read="tsql")
                except Exception:
                    return exp.Identifier(this=sql)

            def _ensure_expr(obj) -> exp.Expression:
                if isinstance(obj, exp.Expression):
                    return obj
                try:
                    return _safe_parse(obj)
                except Exception:
                    return exp.Identifier(this=str(obj))

            # ----------------------------
            # Build SELECT AST
            # ----------------------------
            stmt = exp.Select(expressions=column_expressions)
            stmt.set("from", exp.From(expressions=[SOURCE_TABLE]))

            # Add JOINs for subqueries
            join_nodes = []
            for i, jc in enumerate(join_conditions):
                lhs_expr = _ensure_expr(jc["lhs"])
                rhs_expr = _ensure_expr(jc["rhs"])
                # pick subquery if available
                sqe = _ensure_expr(subquery_expressions[i] if i < len(subquery_expressions) else None)
                join_alias = f"tmp_tbl{i}"
                sq_columns = [x for x in sqe.find_all(exp.Column)] if sqe else []
                sq_tables = [x for x in sqe.find_all(exp.Table) if x.sql().upper() != LOOKUP_TABLE] if sqe else []
                sq_select = exp.Select(expressions=sq_columns)
                if sq_tables:
                    sq_select.set("from", exp.From(expressions=sq_tables))
                subquery_node = exp.Subquery(this=sq_select, alias=join_alias)
                join_table_node = exp.Table(this=subquery_node)
                join_node = exp.Join(this=join_table_node, on=lhs_expr, join_type="LEFT")
                join_nodes.append(join_node)

            if join_nodes:
                stmt.set("joins", join_nodes)

            # Add WHERE filters
            where_expr: Optional[exp.Expression] = None
            for f in filter_expressions:
                lhs_expr = _ensure_expr(f["lhs"])
                rhs_val = f["rhs"]
                if isinstance(rhs_val, list):
                    rhs_exprs = [_ensure_expr(x) for x in rhs_val]
                    cond_expr = exp.In(this=lhs_expr, expressions=rhs_exprs)
                else:
                    rhs_expr = _ensure_expr(rhs_val)
                    cond_expr = exp.EQ(this=lhs_expr, expression=rhs_expr)
                    where_expr = cond_expr if where_expr is None else exp.And(this=where_expr, expression=cond_expr)

            if where_expr is not None:
                stmt.set("where", exp.Where(this=where_expr))

            # Build INSERT statement wrapping the SELECT
            insert_stmt = exp.Insert(
                this=exp.to_table(target_table),
                expression=stmt,
                columns=[exp.column(col.column_name) for col in snippet_objs]
            )

            return {
                "success": True,
                "sql_script": insert_stmt.sql(pretty=True),
                "method": "ast"
            }

        except Exception as e:
            self.log_error(f"AST consolidation failed: {str(e)}")
            return {"success": False, "error": str(e)}

    # ----------------------------
    # String-based fallback
    # ----------------------------
    def _build_consolidated_sql_string(
        self, sql_snippets: List[Dict], source_tables: List[str], target_table: str
    ) -> Dict[str, Any]:
        """Fallback string-based consolidation."""
        try:
            select_clauses = []
            from_clauses = []
            join_clauses = []

            for snippet in sql_snippets:
                sql_expr = snippet["sql_expression"]
                select_clauses.append(sql_expr)

            main_table = source_tables[0] if source_tables else "SOURCE_TABLE"
            from_clause = f"FROM {main_table}"

            for table in source_tables[1:]:
                join_clauses.append(f"LEFT JOIN {table} ON 1=1 -- JOIN condition needs to be specified")

            select_part = "SELECT\n    " + ",\n    ".join(select_clauses)
            from_part = from_clause
            join_part = "\n".join(join_clauses) if join_clauses else ""

            parts = [select_part, from_part]
            if join_part:
                parts.append(join_part)

            consolidated_sql = "\n".join(parts)

            return {"success": True, "sql_script": consolidated_sql, "method": "string"}
        except Exception as e:
            self.log_error(f"String consolidation failed: {str(e)}")
            return {"success": False, "error": str(e)}

    # ----------------------------
    # LLM enhancement
    # ----------------------------
    def _enhance_sql_with_llm(
        self,
        base_sql: str,
        sql_snippets: List[Dict],
        source_tables: List[str],
        target_table: str,
    ) -> Dict[str, Any]:
        try:
            system_prompt = (
                self.get_system_prompt() +
                """
Your task is to enhance and optimize a consolidated SQL script.

Focus on:
1. Proper JOIN conditions (if not specified correctly)
2. Query optimization
3. Proper formatting and readability
4. Handling of subqueries and CTEs
5. Ensuring all column references are valid

Return a JSON response with:
{
    "success": boolean,
    "enhanced_sql": "optimized SQL script",
    "improvements": ["list of improvements made"],
    "warnings": ["list of potential issues"]
}
"""
            )

            snippet_summary = [
                {"column": s["column_name"], "type": s.get("mapping_type", "UNKNOWN"), "dependencies": s.get("dependencies", [])}
                for s in sql_snippets
            ]

            user_message = f"""
Enhance this consolidated SQL script:

Base SQL:
```sql
{base_sql}

Source Tables: {source_tables}
Target Table: {target_table}
Column Mappings Summary: {json.dumps(snippet_summary, indent=2)}
Please optimize the SQL for:
Proper JOIN conditions based on typical SAP table relationships
Query performance
Readability and formatting
Handling of correlated subqueries
"""
            messages = [
          SystemMessage(content=system_prompt),
          HumanMessage(content=user_message),
      ]

            response = self.invoke_llm(messages)

            try:
                return json.loads(response)
            except json.JSONDecodeError:
                return {"enhanced_sql": base_sql, "improvements": ["LLM enhancement failed"]}

        except Exception as e:
            self.log_error(f"LLM enhancement failed: {str(e)}")
            return {"enhanced_sql": base_sql, "improvements": [f"Enhancement error: {str(e)}"]}

    def create_insert_statement(
            self, select_sql: str, target_table: str, target_columns: List[str]
        ) -> str:
            """Create INSERT statement from SELECT SQL."""
            try:
                # Parse the SELECT statement
                select_ast = sqlglot.parse_one(select_sql, read="tsql")

                # Create column list for INSERT
                column_exprs = [exp.column(col) for col in target_columns]

                # Create INSERT statement
                insert_stmt = exp.Insert(
                    this=exp.to_table(target_table),
                    expression=select_ast,
                    columns=column_exprs,
                )

                return insert_stmt.sql(pretty=True)

            except Exception as e:
                self.log_error(f"Error creating INSERT statement: {str(e)}")
                # Fallback to string construction
                columns_str = ", ".join(target_columns)
                return f"INSERT INTO {target_table} ({columns_str})\n{select_sql}"

    def validate_consolidated_sql(self, sql_script: str) -> Dict[str, Any]:
        """Validate the consolidated SQL script."""
        try:
            # Try parsing the SQL
            sqlglot.parse_one(sql_script, read="tsql")

            return {"is_valid": True, "issues": []}

        except Exception as e:
            return {"is_valid": False, "issues": [str(e)]}

    def optimize_sql_performance(self, sql_script: str) -> Dict[str, Any]:
        """Provide SQL performance optimization suggestions using LLM."""
        try:
            system_prompt = """
You are an SQL optimization expert. Analyze the provided SQL script and suggest performance improvements.

Focus on:
1. Index usage recommendations
2. JOIN optimization
3. Subquery optimization
4. WHERE clause efficiency
5. Overall query structure

Return a JSON response with optimization suggestions.
"""

            user_message = f"""
Analyze this SQL script for performance optimization:

```sql
{sql_script}
```

Provide specific recommendations for improving performance.
"""

            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_message),
            ]

            response = self.invoke_llm(messages)

            try:
                return json.loads(response)
            except json.JSONDecodeError:
                return {"recommendations": ["Unable to parse optimization response"]}

        except Exception as e:
            return {"recommendations": [f"Optimization analysis failed: {str(e)}"]}

    def get_consolidation_summary(
        self, input_data: Dict[str, Any], result: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Generate a summary of the consolidation process."""
        return {
            "total_snippets": len(input_data.get("sql_snippets", [])),
            "source_tables": input_data.get("source_tables", []),
            "target_table": input_data.get("target_table", ""),
            "consolidation_success": result.get("success", False),
            "final_sql_length": len(result.get("consolidated_sql", "")),
            "processing_method": result.get("metadata", {}).get(
                "consolidation_method", "unknown"
            ),
        }

