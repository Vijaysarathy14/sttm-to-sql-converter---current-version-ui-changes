#!/usr/bin/env python3
"""
Flask backend server that integrates the STTM to SQL conversion system with the frontend.
Handles file uploads, processing, archiving, and real-time log streaming.
"""

import os
import sys
import pandas as pd
import json
import uuid
from sqlglot import logger
import shutil
import logging
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from werkzeug.utils import secure_filename
from fastapi.responses import FileResponse
import threading
import tempfile
import time
# Add the src directory to the path to import our agents

# Project root = /app inside Docker
project_root = Path(__file__).parent.parent.resolve()
sys.path.insert(0, str(project_root))


# Import temporary directory manager
from src.utils.temp_directory_manager import (
    get_temp_directory,
    get_output_directory,
    get_abap_inputs_directory,
)

app = Flask(__name__)
# CORS(
#     app,
#     resources={r"/*": {"origins": "*"}},   # APPLY CORS TO ALL ROUTES
#     supports_credentials=True,
#     methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
#     allow_headers=["Content-Type", "Authorization"]
# )
CORS(app, origins=[
    'https://sttm-to-sql-frontendapp-eyfceuezfedjh5ev.eastus2-01.azurewebsites.net'
], methods=['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'],
   allow_headers=['Content-Type', 'Authorization'])


# Configuration
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16MB max file size
UPLOAD_FOLDER = get_temp_directory("uploads")
ARCHIVE_FOLDER = get_temp_directory("archive")
OUTPUT_FOLDER = get_output_directory()
ABAP_INPUTS_FOLDER = get_abap_inputs_directory()

# Directories are automatically created by the temp directory manager

# Global variables for tracking processing state
active_sessions = {}
log_streams = {}


class ProcessingSession:
    """Manages a processing session with real-time logging."""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.status = "initialized"
        self.logs = []
        self.error = None
        self.result = None
        self.start_time = datetime.now()
        self.sttm_file = None
        self.abap_files = []
        self.original_sttm_excel = None
        self.execution_order = []
        self.invoke_llm = None   # ✅ ADD THIS


    def add_log(self, message: str, level: str = "INFO"):
        """Add a log entry with timestamp."""
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "level": level,
            "message": message,
        }
        self.logs.append(log_entry)

    def set_status(self, status: str):
        """Update session status."""
        self.status = status
        self.add_log(f"Status changed to: {status}")


