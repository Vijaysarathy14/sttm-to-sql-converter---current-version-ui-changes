"""ABAP Transpiler Agent for converting ABAP routines into SQL subqueries."""

import sys
import os

sys.path.append(os.path.join(os.path.dirname(__file__), "../.."))
import json
import re
import os
import sys
import tempfile
import yaml
from typing import Dict, List, Any, Optional, Tuple
from langchain_core.messages import HumanMessage, SystemMessage
import sqlglot
from sqlglot import expressions as exp, logger

from src.core.base_agent import BaseAgent
from pathlib import Path
from src.utils.temp_directory_manager import get_abap_inputs_directory
from janus.refiners.refiner import ReflectionRefiner

current_dir = Path(__file__).parent.absolute()
project_root = current_dir.parent.parent
ABAP_INPUTS_FOLDER = get_abap_inputs_directory()


class ABAPTranspilerAgent(BaseAgent):
    """
    ABAP Transpiler Agent converts complex ABAP transformation logic
    into equivalent SQL subqueries or CTEs using JANUS transpilation.
    """

    def __init__(
        self, janus_path: Optional[str] = None, utility_path: Optional[str] = None
    ):
        super().__init__(
            agent_id="abap_transpiler",
            description="Converts ABAP transformation logic into SQL subqueries using Janus transpilation",
        )

        # Setup Janus paths
        self.janus_path = janus_path or os.path.join(os.getcwd(), "janus")
        self.utility_path = utility_path or os.path.join(os.getcwd(), "utility")
        self.log_info(f"UTILITY_pATH:, {self.utility_path}")

        # Add paths to sys.path if they exist
        if os.path.exists(self.janus_path):
            sys.path.insert(0, self.janus_path)
        if os.path.exists(self.utility_path):
            sys.path.insert(0, self.utility_path)

        # Initialize Janus components
        self.janus_translator = None
        # self.janus_available = False

        # Try to initialize Janus
        self.janus_available = True

    def _initialize_janus(self,prompt_template="simple_sql"):
        print(prompt_template,"prompt_template")
        """Initialize Janus translator with configuration based on reference implementation."""
        try:
            import janus.converter.translate as jconverter
           # from utility.llm import LLMFactory

            # Load configuration
            # config_path = os.path.join(os.getcwd(), "config.yaml")
            # if os.path.exists(config_path):
            #     with open(config_path) as f:
            #         config = yaml.safe_load(f.read())
            # else:
            #     config = {
            #         "llm": {
            #             "provider": "azure_openai",
            #             "model": "gpt-4o-mini",
            #             "temperature": 0,
            #         }
            #     }

            # Set environment variable for tree-sitter (based on reference implementation)
            parser_path = os.path.join(self.utility_path, "abap_parser_Linux_.so")
            if os.path.exists(parser_path):
                self.log_info("ABAP OS PATH JANUS")
                os.environ["TREE_SITTER_BUILD_DIR"] = os.path.dirname(parser_path)
            else:
                self.log_info("INSIDE ELSE PART")
                # Try alternative path from reference
                alt_parser_path = os.path.join("utility", "abap_parser_Linux_.so")
                self.log_info(f"ALT PARSER PATH:, {alt_parser_path}")
                if os.path.exists(alt_parser_path):
                    self.log_info("ELSE PART ABAP OS PATH JANUS")
                    os.environ["TREE_SITTER_BUILD_DIR"] = os.path.dirname(
                        alt_parser_path
                    )

            # Initialize LLM factory (matching reference implementation)
            # llm_factory = LLMFactory()
            # llm = llm_factory.get_llm(config["llm"])

            # Initialize Janus translator (matching reference implementation)
            self.janus_translator = jconverter.Translator(
                model="gpt-4o-mini",
                model_arguments=dict(temperature=0),
                source_language="abap",
                target_language="sql",
                target_version="4.0.0",
                splitter_type="ast-strict",
                # refiner_types = [ReflectionRefiner],
                max_tokens=2024,
                prompt_templates=prompt_template,
                context="",
                max_prompts=5,
            )
            
            self.log_info("JANUS TRANSLATOR")

        except ImportError as e:
            self.log_error(f"Failed to import Janus components: {str(e)}")
            raise
        except Exception as e:
            self.log_error(f"Failed to initialize Janus: {str(e)}")
            raise

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        
        """
        Process an ABAP routine and generate SQL subquery.

        Args:
            input_data: Dictionary containing:
                - abap_routine: ABAP code string or file path
                - target_column: Target column name

        Returns:
            Dictionary with success status, SQL expression, and dependencies
        """
        logger.info(f"Input datasssssssssssssg: {input_data}")
        # 2025-12-10 15:42:58,942 - sqlglot - INFO - Input datasssssssssssssg: {'abap_routine': 'MM_SUBCAT.abap', 'target_column': 'MM_SUBCAT', 'source_table': 'RSDS'}
        try:
            self.update_state(
                "processing",
                f"Processing ABAP routine for {input_data.get('target_column')}",
            )
            logger.info(f"Processing ABAP routine for {input_data}") #Pakka va iruku
            abap_routine = input_data.get("abap_routine") #------------------
            routine_type = input_data.get("routine_type", "FIELD")  # FIELD or START
            print("ROUTINE TYPE:", routine_type)
            if routine_type == "START":
                prompt_template = "simple_sql_start_routine"
            else:
                prompt_template = "simple_sql"

            # 🔥 Initialize Janus with correct prompt template
            if self.janus_available:
                try:
                    self._initialize_janus(prompt_template=prompt_template)
                except Exception as e:
                    self.log_error(f"Janus initialization failed: {str(e)}")
                    return {"success": False, "error": str(e)}

            target_column = input_data.get("target_column")

            if not abap_routine:
                return {
                    "success": False,
                    "error": "Missing required field: abap_routine",
                }

            # FIELD routine still needs target_column
            if routine_type != "START" and not target_column:
                return {
                    "success": False,
                    "error": "Missing required field: target_column",
                }
            self.log_info(f"ABAP routine: {abap_routine}")
            
            # Read ABAP code if it's a file path
            abap_code = self._read_abap_code(abap_routine)

            # Get source table information from input_data
            # source_table = input_data.get("source_table", "SOURCE_TABLE")
            source_table = (
                input_data.get("source_table")
                or input_data.get("source_tables", [None])[0]
                or "SOURCE_TABLE"
            )
            # Use dual conversion approach: try both Janus and LLM, compare and validate
            sql_result = self._dual_conversion_with_validation(
                abap_code, target_column, source_table
            )
            print("SQL RESULT:", sql_result)
            if sql_result["success"]:
                self.update_state("completed", results=sql_result)
                if routine_type == "START":
                    return {
                        "success": True,
                        "start_routine_sql": sql_result["sql_expression"],
                        "dependencies": sql_result["dependencies"],
                        "mapping_type": "START",
                    }
                return {
                "success": True,
                "sql_expression": sql_result["sql_expression"],
                "dependencies": sql_result["dependencies"],
                "mapping_type": "ROUTINE",
            }
            else:
                return sql_result

        except Exception as e:
            error_msg = f"Error processing ABAP routine: {str(e)}"
            self.update_state("error", error_message=error_msg)
            return {"success": False, "error": error_msg}
    def _sanitize_abap_text(self, text: str) -> str:
        """
        Remove hidden / non-breaking / invalid Unicode characters
        that break Janus ABAP parser.
        """
        if not text:
            return text

        # Replace non-breaking space with normal space
        text = text.replace("\u00A0", " ")

        # Remove BOM if present
        text = text.replace("\ufeff", "")

        # Normalize newlines
        text = text.replace("\r\n", "\n").replace("\r", "\n")

        return text

    def _read_abap_code(self, abap_routine: str) -> str:
        """
        Resolve ABAP routine reference:
        - Extract filename from STTM text (e.g. 'Routine 1.ABAP')
        - Search for the file inside ABAP_INPUTS_FOLDER
        - If file exists → return file content
        - Else → return the string itself
        """

        try:
            self.log_info(f"[ABAP] Routine reference received: {abap_routine}")

            # -----------------------------------------------------------------
            # STEP 1: Extract filename from the routine string
            # -----------------------------------------------------------------
            filename = None
            parts = abap_routine.split()

            # Pick the first token that looks like a file (contains a dot)
            for token in parts:
                if "." in token and not token.endswith("."):
                    filename = token
                    break

            if not filename:
                self.log_error(f"[ABAP] No filename detected in routine: {abap_routine}")
                return abap_routine  # treat full string as ABAP code

            # Clean filename (replace spaces)
            filename = filename.replace(" ", "_")

            self.log_info(f"[ABAP] Extracted filename candidate: {filename}")

            # -----------------------------------------------------------------
            # STEP 2: Build exact file path
            # -----------------------------------------------------------------
            exact_path = os.path.join(ABAP_INPUTS_FOLDER, filename)
            self.log_info(f"[ABAP] Checking exact file path: {exact_path}")

            # -----------------------------------------------------------------
            # STEP 3: If exact file found → read it
            # -----------------------------------------------------------------
            if os.path.exists(exact_path):
                self.log_info(f"[ABAP] File found: {exact_path}")
                with open(exact_path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                    return self._sanitize_abap_text(content)

            # -----------------------------------------------------------------
            # STEP 4: Case-insensitive search in the folder
            # -----------------------------------------------------------------
            self.log_info("[ABAP] Exact file not found. Trying case-insensitive search...")

            folder_files = os.listdir(ABAP_INPUTS_FOLDER)
            filename_lower = filename.lower()

            for f in folder_files:
                if f.lower() == filename_lower:
                    ci_path = os.path.join(ABAP_INPUTS_FOLDER, f)
                    self.log_info(f"[ABAP] Case-insensitive match found: {ci_path}")
                    with open(ci_path, "r", encoding="utf-8") as file:
                        return file.read()

            # -----------------------------------------------------------------
            # STEP 5: Last fallback – no file found
            # -----------------------------------------------------------------
            self.log_error(
                f"[ABAP] File NOT found for: {filename}. "
                f"Returning routine text as ABAP code."
            )
            return abap_routine

        except Exception as e:
            self.log_error(f"[ABAP] Unexpected error in _read_abap_code: {str(e)}")
            return abap_routine

    def _dual_conversion_with_validation(
        self, abap_code: str, target_column: str, source_table: str = "SOURCE_TABLE"
    ) -> Dict[str, Any]:
        """
        Perform dual conversion using both Janus and LLM, compare results and choose the best one.

        Args:
            abap_code: ABAP code to convert
            target_column: Target column name

        Returns:
            Best conversion result with metadata about the conversion process
        """
        conversion_results = {
            "janus_result": None,
            "llm_result": None,
            "janus_error": None,
            "llm_error": None,
            "chosen_method": None,
            "comparison_score": None,
        }

        # Attempt Janus conversion
        if self.janus_available:
            try:
                self.log_info(f"Attempting Janus conversion for {target_column}")
                janus_result = self._transpile_with_janus(
                    abap_code, target_column, source_table
                )
                conversion_results["janus_result"] = janus_result
                if janus_result.get("success"):
                    self.log_info(f"Janus conversion successful for {target_column}")
                else:
                    self.log_error(
                        f"Janus conversion failed for {target_column}: {janus_result.get('error')}"
                    )
            except Exception as e:
                error_msg = f"Janus conversion exception for {target_column}: {str(e)}"
                self.log_error(error_msg)
                conversion_results["janus_error"] = error_msg
        else:
            self.log_info(
                f"Janus not available for {target_column}, skipping Janus conversion"
            )

        # Attempt LLM conversion
        try:
            self.log_info(f"Attempting LLM conversion for {target_column}")
            analysis_result = self._analyze_abap_code(abap_code)
            llm_result = self._convert_to_sql_subquery(
                analysis_result, target_column, source_table
            )
            conversion_results["llm_result"] = llm_result
            if llm_result.get("success"):
                self.log_info(f"LLM conversion successful for {target_column}")
            else:
                self.log_error(
                    f"LLM conversion failed for {target_column}: {llm_result.get('error')}"
                )
        except Exception as e:
            error_msg = f"LLM conversion exception for {target_column}: {str(e)}"
            self.log_error(error_msg)
            conversion_results["llm_error"] = error_msg

        # Compare and validate results
        return self._compare_and_select_best_result(conversion_results, target_column)

    def _compare_and_select_best_result(
        self, conversion_results: Dict[str, Any], target_column: str
    ) -> Dict[str, Any]:
        """
        Compare Janus and LLM conversion results and select the best one.

        Args:
            conversion_results: Dictionary containing both conversion results
            target_column: Target column name for logging

        Returns:
            Best result with selection metadata
        """
        janus_result = conversion_results.get("janus_result")
        llm_result = conversion_results.get("llm_result")
        janus_error = conversion_results.get("janus_error")
        llm_error = conversion_results.get("llm_error")

        # Check if both methods failed
        if ((not janus_result or not janus_result.get("success")) and janus_error) and (
            (not llm_result or not llm_result.get("success")) and llm_error
        ):
            error_msg = f"Both Janus and LLM conversions failed for {target_column}. Janus: {janus_error}, LLM: {llm_error}"
            self.log_error(error_msg)
            return {
                "success": False,
                "error": error_msg,
                "conversion_metadata": conversion_results,
            }

        # Use successful result if only one succeeded
        if (
            janus_result
            and janus_result.get("success")
            and (not llm_result or not llm_result.get("success"))
        ):
            self.log_info(f"Using Janus result for {target_column} (LLM failed)")
            result = janus_result.copy()
            result["conversion_metadata"] = conversion_results
            result["chosen_method"] = "janus"
            return result

        if (
            llm_result
            and llm_result.get("success")
            and (not janus_result or not janus_result.get("success"))
        ):
            self.log_info(f"Using LLM result for {target_column} (Janus failed)")
            result = llm_result.copy()
            result["conversion_metadata"] = conversion_results
            result["chosen_method"] = "llm"
            return result

        # Both succeeded - compare and choose the better one
        if (
            janus_result
            and janus_result.get("success")
            and llm_result
            and llm_result.get("success")
        ):
            return self._select_better_result(
                janus_result, llm_result, conversion_results, target_column
            )

        # Fallback - this shouldn't happen but handle gracefully
        self.log_error(f"Unexpected state in result selection for {target_column}")
        return {
            "success": False,
            "error": "Unexpected error in dual conversion",
            "conversion_metadata": conversion_results,
        }

    def _select_better_result(
        self,
        janus_result: Dict[str, Any],
        llm_result: Dict[str, Any],
        conversion_results: Dict[str, Any],
        target_column: str,
    ) -> Dict[str, Any]:
        """
        Select the better result when both Janus and LLM succeeded.

        Args:
            janus_result: Successful Janus conversion result
            llm_result: Successful LLM conversion result
            conversion_results: Full conversion metadata
            target_column: Target column name for logging

        Returns:
            Better result with selection reasoning
        """
        janus_score = self._score_conversion_result(
            janus_result, "janus", target_column
        )
        llm_score = self._score_conversion_result(llm_result, "llm", target_column)

        self.log_info(
            f"Conversion scores for {target_column} - Janus: {janus_score}, LLM: {llm_score}"
        )

        if janus_score >= llm_score:
            self.log_info(
                f"Selected Janus result for {target_column} (score: {janus_score} vs {llm_score})"
            )
            chosen_result = janus_result.copy()
            chosen_method = "janus"
        else:
            self.log_info(
                f"Selected LLM result for {target_column} (score: {llm_score} vs {janus_score})"
            )
            chosen_result = llm_result.copy()
            chosen_method = "llm"

        # Add metadata
        chosen_result["conversion_metadata"] = conversion_results
        chosen_result["chosen_method"] = chosen_method
        chosen_result["janus_score"] = janus_score
        chosen_result["llm_score"] = llm_score

        return chosen_result

    def _score_conversion_result(
        self, result: Dict[str, Any], method: str, target_column: str
    ) -> float:
        """
        Score a conversion result based on various quality metrics.

        Args:
            result: Conversion result to score
            method: Conversion method ("janus" or "llm")
            target_column: Target column name

        Returns:
            Quality score (higher is better)
        """
        if not result.get("success"):
            return 0.0

        sql_expression = result.get("sql_expression", "")
        dependencies = result.get("dependencies", [])

        score = 0.0

        # Base score for successful conversion
        score += 10.0

        # SQL complexity and sophistication scoring
        if "CASE" in sql_expression.upper():
            score += 5.0  # Complex logic
        if "EXISTS" in sql_expression.upper():
            score += 3.0  # Subquery existence checks
        if "SELECT" in sql_expression.upper():
            score += 2.0  # Proper SELECT structure
        if "FROM" in sql_expression.upper():
            score += 2.0  # Proper FROM clause
        if "WHERE" in sql_expression.upper():
            score += 2.0  # Filtering logic

        # Table reference scoring
        if "BIC_" in sql_expression:
            score += 3.0  # Proper table naming
        if "/" in sql_expression:
            score -= 2.0  # Unresolved table paths

        # Dependencies scoring
        if dependencies:
            score += len(dependencies) * 0.5  # More dependencies = more sophisticated

        # Method-specific bonuses
        if method == "janus":
            score += 2.0  # Slight preference for Janus when equal

        # Target column specific scoring
        if target_column == "BWM5CAT" and "CASE" in sql_expression.upper():
            score += 5.0  # BWM5CAT should use CASE logic

        # Penalty for generic/simple results
        if (
            "Generic conversion" in sql_expression
            or "CONVERTED_VALUE" in sql_expression
        ):
            score -= 5.0

        # Validate SQL syntax attempt
        try:
            validation_result = self._validate_subquery(sql_expression)
            if validation_result.get("is_valid"):
                score += 3.0
        except:
            score -= 1.0  # Minor penalty for validation issues

        self.log_info(f"Scored {method} result for {target_column}: {score}")
        return score

    def _transpile_with_janus(
        self, abap_code: str, target_column: str, source_table: str = "SOURCE_TABLE"
    ) -> Dict[str, Any]:
        """Transpile ABAP code to SQL using Janus library."""
        try:
            if not self.janus_translator:
                return {"success": False, "error": "Janus translator not initialized"}

            # Create temporary directory for Janus processing
            with tempfile.TemporaryDirectory() as temp_dir:
                # Write ABAP code to temporary file
                abap_file = os.path.join(temp_dir, f"{target_column}.abap")
                clean_abap = self._sanitize_abap_text(abap_code)

                with open(abap_file, "w", encoding="utf-8") as f:
                    f.write("CLASS demo1 IMPLEMENTATION.\n")
                    f.write("  METHOD demo2.\n")
                    f.write(clean_abap + "\n")
                    f.write("  ENDMETHOD.\n")
                    f.write("ENDCLASS.\n")

                # Create output directory
                output_dir = os.path.join(temp_dir, "output")
                os.makedirs(output_dir, exist_ok=True)

                # Set source table context for Janus translator
                self.janus_translator._current_source_table = source_table

                # Run Janus translation
                self.log_info(f"Running Janus translation for {target_column}")
                self.janus_translator.translate(temp_dir, output_dir, overwrite=True)

                # Extract SQL from JSON results
                sql_results = self._extract_sql_from_janus_results(output_dir)
                self.log_info(f"Janus result: {sql_results}")

                if sql_results:
                    # Get the first result
                    result_key = list(sql_results.keys())[0]
                    sql_path = sql_results[result_key]

                    with open(sql_path, "r", encoding="utf-8") as f:
                        sql_text = f.read().strip()
                    self.log_info(f"Janus generated SQL: {sql_text}")
                    # Extract dependencies and create subquery
                    dependencies = self._extract_dependencies_from_sql(sql_text)
                    final_result = self._create_subquery_expression(
                        sql_text, target_column, dependencies
                    )

                    return {
                        "success": True,
                        "sql_expression": final_result["sql_expression"],
                        "dependencies": final_result["dependencies"],
                    }
                else:
                    return {
                        "success": False,
                        "error": "No SQL results generated by Janus",
                    }

        except Exception as e:
            self.log_error(f"Janus transpilation failed: {str(e)}")
            # Fallback to LLM-based conversion
            analysis_result = self._analyze_abap_code(abap_code)
            return self._convert_to_sql_subquery(analysis_result, target_column)

    def _extract_sql_from_janus_results(self, output_directory: str) -> Dict[str, str]:
        """Extract SQL strings from Janus JSON results (based on reference implementation)."""
        result_folder = os.path.join(output_directory, "routine_sql_results")
        os.makedirs(result_folder, exist_ok=True)
        routine_map = {}

        for filename in os.listdir(output_directory):
            if not filename.endswith(".json"):
                continue

            json_path = os.path.join(output_directory, filename)
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except json.JSONDecodeError:
                self.log_error(f"Skipping invalid JSON: {filename}")
                continue

            # Extract SQL text safely (matching reference implementation)
            sql_text = data.get("outputs", [""])[0] if data.get("outputs") else ""
            sql_text = re.sub(
                r"^\s*sql\s*", "", str(sql_text).strip(), flags=re.IGNORECASE
            )
            sql_text = sql_text.strip().replace("```sql", "").replace("```", "")
            self.log_info(f"Extracted SQL from {sql_text}")

            # Derive routine name from file name (matching reference implementation)
            routine_name = os.path.splitext(filename)[0]
            sql_path = os.path.join(result_folder, f"{routine_name}.txt")

            with open(sql_path, "w", encoding="utf-8") as out_f:
                out_f.write(sql_text)

            routine_map[routine_name] = sql_path
            self.log_info(f"Extracted SQL saved: {sql_path}")

        return routine_map

    def _extract_dependencies_from_sql(self, sql_text: str) -> List[str]:
        """Extract table and field dependencies from generated SQL."""
        dependencies = []

        # Extract table references using sqlglot
        try:
            parsed = sqlglot.parse_one(sql_text, read="tsql")
            for table in parsed.find_all(sqlglot.expressions.Table):
                if table.name and table.name.upper() != "TRAN_STRUCTURE":
                    dependencies.append(table.name)

            # Extract column references
            for column in parsed.find_all(sqlglot.expressions.Column):
                if column.table and column.name:
                    dep = f"{column.table}.{column.name}"
                    if "SOURCE_TABLE" in dep or "TRAN_STRUCTURE" in dep:
                        dependencies.append(
                            dep.replace("TRAN_STRUCTURE", "SOURCE_TABLE")
                        )
        except Exception as e:
            self.log_error(f"Failed to parse SQL for dependencies: {str(e)}")

        # Fallback regex-based extraction
        if not dependencies:
            pattern = r"(SOURCE_TABLE|TRAN_STRUCTURE)\.(\w+)"
            matches = re.findall(pattern, sql_text, re.IGNORECASE)
            for match in matches:
                dependencies.append(f"SOURCE_TABLE.{match[1]}")

        return list(set(dependencies))

    def _create_subquery_expression(
        self, sql_text: str, target_column: str, dependencies: List[str]
    ) -> Dict[str, Any]:
        """Create a proper subquery expression from Janus-generated SQL."""
        try:
            # Clean up the SQL text
            sql_text = sql_text.replace("```sql", "").replace("```", "").strip()

            # Replace TRAN_STRUCTURE references with SOURCE_TABLE
            sql_text = re.sub(r"\bTRAN_STRUCTURE\.", "SOURCE_TABLE.", sql_text)

            # Replace table names with slashes to use underscores for SQL compatibility
            sql_text = re.sub(r"/BIC/(\w+)", r"BIC_\1", sql_text)
            sql_text = re.sub(r"/(\w+)/(\w+)", r"\1_\2", sql_text)

            # Check if it's already a complete subquery
            if sql_text.strip().startswith("(") and sql_text.strip().endswith(")"):
                sql_expression = f"{sql_text} AS {target_column}"
            else:
                sql_expression = f"({sql_text}) AS {target_column}"

            return {"sql_expression": sql_expression, "dependencies": dependencies}

        except Exception as e:
            self.log_error(f"Failed to create subquery expression: {str(e)}")
            # Fallback to simple approach
            return {
                "sql_expression": f"(SELECT '{sql_text}') AS {target_column}",
                "dependencies": dependencies,
            }

    def _analyze_abap_code(self, abap_code: str) -> Dict[str, Any]:
        """Analyze ABAP code to extract key components using LLM."""
        try:
            system_prompt = (
                self.get_system_prompt()
                + """
Your task is to analyze ABAP code and extract key components for SQL conversion.

Focus on identifying:
1. SELECT statements and their components
2. Tables being accessed
3. WHERE conditions and field references
4. LOOP AT statements
5. Assignments to RESULT or output variables
6. Key field dependencies from source structures

Return a JSON response with:
{
    "select_statements": [{"fields": [], "from_table": "", "where_conditions": []}],
    "tables_accessed": ["table1", "table2"],
    "field_dependencies": ["field1", "field2"],
    "where_conditions": ["condition1", "condition2"],
    "result_assignment": "final assignment logic",
    "conversion_strategy": "scalar_subquery|cte|join"
}
"""
            )

            user_message = f"""
Analyze this ABAP routine code and extract components for SQL conversion:

```abap
{abap_code}
```

Identify all SELECT statements, table access patterns, field dependencies, and the logic for generating the result value.
"""

            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_message),
            ]

            response = self.invoke_llm(messages)

            try:
                # Try to extract JSON from response if it's wrapped in markdown
                import re

                json_match = re.search(
                    r"```(?:json)?\s*(\{.*?\})\s*```", response, re.DOTALL
                )
                if json_match:
                    response = json_match.group(1)

                analysis = json.loads(response)
                return analysis
            except json.JSONDecodeError as e:
                self.log_error(f"Failed to parse ABAP analysis response: {str(e)}")
                self.log_error(f"Response was: {response[:500]}...")
                return self._fallback_abap_analysis(abap_code)

        except Exception as e:
            self.log_error(f"ABAP analysis failed: {str(e)}")
            return self._fallback_abap_analysis(abap_code)

    def _fallback_abap_analysis(self, abap_code: str) -> Dict[str, Any]:
        """Fallback analysis using regex patterns."""
        try:
            analysis = {
                "select_statements": [],
                "tables_accessed": [],
                "field_dependencies": [],
                "where_conditions": [],
                "result_assignment": "",
                "conversion_strategy": "scalar_subquery",
            }

            # Extract SELECT statements
            select_pattern = (
                r"SELECT\s+(.*?)\s+FROM\s+(\w+)(?:\s+WHERE\s+([^.]*?))?(?:\s+INTO|\.)"
            )
            select_matches = re.findall(
                select_pattern, abap_code, re.IGNORECASE | re.DOTALL
            )

            for match in select_matches:
                fields_str, table, where_clause = match
                fields = [f.strip() for f in fields_str.split(",")]

                select_stmt = {
                    "fields": fields,
                    "from_table": table.strip(),
                    "where_conditions": (
                        [where_clause.strip()] if where_clause.strip() else []
                    ),
                }
                analysis["select_statements"].append(select_stmt)
                analysis["tables_accessed"].append(table.strip())

            # Extract field dependencies
            field_pattern = r"(\w+-\w+|\w+\.\w+)"
            field_matches = re.findall(field_pattern, abap_code)
            analysis["field_dependencies"] = list(set(field_matches))

            return analysis

        except Exception as e:
            self.log_error(f"Fallback analysis failed: {str(e)}")
            return {
                "select_statements": [],
                "tables_accessed": [],
                "field_dependencies": [],
                "where_conditions": [],
                "result_assignment": "",
                "conversion_strategy": "scalar_subquery",
            }

    def _convert_to_sql_subquery(
        self,
        analysis: Dict[str, Any],
        target_column: str,
        source_table: str = "SOURCE_TABLE",
    ) -> Dict[str, Any]:
        """Convert analyzed ABAP components to SQL subquery using LLM."""
        try:
            system_prompt = (
                self.get_system_prompt()
                + f"""
Your task is to convert analyzed ABAP components into a SQL scalar subquery with join to the source table.

The subquery should:
1. Be a correlated subquery that can be used in a SELECT clause
2. Reference main table columns properly (use {source_table} as the main table)
3. Include all necessary JOIN conditions
4. Handle WHERE clauses and filters correctly
5. Return a single scalar value
6. Use proper SQL syntax and LIMIT 1 for scalar results

IMPORTANT: Replace any references to SOURCE_TABLE or TRAN_STRUCTURE with {source_table}

Return a JSON response with:
{{
    "success": true,
    "sql_expression": "complete SQL subquery with alias",
    "dependencies": ["list of source table fields referenced"],
    "explanation": "brief explanation of the conversion"
}}
"""
            )

            user_message = f"""
Convert this ABAP analysis to a SQL scalar subquery:

Analysis: {json.dumps(analysis, indent=2)}
Target Column: {target_column}
Source Table: {source_table}

Create a scalar subquery that can be used as: (SELECT ... FROM ... WHERE ... LIMIT 1) AS {target_column}

The subquery should correlate with the main source table ({source_table}) through appropriate WHERE conditions.
Replace any SOURCE_TABLE or TRAN_STRUCTURE references with {source_table}.
"""

            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_message),
            ]

            response = self.invoke_llm(messages)

            try:
                # Try to extract JSON from response if it's wrapped in markdown
                json_match = re.search(
                    r"```(?:json)?\s*(\{.*?\})\s*```", response, re.DOTALL
                )
                if json_match:
                    response = json_match.group(1)

                result = json.loads(response)

                # Validate the generated SQL
                if result.get("success") and result.get("sql_expression"):
                    validation = self._validate_subquery(result["sql_expression"])
                    if not validation["is_valid"]:
                        # Try rule-based conversion as fallback
                        fallback_result = self._rule_based_conversion(
                            analysis, target_column, source_table
                        )
                        if fallback_result["success"]:
                            return fallback_result

                return result

            except json.JSONDecodeError as e:
                self.log_error(f"Failed to parse SQL conversion response: {str(e)}")
                self.log_error(f"Response was: {response[:500]}...")
                return self._rule_based_conversion(
                    analysis, target_column, source_table
                )

        except Exception as e:
            self.log_error(f"SQL conversion failed: {str(e)}")
            return self._rule_based_conversion(analysis, target_column, source_table)

    def _rule_based_conversion(
        self,
        analysis: Dict[str, Any],
        target_column: str,
        source_table: str = "SOURCE_TABLE",
    ) -> Dict[str, Any]:
        """Fallback rule-based conversion to SQL subquery."""
        try:
            if not analysis.get("select_statements"):
                return {
                    "success": False,
                    "error": "No SELECT statements found in ABAP code",
                }

            # Use the first SELECT statement as primary
            select_stmt = analysis["select_statements"][0]
            from_table = select_stmt.get("from_table", "UNKNOWN_TABLE")

            # Replace slashes in table names with underscores
            from_table = re.sub(r"/BIC/(\w+)", r"BIC_\1", from_table)
            from_table = re.sub(r"/(\w+)/(\w+)", r"\1_\2", from_table)

            fields = select_stmt.get("fields", ["*"])
            where_conditions = select_stmt.get("where_conditions", [])

            # Build subquery
            select_field = fields[0] if fields and fields[0] != "*" else "*"

            # Handle table aliases and field references
            subquery_parts = [f"SELECT {select_field}", f"FROM {from_table} AS T"]

            # Add WHERE conditions
            if where_conditions:
                where_clause = " AND ".join(where_conditions)
                # Replace ABAP field references with SQL equivalents using the proper source table
                where_clause = self._convert_abap_field_references(
                    where_clause, source_table
                )
                subquery_parts.append(f"WHERE {where_clause}")

            subquery_parts.append("LIMIT 1")
            subquery = " ".join(subquery_parts)

            # Create aliased expression
            sql_expression = f"({subquery}) AS {target_column}"

            # Extract dependencies and update them to use the correct source table
            dependencies = analysis.get("field_dependencies", [])
            updated_dependencies = []
            for dep in dependencies:
                if "SOURCE_TABLE" in dep:
                    updated_dependencies.append(
                        dep.replace("SOURCE_TABLE", source_table)
                    )
                elif "TRAN_STRUCTURE" in dep:
                    updated_dependencies.append(
                        dep.replace("TRAN_STRUCTURE", source_table)
                    )
                else:
                    updated_dependencies.append(dep)

            return {
                "success": True,
                "sql_expression": sql_expression,
                "dependencies": updated_dependencies,
                "explanation": "Rule-based conversion from ABAP SELECT statement",
            }

        except Exception as e:
            return {
                "success": False,
                "error": f"Rule-based conversion failed: {str(e)}",
            }

    def _convert_abap_field_references(
        self, where_clause: str, source_table: str = "SOURCE_TABLE"
    ) -> str:
        """Convert ABAP field references to SQL format."""
        # Convert TRAN_STRUCTURE-field to source_table.field
        where_clause = re.sub(r"(\w+)-(\w+)", rf"{source_table}.\2", where_clause)

        # Convert ABAP operators
        where_clause = where_clause.replace(" EQ ", " = ")
        where_clause = where_clause.replace(" NE ", " <> ")
        where_clause = where_clause.replace(" GT ", " > ")
        where_clause = where_clause.replace(" LT ", " < ")
        where_clause = where_clause.replace(" GE ", " >= ")
        where_clause = where_clause.replace(" LE ", " <= ")

        return where_clause

    def _validate_subquery(self, sql_expression: str) -> Dict[str, Any]:
        """Validate the generated SQL subquery."""
        try:
            # Extract subquery from parentheses
            subquery_match = re.search(
                r"\((.*?)\)\s+AS\s+\w+", sql_expression, re.IGNORECASE | re.DOTALL
            )
            if subquery_match:
                subquery = subquery_match.group(1)
                # Try parsing the subquery
                sqlglot.parse_one(subquery)

            return {"is_valid": True}

        except Exception as e:
            self.log_error(f"Subquery validation failed: {str(e)}")
            return {"is_valid": False, "error": str(e)}

    def extract_routine_subquery_from_file(
        self,
        routine_path: str,
        alias: str,
        join_alias: str,
        main_table: str = "SOURCE_TABLE",
    ) -> Tuple[str, str]:
        """
        Extract routine subquery from file (enhanced version based on reference implementation).

        Args:
            routine_path: Path to routine SQL file
            alias: Alias for the result column
            join_alias: Alias for the joined table
            main_table: Main table alias

        Returns:
            Tuple of (join_expression, select_expression)
        """
        try:
            with open(routine_path, "r", encoding="utf-8") as f:
                routine_sql = f.read()

            # Extract SELECT components (based on reference implementation)
            select_match = re.search(
                r"SELECT\s+(.*?)\s+FROM\s+([\w\.]+)", routine_sql, re.IGNORECASE
            )
            if not select_match:
                raise ValueError("Cannot detect SELECT in routine")

            fields_str, subquery_table = select_match.groups()
            fields = [f.strip() for f in fields_str.split(",")]
            fields = [
                re.sub(r"(?i)^(TOP|FIRST|DISTINCT)\s+\d*\s+", "", f) for f in fields
            ]
            fields = [f.split(".")[-1] for f in fields]

            # Clean table names (replace slashes with underscores)
            subquery_table = re.sub(r"/BIC/(\w+)", r"BIC_\1", subquery_table)
            subquery_table = re.sub(r"/(\w+)/(\w+)", r"\1_\2", subquery_table)

            # Extract WHERE conditions (based on reference implementation)
            where_match = re.search(
                r"WHERE\s+(\w+(?:\.\w+)?)\s+IN\s*\(.*?\)\s*(.*)",
                routine_sql,
                re.IGNORECASE | re.DOTALL,
            )

            if where_match:
                lhs_field = where_match.group(1)
                additional_conditions = where_match.group(2).strip()
            else:
                lhs_field = fields[0]
                additional_conditions = ""

            # Build extra filters (matching reference implementation)
            extra_filters = []
            if additional_conditions:
                additional_conditions = re.sub(
                    r"^AND\s+", "", additional_conditions, flags=re.IGNORECASE
                )
                for cond in re.split(
                    r"\s+AND\s+", additional_conditions, flags=re.IGNORECASE
                ):
                    cond = cond.strip()
                    if not cond:
                        continue
                    m = re.match(r"(\w+(?:\.\w+)?)\s*=\s*'([^']*)'", cond)
                    if m:
                        col, val = m.groups()
                        extra_filters.append(
                            exp.EQ(
                                this=exp.column(col.split(".")[-1]),
                                expression=exp.Literal.string(val),
                            )
                        )

            # Build subquery (matching reference implementation)
            subquery_select = exp.select(*[exp.column(f) for f in fields]).from_(
                subquery_table
            )
            if extra_filters:
                subquery_select = subquery_select.where(exp.and_(*extra_filters))
            subquery_select = subquery_select.limit(1)

            # Create JOIN expression (matching reference implementation)
            subquery = exp.Subquery(this=subquery_select, alias=join_alias)
            main_table_col = fields[0]
            join_expr = exp.Join(
                this=subquery,
                join_type="LEFT",
                on=exp.EQ(
                    this=exp.column(f"{join_alias}.{lhs_field.split('.')[-1]}"),
                    expression=exp.column(main_table_col, table=main_table),
                ),
            )

            # Create SELECT expression (matching reference implementation)
            select_expr = exp.alias_(exp.column(fields[0], table=join_alias), alias)

            return join_expr.sql(pretty=True), select_expr.sql(pretty=True)

        except Exception as e:
            self.log_error(f"Error extracting routine subquery: {str(e)}")
            raise

    def validate_janus_setup(self) -> Dict[str, Any]:
        """Validate Janus library setup and dependencies."""
        validation_result = {
            "janus_available": self.janus_available,
            "janus_path_exists": os.path.exists(self.janus_path),
            "utility_path_exists": os.path.exists(self.utility_path),
            "translator_initialized": self.janus_translator is not None,
            "issues": [],
        }

        if not validation_result["janus_path_exists"]:
            validation_result["issues"].append(
                f"Janus path not found: {self.janus_path}"
            )

        if not validation_result["utility_path_exists"]:
            validation_result["issues"].append(
                f"Utility path not found: {self.utility_path}"
            )

        if not self.janus_available:
            validation_result["issues"].append(
                "Janus library could not be initialized - using LLM fallback"
            )

        # Check for parser file
        parser_path = os.path.join(self.utility_path, "abap_parser_Linux_.so")
        if not os.path.exists(parser_path):
            validation_result["issues"].append(f"ABAP parser not found: {parser_path}")

        return validation_result

    def batch_process_abap_files(
        self, abap_files: List[str]
    ) -> Dict[str, Dict[str, Any]]:
        """Process multiple ABAP files using Janus in batch mode."""
        if not self.janus_available:
            # Process individually using LLM fallback
            results = {}
            for abap_file in abap_files:
                filename = os.path.basename(abap_file)
                target_column = os.path.splitext(filename)[0]

                input_data = {"abap_routine": abap_file, "target_column": target_column}

                result = self.process(input_data)
                results[target_column] = result

            return results

        try:
            results = {}

            with tempfile.TemporaryDirectory() as temp_dir:
                # Copy all ABAP files to temp directory
                for abap_file in abap_files:
                    if os.path.exists(abap_file):
                        filename = os.path.basename(abap_file)
                        temp_abap_path = os.path.join(temp_dir, filename)

                        with open(abap_file, "r", encoding="utf-8") as src:
                            with open(temp_abap_path, "w", encoding="utf-8") as dst:
                                dst.write(src.read())

                # Create output directory
                output_dir = os.path.join(temp_dir, "batch_output")
                os.makedirs(output_dir, exist_ok=True)

                # Run Janus translation on all files
                self.log_info(
                    f"Running Janus batch translation for {len(abap_files)} files"
                )
                self.janus_translator.translate(temp_dir, output_dir, overwrite=True)

                # Extract SQL results
                sql_results = self._extract_sql_from_janus_results(output_dir)
                self.log_info(f"Janus batch results: {sql_results}")

                # Process each result
                for routine_name, sql_path in sql_results.items():
                    with open(sql_path, "r", encoding="utf-8") as f:
                        sql_text = f.read().strip()

                    dependencies = self._extract_dependencies_from_sql(sql_text)
                    subquery_result = self._create_subquery_expression(
                        sql_text, routine_name, dependencies
                    )

                    results[routine_name] = {
                        "success": True,
                        "sql_expression": subquery_result["sql_expression"],
                        "dependencies": subquery_result["dependencies"],
                        "original_sql": sql_text,
                        "mapping_type": "ROUTINE",
                    }

            return results

        except Exception as e:
            self.log_error(f"Batch processing failed: {str(e)}")
            return {"error": f"Batch processing failed: {str(e)}"}

    def get_transpilation_summary(self) -> Dict[str, Any]:
        """Get a summary of the transpiler's capabilities and status."""
        return {
            "agent_id": self.agent_id,
            "janus_available": self.janus_available,
            "janus_path": self.janus_path,
            "utility_path": self.utility_path,
            "supported_methods": [
                "janus_transpilation" if self.janus_available else None,
                "llm_fallback",
                "rule_based_conversion",
                "compatibility_mode",
            ],
            "current_state": self.get_state(),
        }
