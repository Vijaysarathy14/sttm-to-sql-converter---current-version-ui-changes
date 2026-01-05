"""
STTM Generating Agent - Option B (map SQL JOIN/subquery back to ROUTINE)
- Input: consolidated SQL (single SELECT statement)
- Optional: initial mapping CSV/TSV to enrich metadata (will be used to fill target_infoobject_name, rule_type fallback, rule context, etc.)
- Output: list of STTM rows as JSON and optional CSV file.

Requirements:
    pip install sqlglot
    (Optional) Set up AzureOpenAI and adapt LLM calls if you want LLM enrichment.
"""

import csv
import json
import os
import re
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Any
from openpyxl import Workbook
import pandas as pd
import sqlglot

from sqlglot import exp


@dataclass
class STTMRow:
    sno: Optional[int] = None
    target_infoobject_name: Optional[str] = None
    target_infoobject_column_name: Optional[str] = None
    target_column_description: Optional[str] = None
    target_infoobject_key_flag: Optional[bool] = None
    target_infoobject_data_type: Optional[str] = None
    target_infoobject_length: Optional[int] = None

    transformation_order: Optional[int] = None
    transformation_name: Optional[str] = None

    source_object_name: Optional[str] = None
    source_field: Optional[str] = None
    source_field_description: Optional[str] = None
    source_key_flag: Optional[bool] = None
    source_field_data_type: Optional[str] = None
    source_field_length: Optional[int] = None

    rule_type: Optional[str] = None  # DIRECT | FORMULA | ROUTINE
    routine_or_formula_logic: Optional[str] = None
    lookup_table_name: Optional[str] = None
    joining_condition: Optional[str] = None
    filter_condition: Optional[str] = None
    transformed_logic: Optional[str] = None


