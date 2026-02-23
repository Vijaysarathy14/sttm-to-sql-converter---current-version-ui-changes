
"""Orchestrator Agent for coordinating the STTM to SQL conversion workflow."""
import json
import re
import pandas as pd
from typing import Dict, List, Any, Optional
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import StateGraph
from langgraph.graph.message import add_messages

import sys

import os
sys.path.append(os.path.join(os.path.dirname(__file__), '../..'))
from src.agents.consolidate_sql_sheets import ConsolidatedSheetAgent
from src.agents.sttm_agent_v1 import STTMGeneratingAgentFull
from src.core.base_agent import BaseAgent
from src.core.models import STTMMapping, STTMDefinition, MappingType, SQLSnippet, ConsolidatedSQL
# Import will be done dynamically to avoid circular imports
class OrchestratorState:
    """State for the orchestrator workflow."""
    def __init__(self):
        self.sttm_definition: Optional[STTMDefinition] = None
        self.current_mapping_index: int = 0
        self.sql_snippets: List[SQLSnippet] = []
        self.consolidated_sql: Optional[ConsolidatedSQL] = None
        self.errors: List[str] = []
        self.status: str = "initialized"
class OrchestratorAgent(BaseAgent):
    """
    Orchestrator Agent manages the end-to-end STTM to SQL conversion workflow.
    Delegates tasks to specialist agents and consolidates results.
    """
    def __init__(self):
        super().__init__(
            agent_id="orchestrator",
            description="Manages STTM to SQL conversion workflow, delegating tasks and consolidating results"
        )

        # Initialize specialist agents (import here to avoid circular imports)
        from src.agents.direct_mapper_agent import DirectMapperAgent
        from src.agents.formula_agent import FormulaAgent
        from src.agents.no_update import NoUpdateAgent
        from src.agents.constant_agent import ConstantAgent
        from src.agents.abap_transpiler_agent import ABAPTranspilerAgent
        from src.agents.sql_consolidator_agent_v2 import SQLConsolidatorAgentV2
        from src.agents.sttm_agent_v1 import STTMGeneratingAgentFull
        # from src.agents.consolidate_sql_sheets import ConsolidatedSheetAgen
        self.direct_mapper = DirectMapperAgent()
        self.no_update_agent = NoUpdateAgent()
        self.constant_agent = ConstantAgent()
        self.formula_agent = FormulaAgent()
        self.abap_transpiler = ABAPTranspilerAgent()
        self.sql_consolidator = SQLConsolidatorAgentV2()
        self.sttm_agent = STTMGeneratingAgentFull(initial_mapping_path=None)
                # Create the workflow graph
        self.workflow = self._create_workflow()
    def _create_workflow(self) -> StateGraph:
        """Create the LangGraph workflow for orchestration."""
        def parse_sttm_node(state: Dict[str, Any]) -> Dict[str, Any]:
            """Parse the STTM CSV file."""
            try:
                sttm_path = state.get("sttm_path")
                self.log_info(f"STTM PATH INSIDE PARSE NODE: {sttm_path}")
                sttm_definition = self._parse_sttm_file(sttm_path)
                print(sttm_definition,"sttm definition in parse node")
                state["sttm_definition"] = sttm_definition
                state["status"] = "sttm_parsed"
                self.log_info(f"Parsed STTM with {len(sttm_definition.mappings)} mappings")
                return state
            except Exception as e:
                state["errors"] = state.get("errors", []) + [str(e)]
                state["status"] = "error"
                return state
            
        def process_start_routine_node(state: Dict[str, Any],
                               abap_transpiler,
                               invoke_llm,
                               log_info=print,
                               max_iterations: int = 10) -> Dict[str, Any]:
            """
            Process SAP BW Start Routine -> SQL -> Validate/Refine iteratively.
            Tracks per-iteration accuracy/improvement.
            """
            import json
            import re
            import sqlglot
            def clean_output(text: str) -> str:
                text = text.strip()
                return re.sub(r"```(?:sql|json)?", "", text).replace("```", "").strip()
            state["validation_history"] = []
            try:
                sttm_def = state["sttm_definition"]
                start_routine = sttm_def.start_routine
                if not start_routine:
                    log_info("ℹ️ No Start Routine found")
                    state["start_sql"] = None
                    return state
                log_info("🚀 Processing Start Routine via ABAP transpiler")
                # Step 1: Generate initial SQL
                result = abap_transpiler.process({
                    "abap_routine": start_routine,
                    "routine_type": "START",
                    "source_tables": sttm_def.source_tables
                })
                if not result.get("success"):
                    raise ValueError(result.get("error"))
                refined_sql = state["start_sql"] = result["start_routine_sql"]
                log_info(f"📝 Initial Start SQL:\n{refined_sql}")
                iteration = 0
                prefix = "[start_routine_validator]"
                while iteration < max_iterations:
                    iteration += 1
                    log_info(f"{prefix} Iteration {iteration}/{max_iterations}")
                    # Syntax check
                    try:
                        sqlglot.parse_one(refined_sql, read="tsql")
                        syntax_ok = True
                        log_info(f"{prefix} Syntax VALID ✅")
                    except Exception as e:
                        syntax_ok = False
                        log_info(f"{prefix} Syntax INVALID ❌ - {e}")
                    # LLM feedback
                    system_prompt_feedback = f"""
        You are a Senior SAP BW / Databricks SQL validator.
        Validate this Spark SQL generated from a Start Routine.
        Rules:
        1. Preserve ABAP Start Routine logic (filters, joins, fallback, SELECT SINGLE).
        2. Must be executable in Databricks/Spark SQL.
        3. No cartesian joins unless ABAP requires it.
        4. Fallbacks must use COALESCE exactly.
        5. Column names must match ABAP, spaces → ''.
        6. No procedural constructs or loops.
        Return JSON ONLY:
        - If SQL is fine: {{"status": "LGTM", "accuracy": 100}}
        - If SQL needs fix: {{"status": "FIX", "fix_plan": "<list of required changes>", "accuracy": <number 0-99>}}
        """
                    user_message_feedback = f"SQL to validate:\n{refined_sql}"
                    messages_feedback = [
                        SystemMessage(content=system_prompt_feedback),
                        HumanMessage(content=user_message_feedback)
                    ]
                    feedback_json = clean_output(invoke_llm(messages_feedback))
                    try:
                        feedback = json.loads(feedback_json)
                    except Exception:
                        feedback = {"status": "FIX", "fix_plan": "Could not parse LLM response", "accuracy": 0}
                    # Track iteration accuracy
                    iteration_accuracy = feedback.get("accuracy", 0)
                    state["validation_history"].append({
                        "iteration": iteration,
                        "accuracy": iteration_accuracy,
                        "status": feedback.get("status"),
                        "fix_plan": feedback.get("fix_plan", "")
                    })
                    log_info(f"{prefix} Iteration {iteration} Accuracy: {iteration_accuracy}%")
                    if feedback.get("status") == "LGTM":
                        log_info(f"{prefix} SQL validated successfully 🎉")
                        break
                    # Apply fix via LLM
                    system_prompt_fix = f"""
        You are a SQL rewriting assistant.
        Apply the FIX PLAN to the provided SQL.
        Rules:
        - Do not invent tables, columns, joins.
        - Preserve logic and joins exactly.
        - Keep ABAP fallback, joins, SELECT SINGLE semantics.
        - Only apply changes from FIX PLAN.
        Return ONLY the corrected SQL.
        """
                    messages_fix = [
                        SystemMessage(content=system_prompt_fix),
                        HumanMessage(content=f"Original SQL:\n{refined_sql}\n\nFIX PLAN:\n{feedback.get('fix_plan', '')}")
                    ]
                    corrected_sql = clean_output(invoke_llm(messages_fix))
                    refined_sql = state["start_sql"] = corrected_sql
                log_info(f"{prefix} Final SQL:\n{refined_sql}")
                return state
            except Exception as e:
                state["errors"] = state.get("errors", []) + [f"Start routine failed: {str(e)}"]
                state["status"] = "error"
                return state

        def process_mappings_node(state: Dict[str, Any]) -> Dict[str, Any]:
            """Process all mappings through specialist agents."""
            try:
                sttm_definition = state["sttm_definition"]
                sql_snippets = []
                for i, mapping in enumerate(sttm_definition.mappings):
                    self.log_info(f"Processing mapping {i+1}/{len(sttm_definition.mappings)}: {mapping.target_column}")
                    snippet = self._process_single_mapping(mapping)
                    if snippet:
                        sql_snippets.append(snippet)
                    else:
                        state["errors"] = state.get("errors", []) + [f"Failed to process mapping for {mapping.target_column}"]
                state["sql_snippets"] = sql_snippets
                state["status"] = "mappings_processed"
                self.log_info(f"Successfully processed {len(sql_snippets)} mappings")
                # self.log_info("SQL SNIPPET:", sql_snippets)
                return state
            except Exception as e:
                state["errors"] = state.get("errors", []) + [str(e)]
                state["status"] = "error"
                return state
        def consolidate_sql_node(state: Dict[str, Any]) -> Dict[str, Any]:
            """Consolidate all SQL snippets into final script."""
            try:
                start_sql = state.get("start_sql")
                sttm_definition = state.get("sttm_definition")
                sql_snippets = state.get("sql_snippets", [])
                # Handle case where no mappings were found
                if not sttm_definition:
                    state["errors"] = state.get("errors", []) + ["No STTM definition found"]
                    state["status"] = "error"
                    state["consolidated_sql"] = "-- No SQL generated: STTM file could not be parsed or contained no valid mappings"
                    return state
                
                if not sql_snippets:
                    self.log_info("No SQL snippets found - generating empty SQL template")
                    state["consolidated_sql"] = f"-- No mappings found in STTM file\n-- Expected columns: Source, Field, Rule\nSELECT 'No data available' AS result;"
                    state["status"] = "completed"
                    return state
                consolidation_input = {
                    "start_sql": start_sql,
                    "sql_snippets": [
                        {
                            "column_name": snippet.column_name,
                            "sql_expression": snippet.sql_expression,
                            "dependencies": snippet.dependencies,
                            "mapping_type": snippet.mapping_type.value,
                            "source_table": snippet.source_table,
                            "target table": snippet.target_table,
                            "abap_routine": snippet.abap_routine
                        }
                        for snippet in sql_snippets
                    ],
                    "source_tables": sttm_definition.source_tables,
                    "target_table": sttm_definition.target_table
                }
                result = self.sql_consolidator.process(consolidation_input)
                state["consolidated_sql"] = result["consolidated_sql"]
                state["column_transformations"] = result["column_transformations"]
                state["status"] = "completed"
                self.log_info("SQL consolidation completed successfully")
                return state
            except Exception as e:
                error_msg = f"SQL consolidation failed: {str(e)}"
                state["errors"] = state.get("errors", []) + [error_msg]
                state["status"] = "error"
                # Always provide a consolidated_sql even on error to prevent KeyError
                state["consolidated_sql"] = f"-- Error occurred during SQL generation\n-- Error: {error_msg}\nSELECT 'Error: {error_msg}' AS error_message;"
                return state
        def generate_sttm_node(state: Dict[str, Any]) -> Dict[str, Any]:
            try:
                sql_script = state.get("consolidated_sql")
                if not sql_script:
                    state["errors"] = state.get("errors", []) + ["No consolidated SQL to generate STTM"]
                    state["status"] = "error"
                    return state
                sttm_path = state.get("sttm_path")
                if not sttm_path:
                    raise ValueError("STTM input path missing")
                sheet_name = state.get("sheet_name", "Sheet1").replace(".csv", "").strip()
                # ---------- READ HEADER ----------
                df_raw = pd.read_csv(sttm_path, header=None, keep_default_na=False)
                source_table = str(df_raw.iloc[1, 0]).strip().split()[0]
                target_table = str(df_raw.iloc[1, 1]).strip().split()[-1]
                # ---------- RECREATE AGENT ----------
                self.sttm_agent = STTMGeneratingAgentFull(
                    initial_mapping_path=sttm_path
                )
                # ---------- GENERATE STTM ----------
                sttm_rows = self.sttm_agent.generate_from_column_transformations(
                    column_transformations=state["column_transformations"],
                    header_metadata={
                        "source_header_name": source_table,
                        "target_header_name": target_table
                    },
                    routine_context={
                        "start_routine_sql": state.get("start_sql"),
                        "end_routine_sql": state.get("end_sql")
                    }
                )
                # ---------- WRITE EXCEL ----------
                output_dir = os.path.dirname(sttm_path)
                excel_path = os.path.join(output_dir, f"{sheet_name}_sttm.xlsx")
                # execution_order = self.execution_order
                # print(execution_order,"execution order in generate sttm node")
                # agent = ConsolidatedSheetAgent(
                #     excel_path,
                #     execution_order
                # )
                # # consolidation_agent = ConsolidatedSheetAgent(excel_path)
                # final_df=agent.generate_consolidated_sheet()
                # print(final_df,"final df in generate sttm node")
                self.sttm_agent.write_excel_single(sttm_rows, excel_path)
                # ---------- 🔑 STORE OUTPUT ----------
                state["sttm_rows"] = sttm_rows
                state["excel_outputs"] = {
                    sheet_name: excel_path
                }
                state["status"] = "success"
                return state
            except Exception as e:
                self.logger.exception("❌ STTM generation failed")
                state["errors"] = state.get("errors", []) + [str(e)]
                state["status"] = "error"
                return state
        # Create the workflow graph
        workflow = StateGraph(dict)
        # Add nodes
        workflow.add_node("parse_sttm", parse_sttm_node)
        workflow.add_node("process_mappings", process_mappings_node)
        workflow.add_node("consolidate_sql", consolidate_sql_node)
        workflow.add_node("generate_sttm", generate_sttm_node)

        workflow.add_node(
    "process_start_routine",
    lambda state: process_start_routine_node(
        state,
        abap_transpiler=self.abap_transpiler,
        invoke_llm=self.invoke_llm,
        log_info=print
    )
)
        workflow.add_edge("parse_sttm", "process_start_routine")
        workflow.add_edge("process_start_routine", "process_mappings")
        workflow.add_edge("process_mappings", "consolidate_sql")
        workflow.add_edge("consolidate_sql", "generate_sttm")
        # Set entry point
        workflow.set_entry_point("parse_sttm")
        # Compile the graph
        return workflow.compile()
    def _parse_sttm_file(self, sttm_path: str, file_type: str = "csv") -> STTMDefinition:
        try:
            self.logger.info(f"📥 Parsing STTM file: {sttm_path}")
            df_raw = pd.read_csv(sttm_path, header=None)
            # ---------- START ROUTINE ----------
            start_routine_abap = None
            try:
                start_routine_abap = str(df_raw.iloc[1, 2]).strip()
                if not start_routine_abap or start_routine_abap.lower() == "nan":
                    start_routine_abap = None
            except Exception:
                start_routine_abap = None
            # ---------- SOURCE / TARGET ----------
            raw_source_table = str(df_raw.iloc[1, 0]).strip()
            raw_target_table = str(df_raw.iloc[1, 1]).strip()
            source_table = raw_source_table.split()[0]
            target_table = raw_target_table.split()[-1]
            # ---------- HEADER DETECTION ----------
            header_index = None
            for idx, val in enumerate(df_raw[0].astype(str)):
                if val.strip().lower() == "source":
                    header_index = idx
                    break
            if header_index is None:
                raise ValueError("Could not detect STTM header row")
            # ---------- FINAL DF ----------
            df = pd.read_csv(
                            sttm_path,
                            skiprows=header_index,
                            header=0,
                            keep_default_na=False
                        )
            df.rename(columns=lambda x: str(x).strip(), inplace=True)
            df = df.replace("", pd.NA)
            # ======================================================
            # 🧹 STEP 2: Remove fully empty rows
            # ======================================================
            df = df.dropna(how="all").reset_index(drop=True)
            # ======================================================
            # 🛑 STEP 3: STOP at first non-STTM row
            # Rule: Source AND Target cannot both be empty
            # ======================================================
            stop_idx = None
            for i, row in df.iterrows():
                rule_type = pd.isna(row.get("Data Type")) and pd.isna(row.get("Length")) and pd.isna(row.get("Rule Type"))
                if rule_type :
                    stop_idx = i
                    break
            if stop_idx is not None:
                df = df.iloc[:stop_idx].reset_index(drop=True)
            # ======================================================
            # 🔁 STEP 4: Handle merged cells SAFELY
            # (only inside valid STTM block)
            # ======================================================
            merged_columns = [
                "Rule Type",
                "Routine/Formula",
                "Description",
                "Data Type.1",
                "Length.1",
                "Aggregation",
                "Target",
                "InfoObject.1"
            ]
            for col in merged_columns:
                if col in df.columns:
                    df[col] = df[col].ffill()
            # ======================================================
            # 🧹 STEP 5: Final safety cleanup
            # ======================================================
            df = df.dropna(how="all").reset_index(drop=True)
            self.logger.info(f"📑 Columns after rename: {df.columns.tolist()}")
            df.rename(columns={
                "InfoObject": "source_infoobject",
                "InfoObject.1": "target_infoobject",
                "Rule Type": "rule_type",
                "Routine/Formula": "routine_formula",
            }, inplace=True)
            def normalize_rule(val):
                return str(val).strip().upper().strip("[]") if val else ""
            df["rule_type_normalized"] = df["rule_type"].apply(normalize_rule)
            mappings = []
            routine_abap_list = []
            for _, row in df.iterrows():
                rule = row.get("rule_type_normalized", "DIRECT")
                mapping_type = {
                    "DIRECT": MappingType.DIRECT,
                    "FORMULA": MappingType.FORMULA,
                    "ROUTINE": MappingType.ROUTINE,
                    "CONSTANT": MappingType.CONSTANT,
                    "NO_UPDATE": MappingType.NO_UPDATE,
                }.get(rule, MappingType.DIRECT)
                abap_routine = None
                if mapping_type == MappingType.ROUTINE:
                    abap_routine = row.get("routine_formula")
                    if abap_routine:
                        routine_abap_list.append(abap_routine)
                mapping = STTMMapping(
                    source_table=source_table,
                    target_table=target_table,
                    source_column=row.get("source_infoobject"),
                    target_column=row.get("target_infoobject"),
                    mapping_type=mapping_type,
                    formula=row.get("routine_formula") if mapping_type == MappingType.FORMULA else None,
                    abap_routine=abap_routine,
                    description=row.get("Description", "")
                )
                mappings.append(mapping)
            return STTMDefinition(
                source_tables=[source_table],
                target_table=target_table,
                mappings=mappings,
                start_routine=start_routine_abap,
                routine_abap_code="\n".join(routine_abap_list) if routine_abap_list else None
            )
        except Exception:
            self.logger.exception("❌ STTM parsing error")
            raise
