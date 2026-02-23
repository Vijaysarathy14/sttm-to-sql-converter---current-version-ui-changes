"""
Consolidated Sheet Agent

Features:
- Reads multi-sheet STTM Excel
- Replicates final sheet
- Adds new column: consolidated_result
- Backtracks upstream sheets for ROUTINE/FORMULA SQL
- Uses Azure OpenAI LLM to generate consolidated SQL (NOT concatenation)
- Leaves consolidated_result blank if no upstream SQL found
"""

import pandas as pd
from typing import Dict, List
from openai import AzureOpenAI


class ConsolidatedSheetAgent:

    # --------------------------------------------------------
    # INIT WITH EMBEDDED AZURE LLM CONFIG
    # --------------------------------------------------------

    def __init__(self, excel_path: str, execution_order: List[str], invoke_llm=None):
        self.invoke_llm = invoke_llm
        print("Initializing ConsolidatedSheetAgent with Excel:", self.invoke_llm)
        print(f"Initializing ConsolidatedSheetAgent with Excel: {excel_path}")

        self.excel_path = excel_path
        self.execution_order = execution_order
        self.invoke_llm = invoke_llm
            # ---------------------------------------------------
        # 1️⃣ Normalize execution_order
        # ---------------------------------------------------
        self.execution_order = [
            s.replace(".csv", "").strip()
            for s in execution_order
        ]

        # ---------------------------------------------------
        # 2️⃣ Load all sheets
        # ---------------------------------------------------
        all_sheets = self._load_sheets()

        # Normalize sheet names for comparison
        normalized_excel_sheets = {
            sheet.strip(): sheet
            for sheet in all_sheets.keys()
        }

        # ---------------------------------------------------
        # 3️⃣ Keep ONLY execution_order sheets
        # ---------------------------------------------------
        self.sheets = {}

        missing_sheets = []

        for exec_sheet in self.execution_order:
            matched = None

            for actual_sheet in normalized_excel_sheets:
                if actual_sheet.lower() == exec_sheet.lower():
                    matched = normalized_excel_sheets[actual_sheet]
                    break

            if matched:
                self.sheets[matched] = all_sheets[matched]
            else:
                missing_sheets.append(exec_sheet)

        if missing_sheets:
            raise ValueError(
                f"Invalid sheets in execution order: {missing_sheets}"
            )

        print("Execution order used:", self.execution_order)
        print("Sheets used for consolidation:", list(self.sheets.keys()))
        self.AZURE_ENDPOINT = "https://sanjoy-llm-accelerator.openai.azure.com/"
        self.AZURE_API_KEY = "ede9daf6a5424bc181860e02ed75b492"
        self.API_VERSION = "2023-03-15-preview"
        self.DEPLOYMENT_NAME = "gpt-4o-mini"

        
        # Initialize Azure OpenAI Client
        self.client = AzureOpenAI(
            api_key=self.AZURE_API_KEY,
            api_version=self.API_VERSION,
            azure_endpoint=self.AZURE_ENDPOINT
        )


    # --------------    ------------------------------------------
    # Load all sheets (preserve order)
    # --------------------------------------------------------

    def _load_sheets(self) -> Dict[str, pd.DataFrame]:
        xls = pd.ExcelFile(self.excel_path)
        sheets = {}

        for sheet in xls.sheet_names:
            sheets[sheet] = xls.parse(sheet)

        print(f" Loaded sheets: {list(sheets.keys())}")
        return sheets

    # --------------------------------------------------------
    # Check if string contains valid SQL
    # --------------------------------------------------------
    def _is_sql(self, text: str) -> bool:
        if not isinstance(text, str):
            return False
        sql_keywords = ["SELECT", "WITH", "JOIN", "FROM"]
        return any(keyword in text.upper() for keyword in sql_keywords)

    # --------------------------------------------------------
    # Backtrack upstream SQL lineage
    # --------------------------------------------------------
    # def _collect_upstream_sql(self, final_sheet_name: str, row: pd.Series) -> List[str]:

    #     collected_sql = []
    #     visited_sources = set()

    #     sheet_names = list(self.sheets.keys())
    #     final_index = sheet_names.index(final_sheet_name)

    #     current_source = row.get("source_field")

    #     # Traverse backwards across sheets
    #     for i in range(final_index - 1, -1, -1):

    #         if not current_source or pd.isna(current_source):
    #             break

    #         if current_source in visited_sources:
    #             break  # prevent circular lineage

    #         visited_sources.add(current_source)

    #         prev_sheet_name = sheet_names[i]
    #         prev_df = self.sheets[prev_sheet_name]

    #         # Match previous transformation output column
    #         match = prev_df[
    #             prev_df["target_infoobject_column_name"] == current_source
    #         ]

    #         if match.empty:
    #             break

    #         match_row = match.iloc[0]
    #         rule_type = str(match_row.get("rule_type", "")).upper()

    #         # Only collect if ROUTINE or FORMULA
    #         if rule_type in ["ROUTINE", "FORMULA"]:

    #             sql_logic = (
    #                 match_row.get("routine_or_formula_logic")
    #                 or match_row.get("transformed_logic")
    #             )

    #             if self._is_sql(sql_logic):
    #                 print(f"🔍 Collected SQL from sheet: {prev_sheet_name}, column: {current_source}")
    #                 collected_sql.append(sql_logic.strip())

    #                 # Move upstream
    #                 current_source = match_row.get("source_field")
    #             else:
    #                 break
    #         else:
    #             break

    #     return collected_sql

    def _collect_upstream_sql(self, final_sheet_name: str, row: pd.Series) -> List[str]:
        """
        Backtrack full upstream SQL lineage across ALL previous sheets.
        Designed specifically for SAP BW STTM chains where column names
        (e.g., MATERIAL_TAG) repeat across transformations.
        """

        collected_sql = []

        sheet_names = self.execution_order
        final_index = sheet_names.index(final_sheet_name)

        # Use TARGET column (correct BW lineage anchor)
        target_column = row.get("target_infoobject_column_name")

        if not target_column or pd.isna(target_column):
            return collected_sql

        # Traverse ALL previous sheets in reverse order
        for i in range(final_index - 1, -1, -1):

            prev_sheet_name = sheet_names[i]
            prev_df = self.sheets[prev_sheet_name]
            print(prev_sheet_name,"checking sheet for upstream SQL")
            if "target_infoobject_column_name" not in prev_df.columns:
                continue

            # Normalize column matching (handles spaces & case issues)
            matches = prev_df[
                prev_df["target_infoobject_column_name"]
                .astype(str)
                .str.strip()
                .str.upper()
                == str(target_column).strip().upper()
            ]

            if matches.empty:
                continue  # IMPORTANT: keep searching older sheets

            for _, match_row in matches.iterrows():
                rule_type = str(match_row.get("rule_type", "")).upper()

                if rule_type in ["ROUTINE", "FORMULA"]:
                    sql_logic = (
                        match_row.get("routine_or_formula_logic")
                        or match_row.get("transformed_logic")
                    )

                    if self._is_sql(sql_logic):
                        print(
                            f"🔍 Collected SQL from sheet: {prev_sheet_name}, "
                            f"column: {target_column}"
                        )
                        collected_sql.append(sql_logic.strip())

        # Reverse to maintain correct upstream → downstream order
        return collected_sql[::-1]

    # --------------------------------------------------------
    # LLM Consolidation (Azure OpenAI)
    # --------------------------------------------------------
    def _generate_consolidated_sql(self, sql_fragments: List[str]) -> str:

        if not sql_fragments:
            return ""

        prompt = f"""
You are an expert SQL consolidation engine for SAP BW to Databricks transformations.

Task:
Merge the following upstream SQL transformation fragments into ONE optimized SQL query.

STRICT RULES:
- Do NOT concatenate queries
- Remove intermediate nested SELECTs
- Preserve business logic
- Optimize joins and subqueries
- Return ONLY final SQL
- No explanations
- Output must be syntactically clean SQL

SQL Fragments:
{chr(10).join(sql_fragments)}
"""

        try:
            response = self.client.chat.completions.create(
                model=self.DEPLOYMENT_NAME,
                messages=[
                    {"role": "system", "content": "You generate consolidated SQL queries only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0
            )

            consolidated_sql = response.choices[0].message.content.strip()
            return consolidated_sql

        except Exception as e:
            print(f" LLM Error: {e}")
            return ""

    # --------------------------------------------------------
    # Main Method: Generate consolidated_sheet
    # --------------------------------------------------------
    def generate_consolidated_sheet(self) -> pd.DataFrame:

        if not self.execution_order:
            raise ValueError("Execution order not provided")

        sheet_names = self.execution_order
        final_sheet_name = sheet_names[-1]
# Last sheet assumed as final
        final_df = self.sheets[final_sheet_name].copy()
        print(sheet_names,"sheet names in execution order")
        print(f" Processing Final Sheet: {final_sheet_name}")

        # Add new column (leave blank by default as per requirement)
        final_df["consolidated_result"] = ""

        for idx, row in final_df.iterrows():

            rule_type = str(row.get("rule_type", "")).upper()

            # ONLY process DIRECT rows (as per your confirmed rule)
            if rule_type == "DIRECT":

                upstream_sql_list = self._collect_upstream_sql(
                    final_sheet_name,
                    row
                )

                # Only generate consolidated SQL if upstream ROUTINE/FORMULA SQL exists
                # if upstream_sql_list:
                #     print(f" Generating consolidated SQL for row {idx + 1}")
                #     consolidated_sql = self._generate_consolidated_sql(upstream_sql_list)
                #     final_df.at[idx, "consolidated_result"] = consolidated_sql
                # else:
                #     # Explicitly keep blank
                #     final_df.at[idx, "consolidated_result"] = ""
                if upstream_sql_list:
                    print(f" Generating consolidated SQL for row {idx + 1}")
                    consolidated_sql = self._generate_consolidated_sql(upstream_sql_list)

                    if consolidated_sql and consolidated_sql.strip():
                        # Populate consolidated SQL
                        final_df.at[idx, "consolidated_result"] = consolidated_sql
                        final_df.at[idx, "rule_type"] = "ROUTINE"
                    else:
                        final_df.at[idx, "consolidated_result"] = ""
                else:
                    final_df.at[idx, "consolidated_result"] = ""
            else:
                # Non-DIRECT rows must remain blank (as per requirement)
                final_df.at[idx, "consolidated_result"] = ""

        # Write new sheet into same Excel file
        with pd.ExcelWriter(
            self.excel_path,
            engine="openpyxl",
            mode="a",
            if_sheet_exists="replace"
        ) as writer:
            final_df.to_excel(writer, sheet_name="consolidated_sheet", index=False)

        print(" consolidated_sheet created successfully with consolidated_result column.")
        print(final_df,"final_df with consolidated results preview:")
        return final_df

