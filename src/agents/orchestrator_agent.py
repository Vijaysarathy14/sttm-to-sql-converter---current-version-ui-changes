"""Orchestrator Agent for coordinating the STTM to SQL conversion workflow."""

import json
import pandas as pd
from typing import Dict, List, Any, Optional
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import StateGraph
from langgraph.graph.message import add_messages

import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), '../..'))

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
                state["sttm_definition"] = sttm_definition
                state["status"] = "sttm_parsed"
                self.log_info(f"Parsed STTM with {len(sttm_definition.mappings)} mappings")
                return state
            except Exception as e:
                state["errors"] = state.get("errors", []) + [str(e)]
                state["status"] = "error"
                return state
            
        def process_start_routine_node(state: Dict[str, Any]) -> Dict[str, Any]:
            try:
                print("PROCESS START ROUTINE NODE STATE:", state["sttm_definition"])
                sttm_def = state["sttm_definition"]
                start_routine = sttm_def.start_routine

                if not start_routine:
                    self.log_info("ℹ️ No Start Routine found")
                    state["start_sql"] = None
                    return state

                self.log_info("🚀 Processing Start Routine via ABAP transpiler")

                result = self.abap_transpiler.process({
                    "abap_routine": start_routine,
                    "routine_type": "START",
                    "source_tables": sttm_def.source_tables
                })
                print("START ROUTINE RESULT:", result)
                if not result.get("success"):
                    print("ERROR IN START ROUTINE RESULT:", result)
                    raise ValueError(result.get("error"))

                state["start_sql"] = result["start_routine_sql"]
                print("START SQL GENERATED:", state["start_sql"])
                self.log_info("✅ Start Routine converted successfully")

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
                            "target table": snippet.target_table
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
            """Generate STTM rows from consolidated SQL and write Excel output."""
            try:
                sql_script = state.get("consolidated_sql")
                if not sql_script:
                    state["errors"] = state.get("errors", []) + ["No consolidated SQL to generate STTM"]
                    state["status"] = "error"
                    return state
                sttm_path = state.get("sttm_path")
                if not sttm_path:
                    raise ValueError("STTM input path missing")

                # ✅ STORE ORIGINAL STTM PATH
                state["initial_sttm_path"] = sttm_path
                
                # Generate STTM rows
                df_raw = pd.read_csv(sttm_path, header=None, keep_default_na=False)
                raw_source_table = str(df_raw.iloc[1, 0]).strip()
                raw_target_table = str(df_raw.iloc[1, 1]).strip()

                source_table = raw_source_table.split()[0]
                target_table = raw_target_table.split()[-1]
                sttm_path = state.get("sttm_path")

                # 🔥 Recreate STTM agent WITH input STTM as mapping source
                self.sttm_agent = STTMGeneratingAgentFull(
                    initial_mapping_path=sttm_path
                )
                routine_context = {
                    "start_routine_sql": state.get("start_sql"),
                    # future-proof
                    "end_routine_sql": state.get("end_sql") if "end_sql" in state else None
                }

                sttm_rows = self.sttm_agent.generate_from_column_transformations(
                    column_transformations=state["column_transformations"],
                    header_metadata={
                        "source_header_name": source_table,
                        "target_header_name": target_table
                    },
                    routine_context=routine_context
                )

            #     sttm_rows = self.sttm_agent.generate_from_column_transformations(
            #     column_transformations=state["column_transformations"],
            #     header_metadata={
            #         "source_header_name": source_table,
            #         "target_header_name": target_table
            #     }
            # )
                print("GENERATED STTM ROWS:", sttm_rows)
                state["sttm_rows"] = sttm_rows

                # ✅ per-sheet Excel output
                sheet_name = state.get("sheet_name", "default")

                output_dir = "/tmp/sttm_sql_conversion/archive"
                os.makedirs(output_dir, exist_ok=True)

                output_path = os.path.join(
                    output_dir,
                    f"{sheet_name}_sttm.xlsx"
                )

                self.sttm_agent.write_excel_single(sttm_rows, output_path)

                state.setdefault("excel_outputs", {})
                state["excel_outputs"][sheet_name] = output_path

                state["status"] = "sttm_generated"
                self.log_info(f"STTM generation completed and Excel saved: {output_path}")

                return state

            except Exception as e:
                state["errors"] = state.get("errors", []) + [f"STTM generation failed: {str(e)}"]
                state["status"] = "error"
                return state

        # Create the workflow graph
        workflow = StateGraph(dict)

        # Add nodes
        workflow.add_node("parse_sttm", parse_sttm_node)
        workflow.add_node("process_mappings", process_mappings_node)
        workflow.add_node("consolidate_sql", consolidate_sql_node)
        workflow.add_node("generate_sttm", generate_sttm_node)


        workflow.add_node("process_start_routine", process_start_routine_node)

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

            # ---------- RAW READ ----------
            df_raw = pd.read_csv(sttm_path, header=None)
            start_routine_abap = None

            # Assuming:
            # Row 0 → headers
            # Row 1 → values
            try:
                start_routine_abap = str(df_raw.iloc[1, 2]).strip()  # column index of Start Routine
                if start_routine_abap and start_routine_abap.lower() != "nan":
                    self.logger.info("🧩 Start Routine detected")
                else:
                    start_routine_abap = None
            except Exception:
                start_routine_abap = None
            self.logger.info(f"📄 Raw DF shape: {df_raw.shape}")
            self.logger.info(f"📄 Raw DF preview:\n{df_raw.head(10)}")

            # ---------- SOURCE / TARGET ----------
            raw_source_table = str(df_raw.iloc[1, 0]).strip()
            raw_target_table = str(df_raw.iloc[1, 1]).strip()

            self.logger.info(f"🔹 Raw source table cell: {raw_source_table}")
            self.logger.info(f"🔹 Raw target table cell: {raw_target_table}")

            source_table = raw_source_table.split()[0]
            target_table = raw_target_table.split()[-1]

            self.logger.info(f"✅ Parsed source_table: {source_table}")
            self.logger.info(f"✅ Parsed target_table: {target_table}")

                        # ---------- HEADER DETECTION (SAFE) ----------
            header_index = None
            for idx, val in enumerate(df_raw[0].astype(str)):
                if val.strip().lower() == "source":
                    header_index = idx
                    break

            if header_index is None:
                raise ValueError("❌ Could not detect STTM header row (Source not found)")

            self.logger.info(f"🧭 Detected header index: {header_index}")

            # ---------- FINAL DF ----------
            df = pd.read_csv(
                sttm_path,
                skiprows=header_index,
                header=0,
                keep_default_na=False
            )

            df.rename(columns=lambda x: str(x).strip(), inplace=True)

            # Remove empty rows if any
            df = df.dropna(how="all").reset_index(drop=True)
            # 🔁 FIX: Handle merged cells (Excel behavior)
            
            # merged_columns = [
            #     "Rule Type",
            #     "Routine/Formula",
            #     "Description",
            #     "InfoObject",
            #     "InfoObject.1"
            # ]

            # for col in merged_columns:
            #     if col in df.columns:
            #         df[col] = df[col].replace("", pd.NA).ffill()

            self.logger.info(f"📑 Columns after rename: {df.columns.tolist()}")
            self.logger.info(f"📑 Data preview:\n{df.head(5)}")

            # self.logger.info(f"📑 Columns after rename: {df.columns.tolist()}")
            # self.logger.info(f"📑 Data preview:\n{df.head(10)}")

            df.rename(columns={
                "InfoObject": "source_infoobject",        # LEFT of Rule Type
                "InfoObject.1": "target_infoobject",      # RIGHT of Rule Type
                "Rule Type": "rule_type",
                "Routine/Formula": "routine_formula",
            }, inplace=True)
            def _normalize_rule_type(val):
                if val is None:
                    return ""
                return (
                    str(val)
                    .strip()
                    .upper()
                    .lstrip("[")
                    .rstrip("]")
                )

            df["rule_type_normalized"] = df["rule_type"].apply(_normalize_rule_type)
            df = df[
                (df["source_infoobject"].notna()) |
                (df["rule_type_normalized"] == "NO_UPDATE")
            ]

            self.logger.info(f"📑 Rows after filtering null source_column: {len(df)}")

            # ---------- MAPPINGS ----------
            mappings = []

            for i, row in df.iterrows():
                self.logger.info(f"➡️ Processing row {i}: {row.to_dict()}")

                rule = row.get("rule_type_normalized", "DIRECT") or "DIRECT"
                self.log_info(f"ruless:{rule}")

                mapping_type = {
                    "DIRECT": MappingType.DIRECT,
                    "FORMULA": MappingType.FORMULA,
                    "ROUTINE": MappingType.ROUTINE,
                    'NO_UPDATE':MappingType.NO_UPDATE,
                    "CONSTANT":MappingType.CONSTANT
                }.get(rule, MappingType.DIRECT)

                self.logger.info(
                    f"🔧 Rule: {rule} → MappingType: {mapping_type}"
                )
                description = row.get("Description", "")
                source_column = row.get("source_infoobject")

                # CONSTANT FIX
                if mapping_type == MappingType.CONSTANT:
                    #source_column = description   # "Constant: Z1"
                    constant_value = self.extract_constant_value(description)

                    if constant_value is None:
                        self.logger.info(
                            f"Skipping CONSTANT row due to placeholder or invalid value: {description}"
                        )
                        continue

                    source_column = constant_value
                mapping = STTMMapping(
                    source_table=source_table,
                    target_table=target_table,

                    # ✅ use the corrected source_column
                    source_column=source_column,
                    target_column=row.get("target_infoobject"),

                    mapping_type=mapping_type,

                    formula=row.get("routine_formula") if mapping_type == MappingType.FORMULA else None,
                    abap_routine=row.get("routine_formula") if mapping_type == MappingType.ROUTINE else None,

                    description=description
                )
        
                self.logger.info(f"✅ Created mapping: {mapping}")
                mappings.append(mapping)

            self.logger.info(f"🎯 Total mappings created: {len(mappings)}")

            return STTMDefinition(
                source_tables=[source_table],
                target_table=target_table,
                mappings=mappings,
                start_routine=start_routine_abap   # ✅ ADD THIS FIELD
            )

        except Exception as e:
            self.logger.exception("❌ STTM parsing error")
            raise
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
                self.log_info(f"MAPPING ROUTINE: {mapping}")
                result = self.abap_transpiler.process(input_data)
                self.log_error(f"abap result: {result}")
            elif mapping.mapping_type == MappingType.NO_UPDATE:
                self.log_info(f"MAPPING No_updates: {mapping}")
                input_data = {
                    "target_column": mapping.target_column
                }
                result = self.no_update_agent.process(input_data)
            elif mapping.mapping_type == MappingType.CONSTANT:
                print("ORCH INSIDE CONSTANT")
                input_data = {
                    "source_description": mapping.description,
                    "target_column": mapping.target_column
                }
                result = self.constant_agent.process(input_data)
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
                    target_table = mapping.target_table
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
            self.log_info(f"🔢 SQL snippets generated: {len(final_state.get('sql_snippets', []))}")
            self.log_info(f"🧾 STTM rows extracted: {len(final_state.get('sttm_rows', []))}")

            # ---------- SUCCESS PATH ----------
            if final_state["status"] in ("completed", "sttm_generated"):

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

    