#     def validate_field_routine_sql(
#     self,
#     state: Dict[str, Any],
#     invoke_llm,
#     log_info=print,
#     max_iterations: int = 10
# ) -> Dict[str, Any]:

#         import json
#         import re
#         import sqlglot

#         def clean_output(text: str) -> str:
#             text = text.strip()
#             return re.sub(r"```(?:sql|json)?", "", text).replace("```", "").strip()

#         refined_sql = state.get("field_sql")

#         if not refined_sql:
#             state["status"] = "error"
#             state["errors"] = state.get("errors", []) + ["No field_sql found"]
#             return state

#         state["validation_history"] = []
#         iteration = 0

#         while iteration < max_iterations:
#             iteration += 1
#             log_info(f"[field_validator] Iteration {iteration}/{max_iterations}")

#             # 1️⃣ Syntax Check (expression mode)
#             try:
#                 sqlglot.parse_one(f"SELECT {refined_sql}", read="tsql")
#                 syntax_score = 25
#                 syntax_ok = True
#             except Exception as e:
#                 syntax_score = 0
#                 syntax_ok = False
#                 log_info(f"[field_validator] Syntax error: {e}")

#             # 2️⃣ LLM Semantic Validation
#             system_prompt = """
#     You are a Senior SAP BW Field Routine SQL validator.