def get_timestamp():
    """Get current timestamp for file archiving."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def archive_file(file_path: Path, original_name: str) -> Path:
    """Archive a file with timestamp in the archive directory."""
    timestamp = get_timestamp()
    name, ext = os.path.splitext(original_name)
    archived_name = f"{name}_{timestamp}{ext}"
    archived_path = ARCHIVE_FOLDER / archived_name
    shutil.copy2(file_path, archived_path)
    return archived_path


@app.route("/health", methods=["GET", "OPTIONS"])
def health_check():
    """Health check endpoint."""
    if request.method == "OPTIONS":
        # Handle preflight request
        response = jsonify({})
        response.headers.add("Access-Control-Allow-Origin", "*")
        response.headers.add(
            "Access-Control-Allow-Headers", "Content-Type,Authorization"
        )
        response.headers.add(
            "Access-Control-Allow-Methods", "GET,POST,PUT,DELETE,OPTIONS"
        )
        return response

    return jsonify({"status": "healthy", "timestamp": datetime.now().isoformat()})


@app.route("/start-session", methods=["POST"])
def start_session():
    """Initialize a new processing session."""
    session_id = str(uuid.uuid4())
    session = ProcessingSession(session_id)
    active_sessions[session_id] = session
    log_streams[session_id] = []

    session.add_log("Processing session initialized")

    return jsonify({"session_id": session_id, "status": "initialized"})

IGNORED_SHEET_NAMES = {
    "information",
    "data flow",
    "infoprovider structure",
    "Infoproviders Structure",
    "Infoproviders_Structure",
    "datasource structure",
    "lookups",
    "Informations",
    "dataflow",
    "infoprovider",
    "info provider",
    "datasource",
    "data source",
    "lookup",
}
@app.route("/upload-sttm", methods=["POST"])
def upload_sttm():
    ALLOWED_EXT = (".xlsx", ".xls", ".csv")
    session_id = request.form.get("session_id")

    if not session_id or session_id not in active_sessions:
        return jsonify({"error": "Invalid session ID"}), 400

    session = active_sessions[session_id]

    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    filename = secure_filename(file.filename)
    if not filename.lower().endswith(ALLOWED_EXT):
        return jsonify({"error": "Only Excel files are allowed (.xlsx, .xls)"}), 400

    try:
        excel_path = Path(UPLOAD_FOLDER) / f"{session_id}_sttm{Path(filename).suffix}"
        file.save(excel_path)

        # 🔥 Preserve original Excel (required for diagrams)
        session.original_sttm_excel = str(excel_path)

        archived_path = archive_file(excel_path, filename)

        # ⚠️ pandas ONLY for deciding transformation sheets
        df_dict = pd.read_excel(excel_path, sheet_name=None)

        extracted_csv_paths = []

        for sheet_name, df in df_dict.items():
            normalized = sheet_name.strip().lower()

            safe_sheet = "".join(
                c if (c.isalnum() or c in ("_", "-")) else "_" for c in sheet_name
            ).strip() or "sheet"

            # 🚫 NON-TRANSFORMATION → DO NOTHING (NO CSV)
            if normalized in IGNORED_SHEET_NAMES:
                session.add_log(
                    f"Preserved non-transformation sheet as-is: {sheet_name}"
                )
                csv_filename = f"{safe_sheet}.xlsx"
            else:
                csv_filename = f"{safe_sheet}.csv"
            csv_path = Path(UPLOAD_FOLDER) / csv_filename

            df.to_csv(csv_path, index=False)

            extracted_csv_paths.append(str(csv_path))
            session.add_log(f"Extracted transformation sheet -> CSV: {csv_filename}")

        session.sttm_files = extracted_csv_paths

        return jsonify({
            "success": True,
            "message": f"STTM workbook uploaded. {len(extracted_csv_paths)} transformation sheet(s) extracted.",
            "archived_as": archived_path.name,
            "extracted_files": [Path(p).name for p in extracted_csv_paths],
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500

   
@app.route("/upload-abap", methods=["POST"])
def upload_abap():
    """Upload ABAP files."""
    session_id = request.form.get("session_id")
    if not session_id or session_id not in active_sessions:
        return jsonify({"error": "Invalid session ID"}), 400

    session = active_sessions[session_id]

    if "files" not in request.files:
        return jsonify({"error": "No files provided"}), 400

    files = request.files.getlist("files")
    uploaded_files = []

    try:
        for file in files:
            if file.filename and (
                file.filename.lower().endswith(".abap")
                or file.filename.lower().endswith(".txt")
            ):
                filename = secure_filename(file.filename)
                file_path = UPLOAD_FOLDER / f"{session_id}_{filename}"
                file.save(file_path)

                # Archive the file
                archived_path = archive_file(file_path, filename)

                # Also copy to abap_inputs directory for processing
                abap_dest = ABAP_INPUTS_FOLDER / filename
                shutil.copy2(file_path, abap_dest)

                session.abap_files.append(str(file_path))
                uploaded_files.append(filename)
                session.add_log(f"ABAP file uploaded: {filename}")
                session.add_log(f"File archived as: {archived_path.name}")

        return jsonify(
            {
                "success": True,
                "message": f"Uploaded {len(uploaded_files)} ABAP files",
                "files": uploaded_files,
            }
        )

    except Exception as e:
        session.add_log(f"Error uploading ABAP files: {str(e)}", "ERROR")
        return jsonify({"error": f"Failed to upload files: {str(e)}"}), 500

# @app.route("/update-transformations", methods=["POST", "OPTIONS"])
# def update_transformations():
#     # --- HANDLE CORS PREFLIGHT ---
#     if request.method == "OPTIONS":
#         return jsonify({"status": "ok"}), 200
#     data = request.get_json()
#     session_id = data.get("session_id")
#     sheet_name = data.get("sheet_name")
#     updated_ui_snippets = data.get("transformations")

#     if session_id not in active_sessions:
#         return jsonify({"error": "Session not found"}), 404

#     session = active_sessions[session_id]
    
#     try:
#         # 1. Map UI objects back to the format the SQLConsolidator expects
#         from src.core.models import MappingType
#         formatted_snippets = []
#         for ts in updated_ui_snippets:
#             formatted_snippets.append({
#                 "column_name": ts.get("columnName"),
#                 "sql_expression": ts.get("expression"),
#                 "mapping_type": ts.get("mappingType"),
#                 "dependencies": ts.get("dependencies", []),
#                 "source_table": ts.get("sourceName", "SOURCE_TABLE")
#             })

#         # 2. Instantiate the Consolidator directly
#         from src.agents.sql_consolidator_agent_v2 import SQLConsolidatorAgentV2
#         consolidator = SQLConsolidatorAgentV2()
        
#         # 3. Re-run consolidation
#         consolidation_input = {
#             "sql_snippets": formatted_snippets,
#             "source_tables": [formatted_snippets[0].get("source_table")] if formatted_snippets else ["SOURCE_TABLE"],
#             "target_table": "TARGET_TABLE"
#         }
        
#         result = consolidator.process(consolidation_input)
        
#         if result["success"]:
#             new_sql = result["consolidated_sql"]
            
#             # 4. Update the session state so subsequent downloads/views are correct
#             # We update the specific sheet's result inside the orchestrator state
#             if "orchestrator_state" in session.result["json_content"]:
#                 results = session.result["json_content"]["orchestrator_state"]["results"]
#                 if sheet_name in results:
#                     results[sheet_name]["consolidated_sql"] = new_sql
#                     results[sheet_name]["sql_snippets"] = formatted_snippets

#             return jsonify({
#                 "success": True,
#                 "consolidated_sql": new_sql
#             })
#         else:
#             return jsonify({"success": False, "error": result.get("error")}), 500

#     except Exception as e:
#         return jsonify({"error": str(e)}), 500
    

@app.route("/update-transformations", methods=["POST", "OPTIONS"])
def update_transformations():
    if request.method == "OPTIONS":
        return jsonify({"status": "ok"}), 200

    data = request.get_json()
    session_id = data.get("session_id")
    sheet_name = data.get("sheet_name")
    ui_transformations = data.get("transformations", [])

    if session_id not in active_sessions:
        return jsonify({"error": f"Session {session_id} not found. Memory might have been cleared."}), 404

    session = active_sessions[session_id]

    try:
        # 1. Format snippets for the Agent
        formatted_snippets = []
        for item in ui_transformations:
            formatted_snippets.append({
                "column_name": item.get("columnName"),
                "sql_expression": item.get("expression"),
                "mapping_type": item.get("mappingType"),
                "dependencies": item.get("dependencies", []),
                "source_table": item.get("sourceName")
            })

        # 2. Run Consolidation
        from src.agents.sql_consolidator_agent_v2 import SQLConsolidatorAgentV2
        consolidator = SQLConsolidatorAgentV2()
        
        consolidation_input = {
            "sql_snippets": formatted_snippets,
            "source_tables": [formatted_snippets[0].get("source_table")] if formatted_snippets else ["SOURCE_TABLE"],
            "target_table": "TARGET_TABLE"
        }

        result = consolidator.process(consolidation_input)
        if result["success"]:
            new_sql = result["consolidated_sql"]
            column_transformations = result.get("column_transformations", [])
            if not column_transformations:
                raise ValueError("No column_transformations returned from consolidator")
            if session.result:
                # 1. Access the original state to get the CLEAN names used in the first run
                res_data = session.result.get("json_content", {})
                print("🔥 DEBUG: res_data keys =", res_data)
                orch_state = res_data.get("orchestrator_state", {})
                print("🔥 DEBUG: orch_state =", orch_state)
                initial_sttm_path = res_data.get("input_file")

                if isinstance(initial_sttm_path, list):
                    initial_sttm_path = initial_sttm_path[0] if initial_sttm_path else None

                print("🔥 DEBUG: normalized initial_sttm_path =", initial_sttm_path)
                # 2. Derive headers dynamically from the previous successful run
                # This ensures [Source -> Target] stays consistent without UUIDs
                target_header = orch_state.get("target_table", "TARGET_TABLE")
                
                # We use the sheet_name from the UI but clean it slightly 
                # or pull the 'source_table' from the first mapping row
                source_header = sheet_name.replace(".csv", "")
                if "_" in source_header and "-" in source_header.split("_")[0]:
                    # This removes the UUID '722f8a16...' part if it exists
                    source_header = "_".join(source_header.split("_")[1:])

                # 3. Call the agent with the Dynamic Headers
                from src.agents.sttm_agent_v1 import STTMGeneratingAgentFull
                sttm_agent = STTMGeneratingAgentFull(
    initial_mapping_path=initial_sttm_path
)
                
                new_sttm_rows = sttm_agent.generate_from_column_transformations(
                    column_transformations=column_transformations,
                    header_metadata={
                        "source_header_name": source_header,
                        "target_header_name": target_header
                    }
                )

                # --- 4. OVERWRITE THE EXCEL FILE ON DISK ---
                normalized_sheet = sheet_name.replace(".csv", "").strip()
                orch_results = orch_state.get("results", {})
                
                found_path = None
                for file_name, file_result in orch_results.items():
                    excel_outputs = file_result.get("excel_outputs", {})
                    if normalized_sheet in excel_outputs:
                        found_path = excel_outputs[normalized_sheet]
                        file_result["sttm_rows"] = new_sttm_rows
                        file_result["consolidated_sql"] = new_sql
                        break
                
                if found_path and os.path.exists(found_path):
                    sttm_agent.write_excel_single(new_sttm_rows, found_path)
                else:
                    logging.warning(f"⚠️ Could not find Excel path for {normalized_sheet} to refresh")    

            return jsonify({"success": True, "consolidated_sql": new_sql})

    except Exception as e:
        print(f" Error in update_transformations: {str(e)}")
        return jsonify({"error": str(e)}), 500    

        
@app.route("/download_excel/<session_id>/<sheet_name>", methods=["GET"])
def download_excel(session_id, sheet_name):
    """
    Download the STTM Excel for a specific sheet of a session.
    Supports multiple sheets stored in excel_outputs per file.
    """

    if session_id not in active_sessions:
        return jsonify({"error": "Session not found"}), 404

    session = active_sessions[session_id]

    if session.status != "completed" or not session.result:
        return jsonify({"error": "Processing not completed"}), 400

    # 🔥 Traverse the correct nesting to collect all Excel outputs
    json_content = session.result.get("json_content", {})
    orchestrator_results = (
        json_content.get("orchestrator_state", {}).get("results", {})
    )
    all_results = json_content.get("results", {})


    excel_outputs = {}
    print("🔥 DEBUG: orchestrator_results =", orchestrator_results)
    for file_name, file_result in orchestrator_results.items():
        print(file_result,"file_result in download excel")
        file_excels = file_result.get("excel_outputs", {})
        if file_excels:
            excel_outputs.update(file_excels)

    # Normalize sheet name (strip CSV extension if present)
    normalized_sheet = sheet_name.replace(".csv", "").strip()

    logging.info(f"📥 Requested sheet: {sheet_name}")
    logging.info(f"📥 Normalized sheet: {normalized_sheet}")
    logging.info(f"📦 Available excel sheets: {list(excel_outputs.keys())}")


    if normalized_sheet not in excel_outputs:
        return jsonify({
            "error": f"No Excel found for sheet '{normalized_sheet}'",
            "available_sheets": list(excel_outputs.keys())
        }), 404

    excel_path = excel_outputs[normalized_sheet]

    if not os.path.exists(excel_path):
        return jsonify({
            "error": "Excel file missing on disk",
            "path": excel_path
        }), 404

    logging.info(f"📤 Sending Excel file: {excel_path}")
    return send_file(
        excel_path,
        as_attachment=True,
        download_name=f"{normalized_sheet}_sttm.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

from openpyxl import load_workbook, Workbook
import os
import tempfile
from flask import send_file, jsonify

@app.route("/download_excel_workbook/<session_id>", methods=["GET"])
def download_excel_workbook(session_id):
    if session_id not in active_sessions:
        return jsonify({"error": "Session not found"}), 404
    from src.agents.consolidate_sql_sheets import ConsolidatedSheetAgent
    session = active_sessions[session_id]
    if session.status != "completed" or not session.result:
        return jsonify({"error": "Processing not completed"}), 400

    json_content = session.result.get("json_content", {})
    orchestrator_results = json_content.get("orchestrator_state", {}).get("results", {})

    
    # =====================================================
    # 1️⃣ LOAD ORIGINAL EXCEL (for diagrams & ignored sheets)
    # =====================================================
    consolidated_wb = load_workbook(session.original_sttm_excel)

    # =====================================================
    # 2️⃣ REMOVE ORIGINAL TRANSFORMATION SHEETS
    # =====================================================
    for sheet_name in list(consolidated_wb.sheetnames):
        normalized = sheet_name.strip().lower()
        if normalized not in IGNORED_SHEET_NAMES:
            consolidated_wb.remove(consolidated_wb[sheet_name])

    # =====================================================
    # 3️⃣ ADD GENERATED TRANSFORMATION STTM SHEETS
    # =====================================================
    for _, file_result in orchestrator_results.items():
        excel_outputs = file_result.get("excel_outputs", {})

        for _, excel_path in excel_outputs.items():

            if not os.path.exists(excel_path):
                continue

            src_wb = load_workbook(excel_path)
            src_ws = src_wb.active

            sheet_name = os.path.basename(excel_path).replace("_sttm.xlsx", "")[:31]
            tgt_ws = consolidated_wb.create_sheet(title=sheet_name)

            # Copy cell values
            for row in src_ws.iter_rows():
                for cell in row:
                    tgt_ws[cell.coordinate].value = cell.value

            # Preserve merged cells
            for merged in src_ws.merged_cells.ranges:
                tgt_ws.merge_cells(str(merged))

    # =====================================================
    # 4️⃣ SAVE TEMP WORKBOOK BEFORE CONSOLIDATION
    # =====================================================
    temp_path = os.path.join(
        tempfile.gettempdir(),
        f"{session_id}_ALL_STTM.xlsx"
    )

    consolidated_wb.save(temp_path)

    # =====================================================
    # 5️⃣ RUN CONSOLIDATED SHEET AGENT (FINAL STEP)
    # =====================================================
    execution_order = session.execution_order

    if not execution_order:
        return jsonify({"error": "Execution order not set"}), 400

    try:
        print("🔥 Running ConsolidatedSheetAgent before download")
        print(temp_path,"temp path in download excel")
        print(execution_order,"execution order in download excel")

        from src.services.llm_service import llm_service
        print("🔥 llm_service in download_excel_workbook:", llm_service)
        
        consolidator = ConsolidatedSheetAgent(
            excel_path=temp_path,
            execution_order=execution_order,
            invoke_llm=llm_service.invoke
        )

        consolidator.generate_consolidated_sheet()

        print("✅ Consolidated sheet generated successfully")

    except Exception as e:
        print(f"❌ Consolidation failed: {e}")
        return jsonify({"error": f"Consolidation failed: {str(e)}"}), 500

    # =====================================================
    # 6️⃣ RETURN FINAL FILE
    # =====================================================
    return send_file(
        temp_path,
        as_attachment=True,
        download_name="STTM_All.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )



def run_main_py(session: ProcessingSession):
    """Run the main.py processing in a separate thread with real-time logging."""
    try:
        session.set_status("processing")
        session.add_log("Starting STTM to SQL conversion system")

        # Prepare command to run main.py
        main_py_path = project_root / "src" / "main.py"
        sttm_file_path = session.sttm_files

        cmd = [
            sys.executable,
            str(main_py_path),
            "--sttm-file",
            str(sttm_file_path),
            "--output-dir",
            str(OUTPUT_FOLDER),
        ]

        session.add_log(f"Executing command: {' '.join(cmd)}")

        # Run the command and capture output
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            universal_newlines=True,
        )

        # Read output line by line and add to logs
        while True:
            output = process.stdout.readline()
            if output == "" and process.poll() is not None:
                break
            if output:
                print(output.strip())
                session.add_log(output.strip())

        return_code = process.poll()

        if return_code == 0:
            session.set_status("completed")
            session.add_log("Processing completed successfully")

            # Find the generated output files
            output_files = list(OUTPUT_FOLDER.glob("sttm_conversion_*.sql"))
            json_files = list(OUTPUT_FOLDER.glob("sttm_conversion_*.json"))

            if output_files and json_files:
                # Get the most recent files
                latest_sql = max(output_files, key=os.path.getctime)
                latest_json = max(json_files, key=os.path.getctime)

                # Read the results
                with open(latest_sql, "r") as f:
                    sql_content = f.read()

                with open(latest_json, "r") as f:
                    json_content = json.load(f)

                session.result = {
                    "sql_file": str(latest_sql),
                    "json_file": str(latest_json),
                    "sql_content": sql_content,
                    "json_content": json_content,
                }

                # Archive output files with timestamp
                try:
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

                    # Archive SQL file
                    sql_archived_path = (
                        ARCHIVE_FOLDER / f"{timestamp}_{latest_sql.name}"
                    )
                    shutil.move(str(latest_sql), str(sql_archived_path))
                    session.add_log(f"SQL file archived: {sql_archived_path.name}")

                    # Archive JSON file
                    json_archived_path = (
                        ARCHIVE_FOLDER / f"{timestamp}_{latest_json.name}"
                    )
                    shutil.move(str(latest_json), str(json_archived_path))
                    session.add_log(f"JSON file archived: {json_archived_path.name}")

                    # Update result paths to archived locations
                    session.result["sql_file"] = str(sql_archived_path)
                    session.result["json_file"] = str(json_archived_path)

                except Exception as archive_error:
                    session.add_log(
                        f"Warning: Failed to archive output files: {str(archive_error)}",
                        "WARNING",
                    )

                session.add_log("Results processed and ready for display")
            else:
                session.add_log(f"Warning: No output files found in {OUTPUT_FOLDER}", "WARNING")
        else:
            session.set_status("failed")
            session.add_log(f"Process failed with return code: {return_code}", "ERROR")

    except Exception as e:
        session.set_status("failed")
        session.add_log(f"Processing error: {str(e)}", "ERROR")
        session.error = str(e)


from flask import request, jsonify
import threading

@app.route("/process", methods=["POST"])
def process_files():
    data = request.get_json()
    print("🟦 /process called with data:", data)

    session_id = data.get("session_id")
    print("🟦 Extracted session_id:", session_id)

    if not session_id or session_id not in active_sessions:
        print("❌ Invalid session ID:", session_id)
        return jsonify({"error": "Invalid session ID"}), 400

    session = active_sessions[session_id]

    # Log session details
    msg = f"🔍 BEFORE PROCESS — Session state: {session.__dict__}"
    print(msg)
    session.logs.append(msg)

    # If needed, check sttm_files presence
    # if not getattr(session, "sttm_files", None):
    #     err = "❌ No STTM file uploaded"
    #     print(err)
    #     session.logs.append(err)
    #     return jsonify({"error": err}), 400

    # Log thread start
    msg = "🚀 Starting background thread for run_main_py"
    print(msg)
    session.logs.append(msg)

    threading.Thread(
        target=run_main_py,
        args=(session,),
        daemon=True
    ).start()

    return jsonify({
        "success": True,
        "message": "Processing started",
        "session_id": session_id
    })


@app.route("/status/<session_id>", methods=["GET"])
def get_status(session_id):
    """Get the current status and logs for a session."""

    print(f"🟩 /status called for session_id={session_id}")

    if session_id not in active_sessions:
        print("❌ Session ID not found:", session_id)
        return jsonify({"error": "Session not found"}), 404

    session = active_sessions[session_id]

    msg = f"📄 STATUS — {session.status}, error={session.error}"
    print(msg)
    session.logs.append(msg)

    return jsonify({
        "session_id": session_id,
        "status": session.status,
        "logs": session.logs,
        "error": session.error,
        "has_result": session.result is not None,
    })

# @app.route("/status/<session_id>", methods=["GET"])
# def get_status(session_id):
#     """Get the current status and logs for a session."""
#     if session_id not in active_sessions:
#         return jsonify({"error": "Session not found"}), 404

#     session = active_sessions[session_id]

#     return jsonify(
#         {
#             "session_id": session_id,
#             "status": session.status,
#             "logs": session.logs,
#             "error": session.error,
#             "has_result": session.result is not None,
#         }
#     )


@app.route("/logs/<session_id>", methods=["GET"])
def get_logs(session_id):
    """Get real-time logs for a session."""
    if session_id not in active_sessions:
        return jsonify({"error": "Session not found"}), 404

    session = active_sessions[session_id]
    since = request.args.get("since", type=int, default=0)

    # Return logs since the specified index
    new_logs = session.logs[since:] if since < len(session.logs) else []

    return jsonify(
        {"logs": new_logs, "total_count": len(session.logs), "status": session.status}
    )


@app.route("/set-execution-order", methods=["POST"])
def set_execution_order():

    data = request.get_json()
    session_id = data.get("session_id")
    execution_order = data.get("execution_order", [])

    if session_id not in active_sessions:
        return jsonify({"error": "Session not found"}), 404

    active_sessions[session_id].execution_order = execution_order

    print("🔥 Execution order received:", execution_order)

    return jsonify({"success": True})


@app.route("/result/<session_id>", methods=["GET"])
def get_result(session_id):
    """Get the processing result for a session."""

    if session_id not in active_sessions:
        logging.error(f"❌ Session not found: {session_id}")
        return jsonify({"error": "Session not found"}), 404

    session = active_sessions[session_id]

    if session.status != "completed" or not session.result:
        logging.warning(f"⚠️ Processing not completed or no results available for session {session_id}")
        return jsonify({"error": "Processing not completed or no results available"}), 400

    logging.info(f"🔥 DEBUG: Inside /result endpoint, session_id: {session_id}")
    print(session.result)  # keep for console debugging

    json_content = session.result.get("json_content", {})

    # --- Prepare column transformations grouped by sheet/file ---
    column_transformations = {}
    sql_outputs = {}
    excel_outputs = {}
    orchestrator_results = json_content.get("orchestrator_state", {}).get("results") or {}
    logging.info(f"📦 Orchestrator results keys: {list(orchestrator_results.keys())}")

    for file_name, file_result in orchestrator_results.items():
        snippets = file_result.get("sql_snippets", [])
        logging.info(f"📝 Processing {len(snippets)} sql_snippets for file: {file_name}")
        excel_outputs[file_name] = file_result.get("excel_outputs", {})
        column_transformations[file_name] = [
            {
                "columnName": snippet.get("column_name", ""),
                "expression": snippet.get("sql_expression", ""),
                "mappingType": snippet.get("mapping_type", ""),
                "dependencies": snippet.get("dependencies", [])
            }
            for snippet in snippets
        ]

        sql_outputs[file_name] = file_result.get("consolidated_sql", "")

    processing_time = (datetime.now() - session.start_time).total_seconds() if hasattr(session, "start_time") else None

    return jsonify({
        "success": True,
        "column_transformations": column_transformations,  # grouped by sheet/file
        "sql_outputs": sql_outputs,  # consolidated SQL per sheet/file
        "full_json": json_content,
        "excel_outputs": excel_outputs, 
        "processing_time": processing_time
    })


@app.route("/download-sql/<session_id>", methods=["GET"])
def download_sql(session_id):
    """Download the generated SQL file."""
    if session_id not in active_sessions:
        return jsonify({"error": "Session not found"}), 404

    session = active_sessions[session_id]

    if session.status != "completed" or not session.result:
        return jsonify({"error": "Processing not completed"}), 400

    return send_file(
        session.result["sql_file"],
        as_attachment=True,
        download_name=f"sttm_conversion_{get_timestamp()}.sql",
    )


@app.route("/cleanup/<session_id>", methods=["POST"])
def cleanup_session(session_id):
    """Clean up a processing session."""
    if session_id in active_sessions:
        session = active_sessions[session_id]

        # Clean up temporary files
        try:
            if session.sttm_files and os.path.exists(session.sttm_files):
                os.remove(session.sttm_files)

            for abap_file in session.abap_files:
                if os.path.exists(abap_file):
                    os.remove(abap_file)

            # Remove from active sessions
            del active_sessions[session_id]
            if session_id in log_streams:
                del log_streams[session_id]

        except Exception as e:
            print(f"Error during cleanup: {e}")

    return jsonify({"success": True, "message": "Session cleaned up"})


if __name__ == "__main__":
    # Set up logging
    logging.basicConfig(level=logging.INFO)

    print("Starting STTM to SQL Converter Backend Server...")
    print(f"Upload folder: {UPLOAD_FOLDER}")
    print(f"Archive folder: {ARCHIVE_FOLDER}")
    print(f"Output folder: {OUTPUT_FOLDER}")

port = int(os.environ.get("PORT", 5715))
app.run(host="0.0.0.0", port=port, debug=True, threaded=True, use_reloader=False)
