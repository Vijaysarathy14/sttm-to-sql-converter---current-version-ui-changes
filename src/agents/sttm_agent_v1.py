"""
STTM Generating Agent - Option B (map SQL JOIN/subquery back to ROUTINE)
- Input: consolidated SQL (single SELECT statement)
- Optional: initial mapping CSV/TSV to enrich metadata (will be used to fill target_infoobject_name, rule_type fallback, routine/formula, etc.)
- Output: list of STTM rows as JSON and optional CSV file.

Requirements:
    pip install sqlglot
    (Optional) Set up AzureOpenAI and adapt LLM calls if you want LLM enrichment.
"""

from collections import defaultdict
import csv
import json
import os
import re
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Any
from webbrowser import get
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
    target_infoobject_data_type: Optional[str] = None
    target_infoobject_length: Optional[int] = None

    transformation_order: Optional[int] = None
    transformation_name: Optional[str] = None

    source_object_name: Optional[str] = None
    source_field: Optional[str] = None
    source_field_description: Optional[str] = None
    source_field_data_type: Optional[str] = None
    source_field_length: Optional[int] = None
    aggregation: Optional[str] = None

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
        self.lookup_counter = defaultdict(int) 
        print("initial_mapping", initial_mapping_path)
        if initial_mapping_path:
            self.initial_map = self._load_initial_mapping(initial_mapping_path)
        self.initial_map_by_target = {}

        for source_io, records in self.initial_map.items():
            for rec in records:
                tgt = rec.get("target_infoobject_name")
                if tgt and str(tgt).upper() != "NAN":
                    print(rec.get("target_infoobject_name"),"target infoobject name in sttm agent")
                    self.initial_map_by_target[tgt.upper()] = rec
        print("Initial mapping loaded with keys:",dict(self.initial_map))
    BW_TO_DATABRICKS_TYPE_MAP = {
        "CHAR": "STRING",
        "NUMC": "STRING",
        "STRING": "STRING",
        "DATS": "DATE",
        "TIMS": "STRING",
        "DEC": "DECIMAL",
        "CURR": "DECIMAL",
        "QUAN": "DECIMAL",
        "INT1": "INT",
        "INT2": "INT",
        "INT4": "INT",
        "INT8": "BIGINT",
        "FLTP": "DOUBLE",
        "CUKY": "STRING",
        "DATS": "DATE",
        "UNIT": "DECIMAL"
        
}

    # ---------------------------
    # Public API
    # ---------------------------
    def generate_from_column_transformations(
    self,
    column_transformations: List[Dict[str, Any]],
    header_metadata: Dict[str, str],
    routine_context: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
        self.lookup_counter.clear()
        source_table = header_metadata["source_header_name"]
        target_infoobject_name = header_metadata["target_header_name"]

        sttm_rows = []
        sno = 1
        print(column_transformations,"column transformations in sttm generation")
        for col in column_transformations:
            target_io = col.get("target_column")
            initial_record = None
            if target_io:
                initial_record = self.initial_map_by_target.get(target_io.upper())

            # if initial_record:
            #     sttm_row.target_column_description = initial_record.get(
            #         "target_column_description"
            #     )

            #     sttm_row.target_infoobject_data_type = initial_record.get(
            #         "target_infoobject_data_type"
            #     )

            #     sttm_row.target_infoobject_length = initial_record.get(
            #         "target_infoobject_length"
            #     )

            #     sttm_row.source_field_data_type = initial_record.get(
            #         "source_field_data_type"
            #     )

            #     sttm_row.source_field_length = initial_record.get(
            #         "source_field_length"
            #     )

            #     if sttm_row.rule_type == "ROUTINE":
            #         sttm_row.routine_or_formula_logic = initial_record.get(
            #             "rule_context"
            #         )

            #     sttm_row.aggregation = initial_record.get("aggregation")
            # print(sttm_row,"sttm row after initial mapping enrichment")
            mapping_type = col.get("rule_type", "DIRECT").upper()
            expression = col.get("expression")

            # -------------------------------
            # SOURCE FIELD
            # -------------------------------
            source_field = None

            # -------------------------------
            # ROUTINE / FORMULA LOGIC
            # -------------------------------
            routine_or_formula_logic = None
            if mapping_type in ("FORMULA", "ROUTINE"):
                routine_or_formula_logic = expression

            # -------------------------------
            # LOOKUP TABLE (PER COLUMN ✅)
            # -------------------------------
            lookup_tables = []
            print(mapping_type,"mapping type in sttm generation")
            if mapping_type == "ROUTINE":
                lookup_tables = self._extract_lookup_tables_from_abap(
                    col["abap_routine"]
                )
            # initial_mapping = self.initial_map[0].get(source_infoobject_name, [])
            # print("Initial mapping for source_infoobject_name:", source_infoobject_name, initial_mapping)
            # -------------------------------
            # BUILD STTM ROW
            # -------------------------------
            lookup_table_name=",".join(lookup_tables) if lookup_tables else None
            print(lookup_table_name,"lookup table name")
            print(initial_record,"initial record")
            sttm_row = STTMRow(
                sno=sno,

                # TARGET
                target_infoobject_name=target_infoobject_name,
                target_infoobject_column_name=col.get("target_column"),

                # TRANSFORMATION
                target_column_description=initial_record.get("target_column_description") if initial_record else None,
                target_infoobject_data_type=initial_record.get("target_infoobject_data_type") if initial_record else None,
                target_infoobject_length=initial_record.get("target_infoobject_length") if initial_record else None,
                transformation_order=sno,
                transformation_name=f"[{source_table} -> {target_infoobject_name}]",

                # SOURCE
                source_object_name=source_table,
                source_field_description=initial_record.get("source_field_description") if initial_record else None,
                source_field=initial_record.get("source_infoobject_name") if initial_record else None,
                source_field_data_type=initial_record.get("source_field_data_type") if initial_record else None,
                source_field_length=initial_record.get("source_field_length") if initial_record else None,
                aggregation=initial_record.get("aggregation") if initial_record else None,
                # RULE
                rule_type=mapping_type,
                routine_or_formula_logic=routine_or_formula_logic,

                # LOOKUP ✅
                lookup_table_name=",".join(lookup_tables) if lookup_tables else None,
                joining_condition=col.get("joining_condition"),
                filter_condition=col.get("filter_condition"),

                # TRACEABILITY
                transformed_logic=self._append_routines_to_logic(
                    mapping_type,
                    expression,
                    routine_context
                )
            )
            print("Built STTM row:",asdict(sttm_row))
            # sttm_row = self._enrich_from_initial(sttm_row)
            bw_dtype = sttm_row.target_infoobject_data_type
            if isinstance(bw_dtype, str) and bw_dtype.strip():
                sttm_row.target_infoobject_data_type = self.BW_TO_DATABRICKS_TYPE_MAP.get(
                    bw_dtype.strip().upper(),
                    bw_dtype.strip()
                )
            else:
                sttm_row.target_infoobject_data_type = None

            sttm_rows.append(asdict(sttm_row))
            sno += 1

        return sttm_rows


        
    def _append_routines_to_logic(
                self,
                rule_type: str,
                field_expression: Optional[str],
                routine_context: Optional[Dict[str, str]],
            ) -> Optional[str]:

                if rule_type != "ROUTINE":
                    return field_expression

                parts = []
                print(routine_context,"routine context in append routines to logic")
                if routine_context and routine_context.get("start_routine_sql"):
                    print(routine_context.get("start_routine_sql"),"start routine sql")
                    parts.append("-- START ROUTINE")
                    parts.append(routine_context["start_routine_sql"])

                if field_expression:
                    parts.append("-- FIELD ROUTINE")
                    parts.append(field_expression)

                if routine_context and routine_context.get("end_routine_sql"):
                    parts.append("-- END ROUTINE")
                    parts.append(routine_context["end_routine_sql"])

                return "\n\n".join(parts)

    def _load_initial_mapping(self, path: str) -> Dict[str, List[Dict[str, Any]]]:
        import pandas as pd
        from collections import defaultdict

        # ---------- RAW READ ----------
        df_raw = pd.read_csv(path, header=None)

        # ---------- FIND HEADER ROW ----------
        header_index = None
        for idx, val in enumerate(df_raw[0].astype(str)):
            if val.strip().lower() == "source":
                header_index = idx
                break

        if header_index is None:
            raise ValueError("❌ Could not detect STTM header row")

        # ---------- READ WITH HEADER ----------
        df = pd.read_csv(path, skiprows=header_index, header=0)
        df.columns = [c.strip().lower() for c in df.columns]

        # ---------- REQUIRED COLUMNS ----------
        required_cols = [
            "source",
            "infoobject",
            "description",
            "data type",
            "length",
            "rule type",
            "target",
            "infoobject.1",
            "description.1",
            "data type.1",
            "length.1",
            "aggregation",
            "routine/formula",
        ]

        for col in required_cols:
            if col not in df.columns:
                raise ValueError(f"❌ Required column missing in STTM: {col}")
    
        # ---------- BUILD MAPPING (FIXED) ----------
        mapping = defaultdict(list)
        print(df,"initial mapping df")
        for _, row in df.iterrows():
            print(row["aggregation"],"row in sttm mapping")
            source_io = str(row["infoobject"]).strip().upper()
            target_io = str(row["infoobject.1"]).strip().upper()
            record = {
                # -------- SOURCE --------
                "source_field_description": row["description"],
                "source_field_data_type": row["data type"],
                "source_field_length": row["length"],
                'source_infoobject_name': row["infoobject"],
                
                # -------- TARGET --------
                "target_column_description": row["description.1"],
                "target_infoobject_data_type": row["data type.1"],
                "target_infoobject_length": row["length.1"],
                'target_infoobject_name': row["infoobject.1"],

                # -------- RULE --------
                "rule_type": row["rule type"],
                "rule_context": row["routine/formula"],
                "aggregation": row["aggregation"],
            }
            print(record,"record to be added to mapping")
            # ✅ Index by SOURCE InfoObject (APPEND, not overwrite)
            if source_io != "NAN" or  target_io != "NAN":
                mapping[source_io].append(record)
        return dict(mapping)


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
        print("triggering fallback build row",lookup_table_name)
        row = STTMRow(
            sno=sno,
            target_infoobject_name=f"0{target_col.upper()}" if target_col else None,
            target_infoobject_column_name=target_col,
            target_column_description=None,
            target_infoobject_data_type=None,
            target_infoobject_length=None,
            transformation_order=sno,
            transformation_name=rule_type,
            source_object_name=source_obj,
            source_field=source_field,
            source_field_description=None,
            source_field_data_type=None,
            source_field_length=None,
            rule_type=rule_type,
            routine_or_formula_logic=routine_logic,
            lookup_table_name=lookup_table_name,
            joining_condition=joining_condition,
            filter_condition=None,
            transformed_logic=raw_sql,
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

    def _extract_lookup_tables_from_abap(self, abap_code: str) -> List[str]:
        if not abap_code:
            return []

        tables = []
        pattern = re.compile(r"READ\s+TABLE\s+([A-Z0-9_]+)", re.IGNORECASE)

        for match in pattern.finditer(abap_code):
            table = match.group(1).upper()
            if table not in tables:
                tables.append(table)
        print(tables,"lookup tables")
        return tables


    # ---------------------------
    # Enrich a fallback row using initial mapping (if present)
    # ---------------------------

    # def _extract_source_column(self, expression: str) -> Optional[str]:
    #     """
    #     Extract column name from expressions like:
    #     "TABLE".COL AS "ALIAS"
    #     TABLE.COL
    #     COL
    #     """
    #     if not expression:
    #         return None

    #     expr = expression.upper()

    #     # Remove AS alias
    #     if " AS " in expr:
    #         expr = expr.split(" AS ")[0]

    #     # Remove table prefix
    #     if "." in expr:
    #         expr = expr.split(".")[-1]

    #     # Remove quotes
    #     return expr.replace('"', '').strip()
    def _enrich_from_initial(self, fallback: STTMRow) -> STTMRow:
        if not self.initial_map:
            print("❌ [STTM] Initial mapping not loaded")
            return fallback

        # ----------------------------
        # Determine enrichment key
        # ----------------------------
        if fallback.rule_type == "DIRECT" and fallback.source_field:
            raw_key = fallback.source_field
        else:
            raw_key = fallback.target_infoobject_column_name

        if not raw_key:
            print("⚠ No enrichment key available")
            return fallback

        key = raw_key.split(".")[-1].strip().upper()

        print("\n================ STTM ENRICH DEBUG ================")
        print(f"🔍 Lookup key           : {key}")

        rows = self.initial_map.get(key)

        if not rows:
            print("❌ Mapping found        : NO")
            return fallback

        idx = self.lookup_counter[key]

        if idx >= len(rows):
            idx = len(rows) - 1  # safe fallback

        row = rows[idx]
        self.lookup_counter[key] += 1

        print(f"✅ Mapping found        : YES (index {idx})")
        print(fallback,"STTM row before enrichment")
        print(row,"mapping row used for enrichment")
        # -------- SOURCE --------
        fallback.source_field_description = (
            fallback.source_field_description
            or row.get("source_field_description")
        )
        fallback.source_field_data_type = (
            fallback.source_field_data_type
            or row.get("source_field_data_type")
        )
        fallback.source_field_length = (
            fallback.source_field_length
            or self._to_int(row.get("source_field_length"))
        )

        # -------- TARGET --------
        fallback.target_column_description = (
            fallback.target_column_description
            or row.get("target_column_description")
        )
        fallback.target_infoobject_data_type = (
            fallback.target_infoobject_data_type
            or row.get("target_infoobject_data_type")
        )
        fallback.target_infoobject_length = (
            fallback.target_infoobject_length
            or self._to_int(row.get("target_infoobject_length"))
        )

        fallback.aggregation = (
            fallback.aggregation
            or row.get("aggregation")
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

    def write_excel_single(self, sttm_rows: List[Dict[str, Any]], excel_path: str):
        df = pd.DataFrame(sttm_rows)
        df.to_excel(excel_path, sheet_name="STTM", index=False)   