#     Validate the SQL expression generated from ABAP field routine.

#     Rules:
#     1. Must be valid Spark SQL expression.
#     2. Must preserve ABAP IF/ELSE logic → CASE WHEN.
#     3. SELECT SINGLE must be scalar subquery.
#     4. Fallback must use COALESCE.
#     5. No loops or procedural constructs.
#     6. Must only compute ONE target column.

#     Return JSON ONLY:
#     If valid:
#     {"status":"LGTM","semantic_score":75}

#     If invalid:
#     {"status":"FIX","fix_plan":"<explain required changes>","semantic_score":<0-74>}
#     """

#             messages = [
#                 SystemMessage(content=system_prompt),
#                 HumanMessage(content=f"Expression:\n{refined_sql}")
#             ]

#             response = clean_output(invoke_llm(messages))

#             try:
#                 feedback = json.loads(response)
#             except:
#                 feedback = {
#                     "status": "FIX",
#                     "fix_plan": "Invalid JSON from validator",
#                     "semantic_score": 0
#                 }

#             semantic_score = feedback.get("semantic_score", 0)

#             total_accuracy = syntax_score + semantic_score

#             state["validation_history"].append({
#                 "iteration": iteration,
#                 "syntax_score": syntax_score,
#                 "semantic_score": semantic_score,
#                 "total_accuracy": total_accuracy,
#                 "status": feedback.get("status")
#             })