# ---------------------------
# Agent
# ---------------------------
class STTMGeneratingAgentFull:
    def __init__(self, initial_mapping_path: Optional[str] = None):
        """
        :param initial_mapping_path: optional path to the original mapping CSV/TSV to enrich output
        """
        self.initial_map = {}
        if initial_mapping_path:
            self.initial_map = self._load_initial_mapping(initial_mapping_path)

    # ---------------------------
    # Public API
    # ---------------------------
    def generate_from_sql(
        self,
        sql_text: str,
        header_metadata: Optional[Dict[str, str]] = None
    ) -> List[Dict[str, Any]]:
        print("INSIDE GENERATE FROM SQL")

        """
        Main entry: parse SQL and produce STTM JSON rows.
        :param sql_text: consolidated SQL string
        :param header_metadata: {
            "source_header_name": "...",
            "target_header_name": "..."
        }
        :return: list of STTM rows as dicts
        """

        # ---------------- HEADER METADATA ----------------
        source_name_header = None
        target_name_header = None
        default_transformation_name = None

        if header_metadata:
            source_name_header = header_metadata.get("source_header_name")
            target_name_header = header_metadata.get("target_header_name")

            if source_name_header and target_name_header:
                default_transformation_name = (
                    f"[{source_name_header} -> {target_name_header}]"
                )
        # -------------------------------------------------

        parsed = sqlglot.parse_one(sql_text, read="tsql")
        target_table = self._extract_target_table(parsed)
        select_items = self._extract_select_items(parsed)
        join_map = self._extract_joins_map(parsed)
        where_sql = self._extract_where(parsed)

        sttm_rows: List[STTMRow] = []

        for idx, item in enumerate(select_items, start=1):
            alias = item.get("alias")
            expr = item["expr"]
            raw_sql = item["raw_sql"]

            # ---------------- BASELINE ROW ----------------
            fallback = self._fallback_build_row(
                idx, target_table, alias, expr, raw_sql, join_map, where_sql
            )

            # Apply HEADER override BEFORE enrichment
            if target_name_header:
                fallback.target_infoobject_name = target_name_header

            if default_transformation_name:
                fallback.transformation_name = default_transformation_name
            # ------------------------------------------------

            # Enrich using initial STTM mapping
            print("ENRICHING FROM INITIAL MAPPING",fallback)
            enriched = self._enrich_from_initial(fallback)

            # Apply HEADER override AGAIN (after enrichment)
            if target_name_header:
                enriched.target_infoobject_name = target_name_header

            if default_transformation_name:
                enriched.transformation_name = default_transformation_name
            # ------------------------------------------------

            # ---------------- RULE TYPE DETECTION ----------------
            referenced_alias = self._find_first_alias_in_expr(expr, join_map)

            if referenced_alias and join_map.get(referenced_alias, {}).get("subquery_sql"):
                # ROUTINE via join subquery
                jm = join_map[referenced_alias]
                enriched.rule_type = "ROUTINE"
                enriched.routine_or_formula_logic = jm["subquery_sql"]
                enriched.lookup_table_name = self._extract_table_name_from_subquery(
                    jm["subquery_sql"]
                )
                enriched.joining_condition = jm.get("on_condition")
                enriched.transformed_logic = raw_sql

            else:
                # Respect NO_UPDATE / CONSTANT if already set
                if enriched.rule_type in ("NO_UPDATE", "CONSTANT"):
                    enriched.transformation_name = (
                        enriched.transformation_name or enriched.rule_type
                    )
                    enriched.transformed_logic = raw_sql
                    enriched.source_object_name = None
                    enriched.source_field = None

                elif isinstance(expr, exp.Column):
                    enriched.rule_type = enriched.rule_type or "DIRECT"
                    enriched.transformation_name = enriched.transformation_name or "DIRECT"
                    enriched.transformed_logic = enriched.transformed_logic or raw_sql

                else:
                    enriched.rule_type = enriched.rule_type or "FORMULA"
                    enriched.transformation_name = enriched.transformation_name or "FORMULA"
                    enriched.routine_or_formula_logic = (
                        enriched.routine_or_formula_logic or raw_sql
                    )
                    enriched.transformed_logic = enriched.transformed_logic or raw_sql
            # -----------------------------------------------------

            sttm_rows.append(enriched)

        return [asdict(r) for r in sttm_rows]

    

    def _load_initial_mapping(self, path: str) -> Dict[str, Dict[str, Any]]:
        import pandas as pd

        # ---------- RAW READ ----------
        df_raw = pd.read_csv(path, header=None)

        # ---------- FIND HEADER ROW ----------
        header_index = None
        for idx, val in enumerate(df_raw[0].astype(str)):
            if val.strip().isdigit():
                header_index = idx - 1
                break

        if header_index is None:
            raise ValueError("❌ Could not detect STTM header row dynamically")

        # self.logger.info(f"🧭 Detected STTM header row at index: {header_index}")

        # ---------- READ WITH HEADER ----------
        df = pd.read_csv(path, skiprows=header_index)
        df.columns = [c.strip().lower() for c in df.columns]

        # self.logger.info(f"INSIDE LOAD INITIAL MAPPING {df.columns.tolist()}")

        # ---------- REQUIRED COLUMNS ----------
        required_cols = [
            "field name",
            "description",
            "key",
            "data type",
            "length",
            "rule type",
            "description.1",
            "key.1",
            "data type.1",
            "length.1",
            "rule context"
        ]

        for col in required_cols:
            if col not in df.columns:
                raise ValueError(f"❌ Required column missing in STTM: {col}")

        # ---------- BUILD MAPPING ----------
        mapping = {}

        for _, row in df.iterrows():
            field_name = str(row["field name"]).strip().upper()

            if not field_name or field_name == "NAN":
                continue

            mapping[field_name] = {
                # SOURCE
                "source_field_description": row["description"],
                "source_key_flag": row["key"],
                "source_field_data_type": row["data type"],
                "source_field_length": row["length"],

                # TARGET
                "target_column_description": row["description.1"],
                "target_infoobject_key_flag": row["key.1"],
                "target_infoobject_data_type": row["data type.1"],
                "target_infoobject_length": row["length.1"],

                # RULE
                "rule_type": row["rule type"],
                "rule_context": row["rule context"]
            }

        # self.logger.info(f"✅ Initial STTM mapping loaded successfully: {len(mapping)} rows")
        return mapping


    # ---------------------------
    # SQL parsing helpers
    # ---------------------------
    def _extract_target_table(self, parsed: exp.Expression) -> Optional[str]:
        print("EXTRACT TARGET TABLE")
        from_expr = parsed.args.get("from")
        if not from_expr:
            return None
        table = from_expr.find(exp.Table)
        return table.alias_or_name if table else None

    def _extract_select_items(self, parsed: exp.Expression) -> List[Dict[str, Any]]:
        print("EXTRACT SELECT ITEMS")
        items = []
        for expr in parsed.expressions:
            raw_sql = expr.sql(pretty=False)
            if isinstance(expr, exp.Alias):
                alias = expr.alias
                inner = expr.this
                items.append({"raw_sql": raw_sql, "alias": alias, "expr": inner})
            else:
                items.append({"raw_sql": raw_sql, "alias": None, "expr": expr})
        return items

    def _extract_joins_map(self, parsed: exp.Expression) -> Dict[str, Dict[str, Optional[str]]]:
        print("EXTRACT JOINS")
        """
        Returns alias -> {subquery_sql, on_condition, source_table}
        """
        result = {}
        for join in parsed.find_all(exp.Join):
            join_this = join.this
            alias = None
            subquery_sql = None
            simple_table_name = None

            # If join.this is a subquery, the alias is in join.this.args['alias']
            if isinstance(join_this, exp.Subquery):
                print("INSIDE ISINSTANCE SUBQUERIRS")
                alias_obj = join_this.args.get("alias")
                alias = alias_obj.name if alias_obj else None
                subquery_sql = join_this.sql(pretty=False)
            elif isinstance(join_this, exp.Table):
                print("INSIDE ISINSTANCE TABLE")
                alias = join_this.alias_or_name
                simple_table_name = join_this.name

            on_expr = join.args.get("on")
            on_sql = on_expr.sql(pretty=False) if on_expr is not None else None

            if alias:
                result[alias] = {
                    "subquery_sql": subquery_sql,
                    "on_condition": on_sql,
                    "source_table": simple_table_name,
                }
        return result

    def _extract_where(self, parsed: exp.Expression) -> Optional[str]:
        print("INSIDE EXTRACT WHERE")
        where = parsed.find(exp.Where)
        return where.sql(pretty=False) if where else None

    # ---------------------------
    # Fallback deterministic row builder
    # ---------------------------
    def _fallback_build_row(self, idx: int, target_table: Optional[str], alias: Optional[str],
                            expr: exp.Expression, raw_sql: str,
                            join_map: Dict[str, Dict[str, Optional[str]]],
                            where_sql: Optional[str]) -> STTMRow:
        print("FALLBACK BUILD ROW")
        sno = idx
        # determine target column name
        if alias:
            target_col = alias
        else:
            if isinstance(expr, exp.Column):
                target_col = expr.name
            else:
                # sanitize expression text
                target_col = re.sub(r"\s+", " ", raw_sql)[:64]

        # determine source info
        source_obj = None
        source_field = None
        if isinstance(expr, exp.Column):
            source_obj = expr.table
            source_field = f"{expr.table}.{expr.name}" if expr.table else expr.name
            rule_type = "DIRECT"
            routine_logic = None
        elif isinstance(expr, exp.Null): # <--- NEW CHECK HERE
            rule_type = "NO_UPDATE" 
            routine_logic = None
            source_obj = None
            source_field = None  
        elif isinstance(expr, exp.Literal): # <--- NEW CHECK FOR CONSTANT HERE
            # Check if the literal is a constant string or number without any function wrapper
            rule_type = "CONSTANT"
            routine_logic = expr.this # The literal value itself
            source_obj = None
            source_field = None      

        else:
            # function/expression
            # if it references a join alias, might be lookup/routine later
            cols = list(expr.find_all(exp.Column))
            alias_found = None
            for c in cols:
                if c.table and c.table in join_map:
                    alias_found = c.table
                    break
            if alias_found:
                # candidate for ROUTINE (mapped later to subquery)
                rule_type = "ROUTINE"
                source_obj = alias_found
                # pick first column name from that alias
                source_field = ".".join([c.name for c in cols if c.table == alias_found][:1]) or None
                routine_logic = None
            else:
                rule_type = "FORMULA"
                routine_logic = raw_sql

        lookup_table_name = None
        joining_condition = None
        if source_obj and source_obj in join_map:
            jm = join_map[source_obj]
            lookup_table_name = jm.get("subquery_sql") or jm.get("source_table")
            joining_condition = jm.get("on_condition")

        row = STTMRow(
            sno=sno,
            target_infoobject_name=f"0{target_col.upper()}" if target_col else None,
            target_infoobject_column_name=target_col,
            target_column_description=None,
            target_infoobject_key_flag=None,
            target_infoobject_data_type=None,
            target_infoobject_length=None,
            transformation_order=sno,
            transformation_name=rule_type,
            source_object_name=source_obj,
            source_field=source_field,
            source_field_description=None,
            source_key_flag=None,
            source_field_data_type=None,
            source_field_length=None,
            rule_type=rule_type,
            routine_or_formula_logic=routine_logic,
            lookup_table_name=lookup_table_name,
            joining_condition=joining_condition,
            filter_condition=None,
            transformed_logic=raw_sql
        )
        return row

    # ---------------------------
    # Utility: find first alias referenced in expr that exists in join_map
    # ---------------------------
    def _find_first_alias_in_expr(self, expr: exp.Expression, join_map: Dict[str, Any]) -> Optional[str]:
        print("FIND FIRST ALIANS IN EXP")
        cols = list(expr.find_all(exp.Column))
        for c in cols:
            if c.table and c.table in join_map:
                return c.table
        return None

    def _extract_table_name_from_subquery(self, subquery_sql: Optional[str]) -> Optional[str]:
        print("INSIDE EXTRACT TABLE NAME")
        if not subquery_sql:
            return None
        try:
            parsed = sqlglot.parse_one(subquery_sql, read="tsql")
            table = parsed.find(exp.Table)
            if table:
                return table.name
        except Exception:
            # best-effort string extraction
            m = re.search(r"FROM\s+([A-Za-z0-9_\.]+)", subquery_sql, re.IGNORECASE)
            if m:
                return m.group(1)
        return None

    # ---------------------------
    # Enrich a fallback row using initial mapping (if present)
    # ---------------------------
    def _enrich_from_initial(self, fallback: STTMRow) -> STTMRow:
        if not self.initial_map:
            print("❌ [STTM] Initial mapping not loaded")
            return fallback

        raw_key = fallback.source_field or ""

        # Normalize lookup key
        if "." in raw_key:
            key = raw_key.split(".")[-1].strip().upper()
        else:
            key = raw_key.strip().upper()

        print("\n================ STTM ENRICH DEBUG ================")
        print(f"🔍 Lookup key           : {key}")

        if not key or key == "NAN":
            print("⚠ Constant / derived column – skipping enrichment")
            print("==================================================")
            return fallback

        row = self.initial_map.get(key)

        if not row:
            print("❌ Mapping found        : NO")
            print("==================================================")
            return fallback

        print("✅ Mapping found        : YES")

        # -------- SOURCE --------
        fallback.source_field_description = (
            fallback.source_field_description
            or row["source_field_description"]
        )
        fallback.source_key_flag = (
            fallback.source_key_flag
            if fallback.source_key_flag is not None
            else self._to_bool(row["source_key_flag"])
        )
        fallback.source_field_data_type = (
            fallback.source_field_data_type
            or row["source_field_data_type"]
        )
        fallback.source_field_length = (
            fallback.source_field_length
            or self._to_int(row["source_field_length"])
        )

        # -------- TARGET --------
        fallback.target_column_description = (
            fallback.target_column_description
            or row["target_column_description"]
        )
        fallback.target_infoobject_key_flag = (
            fallback.target_infoobject_key_flag
            if fallback.target_infoobject_key_flag is not None
            else self._to_bool(row["target_infoobject_key_flag"])
        )
        fallback.target_infoobject_data_type = (
            fallback.target_infoobject_data_type
            or row["target_infoobject_data_type"]
        )
        fallback.target_infoobject_length = (
            fallback.target_infoobject_length
            or self._to_int(row["target_infoobject_length"])
        )

        print("✔ Enrichment applied successfully")
        print("==================================================")

        return fallback

    @staticmethod
    def _to_bool(val) -> Optional[bool]:
        if val is None:
            return None
        if isinstance(val, bool):
            return val
        s = str(val).strip().lower()
        if s in ("true", "yes", "1"):
            return True
        if s in ("false", "no", "0"):
            return False
        return None

    @staticmethod
    def _to_int(val) -> Optional[int]:
        try:
            return int(val)
        except Exception:
            return None

    def write_sttm_to_excel(self, sttm_rows: List[Dict[str, Any]], excel_path: str, sheet_name: str):
        """
        Writes STTM rows into an Excel sheet.
        If file exists -> append a new sheet.
        If not -> create file with first sheet.
        """
        df = pd.DataFrame(sttm_rows)

        # If file does not exist → create Excel
        if not os.path.exists(excel_path):
            with pd.ExcelWriter(excel_path, engine="openpyxl", mode="w") as writer:
                df.to_excel(writer, sheet_name=sheet_name, index=False)
        else:
            # Append new sheet
            with pd.ExcelWriter(excel_path, engine="openpyxl", mode="a", if_sheet_exists="replace") as writer:
                df.to_excel(writer, sheet_name=sheet_name, index=False)

    # def write_excel_multiple(self, sttm_outputs: dict, excel_path: str):

    #     with pd.ExcelWriter(excel_path, engine="xlsxwriter") as writer:
    #         for sheet_name, sttm_json in sttm_outputs.items():

    #             # sttm_json is already a LIST of dicts → convert directly
    #             df = pd.DataFrame(sttm_json)
    #             # Excel sheet name must be <= 31 chars
    #             safe_sheet = sheet_name[:31]
    #             df.to_excel(writer, sheet_name=safe_sheet, index=False)  
    # 

    def write_excel_single(self, sttm_rows: List[Dict[str, Any]], excel_path: str):
        df = pd.DataFrame(sttm_rows)
        df.to_excel(excel_path, sheet_name="STTM", index=False)  
