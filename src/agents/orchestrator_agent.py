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
                self.log_info("SQL SNIPPET:", sql_snippets)
                return state

            except Exception as e:
                state["errors"] = state.get("errors", []) + [str(e)]
                state["status"] = "error"
                return state

        def consolidate_sql_node(state: Dict[str, Any]) -> Dict[str, Any]:
            """Consolidate all SQL snippets into final script."""
            try:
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

                # Generate STTM rows from v1 agent
                sttm_rows = self.sttm_agent.generate_from_sql(sql_script)
                state["sttm_rows"] = sttm_rows

                # Write Excel (single sheet)
                output_path = state.get("excel_path", "sttm_output.xlsx")
                self.sttm_agent.write_excel_single(sttm_rows, output_path)

                state["excel_file"] = output_path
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


        # Add edges
        workflow.add_edge("parse_sttm", "process_mappings")
        workflow.add_edge("process_mappings", "consolidate_sql")
        workflow.add_edge("consolidate_sql", "generate_sttm")

        # Set entry point
        workflow.set_entry_point("parse_sttm")

        # Compile the graph
        return workflow.compile()

    def _parse_sttm_file(self, sttm_path: str) -> STTMDefinition:
        """Parse the STTM CSV file into structured data."""
        self.log_info(f"Parsing STTM file at: {sttm_path}")
        try:
            df = pd.read_csv(sttm_path)

            # Extract source tables from the Source Dataset column
            source_tables = []
            if 'Source Dataset' in df.columns:
                self.log_info("INSIDE IF SOURCE DATASET")
                # Get unique source datasets from the STTM
                source_datasets = df['Source Dataset'].dropna().unique().tolist()
                source_tables = [str(table) for table in source_datasets if pd.notna(table)]
            elif 'Source' in df.columns:
                self.log_info("INSIDE IF SOURCE DATASET")
                # Fallback: use Source column if Source Dataset doesn't exist
                source_tables = ["SOURCE_TABLE"]  # Default placeholder

            self.log_info(f"SOURCE TABLES:{source_tables}")
            if not source_tables:
                source_tables = ["SOURCE_TABLE"]
            # Target table - typically consistent for STTM mappings
            target_table = "TARGET_TABLE"  # Default placeholder

            # Parse mappings based on actual STTM CSV structure
            mappings = []
            for _, row in df.iterrows():
                # Skip header rows or empty rows
                source_col = row.get('Source') if 'Source' in df.columns else None
                field_col = row.get('Field') if 'Field' in df.columns else None

                # if pd.isna(source_col) or pd.isna(field_col):
                #     continue

                # Map Rule column to MappingType
                rule = str(row.get('Rule', 'DIRECT')).upper()
                if rule == 'DIRECT':
                    mapping_type = MappingType.DIRECT
                elif rule == 'ROUTINE':
                    mapping_type = MappingType.ROUTINE
                elif rule == 'FORMULA':
                    mapping_type = MappingType.FORMULA
                elif rule == 'NO_UPDATE' and (pd.isna(source_col) or pd.isna(field_col)):
                    mapping_type = MappingType.NO_UPDATE
                elif rule == 'CONSTANT':
                    mapping_type = MappingType.CONSTANT
                else:
                    mapping_type = MappingType.DIRECT  # Default fallback

                # Extract formula or ABAP routine from Rule Context
                rule_context = row.get('Rule Context', '')
                formula = None
                abap_routine = None

                if mapping_type == MappingType.FORMULA:
                    formula = rule_context if rule_context else None
                elif mapping_type == MappingType.ROUTINE:
                    abap_routine = rule_context if rule_context else None

                # Get source table from Source Dataset column or fallback
                source_table = row.get('Source Dataset', 'SOURCE_TABLE')
                if pd.isna(source_table):
                    source_table = 'SOURCE_TABLE'

                # Get target table from Source Dataset column or fallback
                target_table = row.get('Target Dataset', 'TARGET_TABLE')
                if pd.isna(target_table):
                    target_table = 'SOURCE_TABLE'

                mapping = STTMMapping(
                    target_column=row['Field'],  # Target column from Field
                    mapping_type=mapping_type,
                    source_table=str(source_table),  # Source table from Source Dataset
                    source_column=row['Source'],  # Source column from Source
                    formula=formula,
                    abap_routine=abap_routine,
                    description=row.get('Description', ''),
                    target_table=str(target_table)
                )
                mappings.append(mapping)

            return STTMDefinition(
                source_tables=source_tables,
                target_table=target_table,
                mappings=mappings
            )

        except Exception as e:
            self.log_error(f"Error parsing STTM file: {str(e)}")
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
                input_data = {
                    "target_column": mapping.target_column
                }
                result = self.no_update_agent.process(input_data)
            elif mapping.mapping_type == MappingType.CONSTANT:
                input_data = {
                    "constant_value": mapping.source_column,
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
        """Process the STTM conversion workflow."""
        try:
            self.update_state("processing", "Starting STTM conversion workflow")

            # Initialize workflow state
            initial_state = {
                "sttm_path": input_data["sttm_path"],
                "sql_snippets": [],
                "errors": [],
                "status": "initialized"
            }

            # Execute the workflow
            final_state = self.workflow.invoke(initial_state)

            if final_state["status"] in ("completed", "sttm_generated"):
                self.update_state("completed", results=final_state)
                return {
                    "success": True,
                    "consolidated_sql": final_state.get("consolidated_sql"),
                    "sql_snippets_count": len(final_state.get("sql_snippets", [])),
                    "sttm_rows": final_state.get("sttm_rows", [])
                }
            else:
                self.update_state("error", error_message="; ".join(final_state.get("errors", [])))
                return {
                    "success": False,
                    "error": "; ".join(final_state.get("errors", [])),
                    "status": final_state["status"]
                }

        except Exception as e:
            error_msg = f"Orchestrator workflow failed: {str(e)}"
            self.update_state("error", error_message=error_msg)
            return {"success": False, "error": error_msg}