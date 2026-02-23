import pandas as pd
from typing import Dict, List


class ConsolidatedSheetAgent:

    def __init__(self, excel_path: str, execution_order: List[str], invoke_llm=None):

        if not invoke_llm:
            raise ValueError("invoke_llm must be provided to ConsolidatedSheetAgent")

        self.excel_path = excel_path
        self.invoke_llm = invoke_llm

        # Normalize execution order
        self.execution_order = [
            s.replace(".csv", "").strip()
            for s in execution_order
        ]

        # Load sheets
        all_sheets = self._load_sheets()

        normalized_excel_sheets = {
            sheet.strip(): sheet
            for sheet in all_sheets.keys()
        }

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

    # --------------------------------------------------------
    # Load all sheets
    # --------------------------------------------------------

    def _load_sheets(self) -> Dict[str, pd.DataFrame]:
        xls = pd.ExcelFile(self.excel_path)
        sheets = {}

        for sheet in xls.sheet_names:
            sheets[sheet] = xls.parse(sheet)

        print(f"Loaded sheets: {list(sheets.keys())}")
        return sheets

    # --------------------------------------------------------
    # SQL Detection
    # --------------------------------------------------------

    def _is_sql(self, text: str) -> bool:
        if not isinstance(text, str):
            return False
        sql_keywords = ["SELECT", "WITH", "JOIN", "FROM"]
        return any(keyword in text.upper() for keyword in sql_keywords)

    # --------------------------------------------------------
    # Upstream SQL Collection
    # --------------------------------------------------------

    def _collect_upstream_sql(self, final_sheet_name: str, row: pd.Series) -> List[str]:

        collected_sql = []
        sheet_names = self.execution_order
        final_index = sheet_names.index(final_sheet_name)

        target_column = row.get("target_infoobject_column_name")

        if not target_column or pd.isna(target_column):
            return collected_sql

        for i in range(final_index - 1, -1, -1):

            prev_sheet_name = sheet_names[i]
            prev_df = self.sheets[prev_sheet_name]

            if "target_infoobject_column_name" not in prev_df.columns:
                continue

            matches = prev_df[
                prev_df["target_infoobject_column_name"]
                .astype(str)
                .str.strip()
                .str.upper()
                == str(target_column).strip().upper()
            ]

            if matches.empty:
                continue

            for _, match_row in matches.iterrows():
                rule_type = str(match_row.get("rule_type", "")).upper()

                if rule_type in ["ROUTINE", "FORMULA"]:
                    sql_logic = (
                        match_row.get("routine_or_formula_logic")
                        or match_row.get("transformed_logic")
                    )

                    if self._is_sql(sql_logic):
                        collected_sql.append(sql_logic.strip())

        return collected_sql[::-1]

    # --------------------------------------------------------
    # 🔥 LLM Consolidation (NOW USING invoke_llm)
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
            messages = [
                {"role": "system", "content": "You generate consolidated SQL queries only."},
                {"role": "user", "content": prompt}
            ]

            consolidated_sql = self.invoke_llm(messages)

            return consolidated_sql.strip() if consolidated_sql else ""

        except Exception as e:
            print(f"LLM Error: {e}")
            return ""

    # --------------------------------------------------------
    # Main Method
    # --------------------------------------------------------

    def generate_consolidated_sheet(self) -> pd.DataFrame:

        if not self.execution_order:
            raise ValueError("Execution order not provided")

        final_sheet_name = self.execution_order[-1]
        final_df = self.sheets[final_sheet_name].copy()

        print(f"Processing Final Sheet: {final_sheet_name}")

        final_df["consolidated_result"] = ""

        for idx, row in final_df.iterrows():

            rule_type = str(row.get("rule_type", "")).upper()

            if rule_type == "DIRECT":

                upstream_sql_list = self._collect_upstream_sql(
                    final_sheet_name,
                    row
                )

                if upstream_sql_list:

                    consolidated_sql = self._generate_consolidated_sql(
                        upstream_sql_list
                    )

                    if consolidated_sql:
                        final_df.at[idx, "consolidated_result"] = consolidated_sql
                        final_df.at[idx, "rule_type"] = "ROUTINE"
                    else:
                        final_df.at[idx, "consolidated_result"] = ""

        with pd.ExcelWriter(
            self.excel_path,
            engine="openpyxl",
            mode="a",
            if_sheet_exists="replace"
        ) as writer:
            final_df.to_excel(
                writer,
                sheet_name="consolidated_sheet",
                index=False
            )

        print("consolidated_sheet created successfully.")
        return final_df