# ---------------------------
# Example usage
# # ---------------------------
# if __name__ == "__main__":
#     sql_inputs = [
#         {
#             "name": "Material_Query",
#             "sql": """
# SELECT
#   MATERIAL_ATTR.MATNR AS MATERIAL,
#   MATERIAL_ATTR.MEINS AS BASE_UOM,
#   MATERIAL_ATTR.WRKST AS BASIC_MATL,
#   MATERIAL_ATTR.KUNNR AS COMPETITOR,
#   MATERIAL_ATTR.INHME AS CONT_UNIT,
#   MATERIAL_ATTR.ERNAM AS CREATEDBY,
#   MATERIAL_ATTR.ERSDA AS CREATEDON,
#   MATERIAL_ATTR.MSTDE AS DATEFROM,
#   MATERIAL_ATTR.LVORM AS DEL_FLAG,
#   MATERIAL_ATTR.SPART AS DIVISION,
#   MATERIAL_ATTR.EAN11 AS EANUPC,
#   MATERIAL_ATTR.EXTWG AS EXTMATLGRP,
#   MATERIAL_ATTR.INHBR AS GROSS_CONT,
#   MATERIAL_ATTR.BRGEW AS GROSS_WT,
#   MATERIAL_ATTR.HOEHE AS HEIGHT,
#   MATERIAL_ATTR.MBRSH AS IND_SECTOR,
#   MATERIAL_ATTR.LAENG AS LENGHT,
#   MATERIAL_ATTR.MFRNR AS MANUFACTOR,
#   MATERIAL_ATTR.MFRPN AS MANU_MATNR,
#   MATERIAL_ATTR.ATTYP AS MATL_CAT,
#   UPPER(ZZPRODUCT_FORM) AS ZPRODFORM,
#   UPPER(ZZPRODUCT_MODEL) AS ZPRDMODEL,
#   tmp_tbl0.CODE AS MM_SUBCAT,
#   tmp_tbl1.CODE AS MM_SUBPL,
#   tmp_tbl2.val AS MM_BU,
#   tmp_tbl3.val AS MM_CAT,
#   tmp_tbl4.val AS MM_PL
# FROM MATERIAL_ATTR
# JOIN (
#   SELECT
#     CODE,
#     VAL,
#     SUBSTRING(SOURCE_FIELDS_PRDHA, 5, 3) AS SUBSTR
#   FROM T_HIER
#   GROUP BY CODE, VAL, SUBSTRING(SOURCE_FIELDS_PRDHA, 5, 3)
# ) AS tmp_tbl0
#   ON tmp_tbl0.CODE = tmp_tbl0.SUBSTR
# JOIN (
#   SELECT
#     CODE,
#     VAL,
#     SUBSTRING(SOURCE_FIELDS_PRDHA, 12, 4) AS SUBSTR
#   FROM T_HIER
#   GROUP BY CODE, VAL, SUBSTRING(SOURCE_FIELDS_PRDHA, 12, 4)
# ) AS tmp_tbl1
#   ON tmp_tbl1.CODE = tmp_tbl1.SUBSTR
# JOIN (
#   SELECT
#     w_hier.val,
#     w_hier.prdha,
#     ROW_NUMBER() OVER (ORDER BY w_hier.val) AS rn
#   FROM t_hier AS w_hier
#   GROUP BY w_hier.val, w_hier.prdha
# ) AS tmp_tbl2
#   ON tmp_tbl2.prdha = MATERIAL_ATTR.PRDHA AND tmp_tbl2.rn = 1
# JOIN (
#   SELECT
#     th.val,
#     th.CODE,
#     ROW_NUMBER() OVER (ORDER BY th.val) AS rn
#   FROM t_hier AS th
#   GROUP BY th.val, th.CODE
# ) AS tmp_tbl3
#   ON tmp_tbl3.CODE = MATERIAL_ATTR.key AND tmp_tbl3.rn = 1
# JOIN (
#   SELECT
#     th.val,
#     th.CODE,
#     ROW_NUMBER() OVER (ORDER BY th.val) AS rn
#   FROM t_hier AS th
#   GROUP BY th.val, th.CODE
# ) AS tmp_tbl4
#   ON tmp_tbl4.CODE = MATERIAL_ATTR.key AND tmp_tbl4.rn = 1
# """
#         },
#         {
#            "name": "mapper_Query",
#             "sql": """ 
# SELECT
#   MAT_PLANT_ATTR.MAT_PLANT AS MAT_PLANT,
#   MAT_PLANT_ATTR.PLANT AS PLANT,
#   MAT_PLANT_ATTR.ABCKEY AS ABCKEY,
#   MAT_PLANT_ATTR.BASE_UOM AS BASE_UOM,
#   UPPER(ZZPRODUCT_MODEL) AS ZPRDMODEL,
#   tmp_tbl0.BWMATMP AS BW_PLNMAT
# FROM MAT_PLANT_ATTR
# JOIN (
#   SELECT
#     st_mp_mat.BWMATMP,
#     st_mp_mat.BWMATMP AS BW_PLNMAT,
#     ROW_NUMBER() OVER (ORDER BY st_mp_mat.BWMATMP) AS rn
#   FROM t_mp_mat AS st_mp_mat
# ) AS tmp_tbl0
#   ON MAT_PLANT_ATTR.BWMATMP = tmp_tbl0.BWMATMP 
# WHERE tmp_tbl0.rn = 1
#             """
#         }
#     ]

#     # optional: initial mapping file path (tab or comma separated)
#     # initial_csv = "initial_mapping.tsv"
#     initial_csv = None

#     agent = STTMGeneratingAgentFull(initial_mapping_path=initial_csv)

#     sttm_outputs = {}

#     for item in sql_inputs:
#         sheet = item["name"]
#         sql_text = item["sql"]

#         sttm_json = agent.generate_from_sql(sql_text)
#         sttm_outputs[sheet] = sttm_json

#     excel_file_path = "sttm_output_all.xlsx"
#     agent.write_excel_multiple(sttm_outputs, excel_file_path)

#     print(f"Excel generated: {excel_file_path}")