#             log_info(f"[field_validator] Accuracy: {total_accuracy}%")

#             if feedback.get("status") == "LGTM":
#                 break

#             # 3️⃣ Apply Fix
#             fix_prompt = """
#     You are a SQL rewriting assistant.

#     Apply ONLY the FIX PLAN to this SQL expression.

#     Rules:
#     - Do not invent columns.
#     - Preserve ABAP logic.
#     - Return ONLY corrected SQL expression.
#     """

#             fix_messages = [
#                 SystemMessage(content=fix_prompt),
#                 HumanMessage(
#                     content=f"Original:\n{refined_sql}\n\nFIX PLAN:\n{feedback.get('fix_plan','')}"
#                 )
#             ]

#             refined_sql = clean_output(invoke_llm(fix_messages))
#             state["field_sql"] = refined_sql

#         state["field_sql"] = refined_sql
#         state["field_validation_score"] = total_accuracy
#         state["iterations"] = iteration

#         return state

    def _process_single_mapping(self, mapping: STTMMapping) -> Optional[SQLSnippet]:
        """Process a single mapping using the appropriate specialist agent."""
        try:
            if mapping.mapping_type == MappingType.DIRECT:
                input_data = {
                    "source_table": mapping.source_table,
                    "source_column": mapping.source_column,
                    "target_column": mapping.target_column
                }
                result = self.direct_mapper.process(input_data)
            elif mapping.mapping_type == MappingType.FORMULA:
                input_data = {
                    "formula": mapping.formula,
                    "target_column": mapping.target_column
                }
                result = self.formula_agent.process(input_data)
            elif mapping.mapping_type == MappingType.ROUTINE:
                input_data = {
                    "abap_routine": mapping.abap_routine,
                    "target_column": mapping.target_column,
                    "source_table": mapping.source_table
                }

                result = self.abap_transpiler.process(input_data)
                print(result, "Result from ABAP transpiler in orchestrator")

                # if result.get("success"):

                #     # ---------------------------
                #     # 🔎 Field Routine Validation
                #     # ---------------------------
                #     state = {
                #         "field_sql": result["sql_expression"]
                #     }

                #     state = self.validate_field_routine_sql(
                #         state=state,
                #         invoke_llm=self.invoke_llm,
                #         log_info=self.log_info,
                #         max_iterations=10
                #     )

                #     # Replace with validated SQL
                #     result["sql_expression"] = state["field_sql"]
                #     print(result["sql_expression"], "Validated SQL expression for field routine")
                #     # Attach validation metadata
                #     result["validation_score"] = state.get("field_validation_score")
                #     result["validation_history"] = state.get("validation_history")

            elif mapping.mapping_type == MappingType.NO_UPDATE:
                input_data = {
                    "target_column": mapping.target_column
                }
                result = self.no_update_agent.process(input_data)
            elif mapping.mapping_type == MappingType.CONSTANT:
                constant_value = self.extract_constant_value(mapping.description)
                if constant_value is None:
                    self.log_info(
                        f"⏭️ Skipping CONSTANT mapping for {mapping.target_column} "
                        f"due to invalid/placeholder description: {mapping.description}"
                    )
                    return None
                result = self.constant_agent.process({
                    "constant_value": constant_value,
                    "target_column": mapping.target_column
                })
                # print("ORCH INSIDE CONSTANT")
                # input_data = {
                #     "source_description": mapping.description,
                #     "target_column": mapping.target_column
                # }
                # result = self.constant_agent.process(input_data)
            else:
                self.log_error(f"Unknown mapping type: {mapping.mapping_type}")
                return None
            if result.get("success"):
                return SQLSnippet(
                    column_name=mapping.target_column,
                    sql_expression=result["sql_expression"],
                    dependencies=result.get("dependencies", []),
                    mapping_type=mapping.mapping_type,
                    source_table = mapping.source_table,
                    target_table = mapping.target_table,
                    abap_routine=mapping.abap_routine
                )
            else:
                self.log_error(f"Failed to process mapping: {result.get('error', 'Unknown error')}")
                return None
        except Exception as e:
            self.log_error(f"Error processing mapping for {mapping.target_column}: {str(e)}")
            return None
    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            self.log_info("🚀 Orchestrator process started")
            self.update_state("processing", "Starting STTM conversion workflow")
            sttm_path = input_data["sttm_path"]
            sttm_name = os.path.basename(sttm_path)
            sheet_name = input_data.get("sheet_name", sttm_name)
            self.log_info(f"📄 Processing STTM file: {sttm_name}")
            self.log_info(f"📂 Full STTM path: {sttm_path}")
            manual_snippets = input_data.get("manual_snippets")
        
            if manual_snippets:
                self.log_info(f"🔄 Manual snippets provided for {sheet_name}. Skipping to consolidation.")
                
                # We bypass the 'parse' and 'process' nodes by providing the state directly
                initial_state = {
                    "sttm_path": sttm_path,
                    "sheet_name": sheet_name,
                    "sql_snippets": manual_snippets, # Use the edits from the UI
                    "status": "mappings_processed",  # Force the state to skip earlier nodes
                    "errors": []
                }
                
                # Invoke the graph starting from the consolidation node
                final_state = self.workflow.invoke(initial_state)
            else:
                # Standard flow for fresh uploads
                initial_state = {
                    "sttm_path": sttm_path,
                    "sheet_name": sheet_name,
                    "sql_snippets": [],
                    "errors": [],
                    "status": "initialized"
                }
            # initial_state = {
            #     "sttm_path": sttm_path,
            #     "sheet_name": sheet_name,   # ✅ ADD THIS
            #     "sql_snippets": [],
            #     "errors": [],
            #     "status": "initialized"
            # }
            self.log_info("🧠 Invoking LangGraph workflow")
            final_state = self.workflow.invoke(initial_state)
            self.log_info(f"✅ Workflow completed with status: {final_state.get('status')}")
            # ---------- SUCCESS PATH ----------
            print(final_state,"final state in orchestrator")
            print(final_state["status"],"final state status in orchestrator")
            if final_state["status"] in ("completed", "sttm_generated","success"):
                
                # Initialize aggregation dict if missing
                if self.state.results is None:
                    self.log_info("🆕 Initializing orchestrator results container")
                    self.state.results = {}
                self.log_info(
                    f"📦 Aggregating results under key: {sttm_name}"
                )
                self.log_info(
    f"📊 Excel outputs stored: {list(final_state.get('excel_outputs', {}).keys())}"
)
                self.state.results[sttm_name] = {
                    "sql_snippets": final_state.get("sql_snippets", []),
                    "sttm_rows": final_state.get("sttm_rows", []),
                    "consolidated_sql": final_state.get("consolidated_sql"),
                    "excel_outputs": final_state.get("excel_outputs", {}),
                    "errors": final_state.get("errors", []),
                    "status": final_state.get("status"),
                    "sheet_name": sheet_name
                }
                self.log_info(
                    f"📊 Current orchestrator aggregated files: {list(self.state.results.keys())}"
                )
                self.state.status = "completed"
                self.state.current_task = None
                self.log_info("✅ Orchestrator state updated successfully")
                return {
                    "success": True,
                    "file": sttm_name,
                    "consolidated_sql": final_state.get("consolidated_sql"),
                    "sql_snippets_count": len(final_state.get("sql_snippets", [])),
                    "sttm_rows": final_state.get("sttm_rows", [])
                }
            # ---------- FAILURE PATH ----------
            else:
                error_msg = "; ".join(final_state.get("errors", []))
                self.log_error(f"❌ Workflow failed for {sttm_name}: {error_msg}")
                self.update_state("error", error_message=error_msg)
                return {
                    "success": False,
                    "file": sttm_name,
                    "error": error_msg,
                    "status": final_state["status"]
                }
        except Exception as e:
            error_msg = f"Orchestrator workflow exception: {str(e)}"
            self.log_error(error_msg)
            self.update_state("error", error_message=error_msg)
            return {"success": False, "error": error_msg}
    
    @staticmethod
    def extract_constant_value(description: str) -> Optional[str]:
        if not description:
            return None
        if ":" not in description:
            return None
        value = description.split(":", 1)[1].strip()
        # ❌ Skip placeholders like {initial}, {xyz}
        if "{" in value or "}" in value:
            return None
        return value
    
