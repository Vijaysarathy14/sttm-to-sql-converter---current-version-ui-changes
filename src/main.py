"""Main entry point for the STTM to SQL conversion system."""

import os
import sys
import logging
import argparse
import json
from datetime import datetime
from typing import Dict, Any, Optional
from dataclasses import asdict
from enum import Enum

sys.path.append(os.path.join(os.path.dirname(__file__), '..'))
from config.config import get_system_config, get_azure_openai_config
from src.agents.orchestrator_agent import OrchestratorAgent
from src.utils.temp_directory_manager import get_output_directory, migrate_legacy_path
from src.utils.azure_blob_log_handler import AzureBlobLogHandler
import atexit
import dotenv
dotenv.load_dotenv()
print("Environment variables loaded from .env file")    
print(os.environ["AZURE_STORAGE_CONNECTION_STRING"])
# Directory where uploaded STTM files will be temporarily stored
UPLOAD_DIR = os.path.join(os.getcwd(), "uploaded_sttm")
os.makedirs(UPLOAD_DIR, exist_ok=True)


IGNORED_SHEET_NAMES = {
    "information",
    "data flow",
    "infoprovider structure",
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
def save_uploaded_file(file_obj, session_id: str) -> str:
    """
    Save uploaded file to a temporary session-specific directory
    """
    session_dir = os.path.join(get_output_directory(), f"session_{session_id}")
    os.makedirs(session_dir, exist_ok=True)

    filename = getattr(file_obj, "filename", f"uploaded_sttm_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
    file_path = os.path.join(session_dir, filename)

    with open(file_path, "wb") as f:
        f.write(file_obj.read())

    return file_path
class CustomJSONEncoder(json.JSONEncoder):
    """Custom JSON encoder to handle dataclasses and enums."""

    def default(self, obj):
        if hasattr(obj, '__dataclass_fields__'):  # Check if it's a dataclass
            result = asdict(obj)
            # Convert enum values to their string representation
            for key, value in result.items():
                if isinstance(value, Enum):
                    result[key] = value.value
            return result
        elif isinstance(obj, Enum):
            return obj.value
        return super().default(obj)

def setup_logging(verbose: bool = False) -> None:
    """Setup logging configuration."""
    log_level = logging.DEBUG if verbose else logging.INFO
    log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'

    # logging.basicConfig(
    #     level=log_level,
    #     format=log_format,
    #     handlers=[
    #         logging.StreamHandler(sys.stdout),
    #         logging.FileHandler(str(get_output_directory() / f'sttm_conversion_{datetime.now().strftime("%Y%m%d_%H%M%S")}.log'))
    #     ]
    # )
    handlers = [
        logging.StreamHandler(sys.stdout),
        # logging.FileHandler(
        #     f'sttm_conversion_{datetime.now().strftime("%Y%m%d_%H%M%S")}.log'
        # ),
    ]

    # Add Azure Blob Storage handler for persistent logs
    try:
        # if azure_log_config.get("enabled", False):
        blobhandler = AzureBlobLogHandler(
                connection_string=os.getenv("AZURE_STORAGE_CONNECTION_STRING"),
                container_name=os.getenv("container_name", "sttm-logs"),
            )
        handlers.append(blobhandler)
        logging.basicConfig(level=log_level, format=log_format, handlers=handlers)
        atexit.register(blobhandler.flush)
        print("Azure Blob Storage logging is enabled.")
        sys.stdout.flush()
        return blobhandler
    except Exception as e:
        logging.basicConfig(level=log_level, format=log_format, handlers=handlers)
        print(f"Could not initialize Azure Blob Storage logging: {e}")

def validate_environment() -> bool:
    """Validate that all required environment variables and dependencies are available."""
    try:
        # Check Azure OpenAI configuration
        config = get_azure_openai_config()
        logging.info("Azure OpenAI configuration validated")

        # Check required libraries
        import sqlglot
        import pandas
        import langgraph
        import langchain_openai

        logging.info("All required libraries are available")
        return True

    except Exception as e:
        logging.error(f"Environment validation failed: {str(e)}")
        return False

def create_sample_sttm(output_path: str) -> str:
    """Create a sample STTM CSV file for testing."""
    import pandas as pd

    sample_data = [
        {
            "target_column": "MATERIAL_ID",
            "mapping_type": "DIRECT",
            "source_table": "MARA",
            "source_column": "MATNR",
            "formula": None,
            "abap_routine": None,
            "description": "Direct mapping of material number"
        },
        {
            "target_column": "MATERIAL_DESC",
            "mapping_type": "FORMULA",
            "source_table": None,
            "source_column": None,
            "formula": "CONCAT(MARA.MATNR, '-', MARA.MTART)",
            "abap_routine": None,
            "description": "Concatenated material description"
        },
        {
            "target_column": "MANUFACTURER",
            "mapping_type": "ROUTINE",
            "source_table": None,
            "source_column": None,
            "formula": None,
            "abap_routine": """
DATA: lv_result TYPE string.
SELECT SINGLE /bic/bwmatmanu
  FROM /bic/pbwmatmanu
  WHERE /bic/bw_eanupc = TRAN_STRUCTURE-zzeanl1
    AND /bic/bwmanuuom = 'BASE'
    AND objvers = 'A'
  INTO lv_result.
RESULT = lv_result.
""",
            "description": "ABAP routine to lookup manufacturer"
        }
    ]

    df = pd.DataFrame(sample_data)
    df.to_csv(output_path, index=False)
    return output_path

def normalize_sttm_paths(sttm_file_path, logger):
    """
    Normalizes --sttm-file input.
    - If the value is a list-like string (e.g., "['a.csv','b.csv']"), convert to list.
    - If a single string, return list with one item.
    """
    if isinstance(sttm_file_path, list):
        return sttm_file_path

    if isinstance(sttm_file_path, str):
        s = sttm_file_path.strip()

        # Detect stringified list
        if s.startswith("[") and s.endswith("]"):
            try:
                import ast
                paths = ast.literal_eval(s)
                if isinstance(paths, list):
                    logger.info(f"[DEBUG] Normalized STTM files list: {paths}")
                    return paths
            except Exception:
                logger.warning("[DEBUG] Failed to parse list-like sttm_file, using raw string")

        return [sttm_file_path]

    return []


def main(uploaded_file=None, session_id=None):
    """
    Main entry point for STTM to SQL conversion system.

    Args:
        uploaded_file: optional file-like object (from frontend upload)
        session_id: optional session id for temporary storage
    """
    parser = argparse.ArgumentParser(
        description="STTM to SQL Conversion System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py --sttm-file sttm_input/sttm.csv
  python main.py --create-sample --output-dir ./test_output
  python main.py --sttm-file sttm_input/sttm.csv --verbose --output-format both
        """
    )

    parser.add_argument("--sttm-file", type=str, help="Path to the STTM CSV/XLS/XLSX file")
    parser.add_argument("--output-dir", type=str, default=None, help="Output directory for generated SQL")
    parser.add_argument("--output-format", choices=["sql", "json", "both"], default="both")
    parser.add_argument("--create-sample", action="store_true", help="Create a sample STTM file")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logging")
    parser.add_argument("--validate-only", action="store_true", help="Only validate the STTM file")

    args = parser.parse_args()
    blobhandler = setup_logging(args.verbose)
    logger = logging.getLogger(__name__)  
    logger.info(f"[DEBUG] Parsed CLI arguments: {args}")
    # Setup logging
    # logger = logging.getLogger(__name__)
    logger.info("Starting STTM to SQL Conversion System")

    # 🔥 DEBUG LOGS
    logger.info(f"[DEBUG] Uploaded_file received: {uploaded_file}")
    logger.info(f"[DEBUG] Session ID received: {session_id}")
    logger.info(f"[DEBUG] CLI argument sttm-file: {args.sttm_file}")

    # Validate environment
    if not validate_environment():
        logger.error("Environment validation failed. Check your configuration.")
        sys.exit(1)

    # Set output directory
    output_dir = args.output_dir or str(get_output_directory())
    logger.info(f"[DEBUG] Output directory resolved to: {output_dir}")

    try:
        # Handle sample creation
        if args.create_sample:
            sample_path = os.path.join(output_dir, "sample_sttm.csv")
            from utils import create_sample_sttm
            create_sample_sttm(sample_path)
            logger.info(f"Sample STTM file created at: {sample_path}")
            if not args.sttm_files:
                args.sttm_files = sample_path
                logger.info("Using created sample file for processing")

        # Determine STTM file source
        if uploaded_file and session_id:
            logger.info("[DEBUG] Using uploaded file path flow...")
            logger.info(f"[DEBUG] Uploaded file object: {uploaded_file}")
            logger.info(f"[DEBUG] Uploaded file name: {getattr(uploaded_file, 'filename', None)}")

            sttm_file_path = save_uploaded_file(uploaded_file, session_id)
            logger.info(f"[DEBUG] After saving upload, STTM file path = {sttm_file_path}")

        elif args.sttm_file:
            logger.info("[DEBUG] Using CLI path for STTM file")
            sttm_file_path = args.sttm_file

        else:
            logger.error("[DEBUG] No STTM source provided, both uploaded_file and args.sttm_file missing")
            logger.error("No STTM file provided. Use --sttm-file or upload via frontend")
            sys.exit(1)

        logger.info(f"[DEBUG] Final STTM file path: {sttm_file_path}")


# Normalize path(s)
        # Normalize STTM paths
        sttm_files = normalize_sttm_paths(sttm_file_path, logger)

        valid_paths = []
        for path in sttm_files:
            if os.path.exists(path):
                logger.info(f"[DEBUG] File exists: {path}, size={os.path.getsize(path)} bytes")
                valid_paths.append(path)
            else:
                logger.error(f"[DEBUG] File NOT found: {path}")

        if not valid_paths:
            logger.error("No valid STTM files found. Exiting.")
            sys.exit(1)

        # Preserve backward compatibility
        if len(valid_paths) == 1:
            sttm_file_path = valid_paths[0]
        else:
            sttm_file_path = valid_paths

        # 🚨 FIX: Ensure iterable is always a list
        if isinstance(sttm_file_path, str):
            sttm_file_path = [sttm_file_path]

        # Initialize orchestrator
        logger.info("Initializing STTM Orchestrator")
        orchestrator = OrchestratorAgent()
        print("orchess", orchestrator.get_state().__dict__)

        # Determine file extension(s)
        if isinstance(sttm_file_path, list):
            file_exts = [os.path.splitext(p)[1].lower() for p in sttm_file_path]
            logger.info(f"[DEBUG] Multiple STTM file types detected: {file_exts}")
        else:
            file_exts = [os.path.splitext(sttm_file_path)[1].lower()]
            logger.info(f"[DEBUG] Single STTM file type detected: {file_exts}")

        allowed_exts = [".csv", ".xlsx", ".xls"]

        for ext in file_exts:
            if ext not in allowed_exts:
                logger.error(f"[DEBUG] Unsupported file extension: {ext}")
                logger.error(f"Unsupported STTM file format {ext}. Allowed: CSV, XLSX, XLS")
                sys.exit(1)

        file_ext = file_exts[0]
        logger.info(f"[DEBUG] Primary extracted file extension: {file_ext}")
        file_type = file_ext.replace(".", "")

        input_data = {
            "sttm_path": sttm_file_path,
            "file_type": file_type
        }

        logger.info(f"[DEBUG] Input data sent to Orchestrator: {input_data}")

        if args.validate_only:
            logger.info("Validation-only mode not yet implemented")
            sys.exit(0)

        # Execute conversion
        logger.info("[DEBUG] Calling orchestrator.process() ...")
        all_results = {}

        # for sttm_file in sttm_file_path:
        #     sheet_name = os.path.splitext(os.path.basename(sttm_file))[0]

        #     input_data = {"sttm_path": sttm_file,"sheet_name": sheet_name }
        #     sheet_result = orchestrator.process(input_data)

        #     all_results[sheet_name] = sheet_result
        for sttm_file in sttm_file_path:
            sheet_name = os.path.splitext(os.path.basename(sttm_file))[0]

            #  Ignore non-transformation sheets
            if sheet_name.strip().lower() in IGNORED_SHEET_NAMES:
                logger.info(f"📄 Capturing non-transformation sheet as-is: {sheet_name}")

                result = {
                    "success": True,
                    "sheet_name": sheet_name,
                    "status": "non_transformation",
                    "raw_sheet_path": sttm_file,
                    "sttm_rows": None,
                    "sql_snippets": [],
                    "consolidated_sql": None,
                }

                # ✅ keep only in all_results
                all_results[sheet_name] = result

                continue




            logger.info(f" Processing transformation sheet: {sheet_name}")

            input_data = {
                "sttm_path": sttm_file,
                "sheet_name": sheet_name
            }

            sheet_result = orchestrator.process(input_data)
            all_results[sheet_name] = sheet_result
            logger.info(f"[DEBUG] Orchestrator result for {sheet_name}: {sheet_result}")
            logger.info(f"[DEBUG] Orchestrator result keys: {list(sheet_result.keys())}")

        logger.info(f"[DEBUG] All results collected: {all_results}")

        if all_results and all(all_results.values()):
            logger.info("STTM conversion completed successfully")

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_filename = f"sttm_conversion_{timestamp}"

        # Save SQL
        if args.output_format in ["sql", "both"]:
            sql_path = os.path.join(output_dir, f"{base_filename}.sql")

            with open(sql_path, "w", encoding="utf-8") as f:
                for sheet_name, sheet_result in all_results.items():
                    if not sheet_result.get("success"):
                        continue

                    f.write(f"-- =====================================\n")
                    f.write(f"-- Sheet: {sheet_name}\n")
                    f.write(f"-- =====================================\n\n")
                    consolidated_sql = sheet_result.get("consolidated_sql")
                    if consolidated_sql:
                        f.write(consolidated_sql)
                        f.write("\n\n")
                    else:
                        logger.info(
                            f"Skipping SQL write for non-transformation sheet: {sheet_name}"
                        )
                    f.write("\n\n")

            logger.info(f"SQL script saved to: {sql_path}")

        # Save JSON
        if args.output_format in ["json", "both"]:
            json_path = os.path.join(output_dir, f"{base_filename}.json")

            output_data = {
                "success": True,
                "timestamp": datetime.now().isoformat(),
                "input_file": sttm_file_path,
                "results": all_results,
                "orchestrator_state": orchestrator.get_state().__dict__
            }

            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(
                    output_data,
                    f,
                    indent=2,
                    ensure_ascii=False,
                    cls=CustomJSONEncoder
                )

            logger.info(f"JSON output saved to: {json_path}")
        else:
            error_msg = all_results.get("error", "Unknown error")
            logger.error(f"STTM conversion failed: {error_msg}")

            error_report_path = os.path.join(output_dir, f"error_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
            error_data = {
                "success": False,
                "timestamp": datetime.now().isoformat(),
                "input_file": sttm_file_path,
                "error": error_msg,
                "orchestrator_state": orchestrator.get_state().__dict__
            }
            with open(error_report_path, "w", encoding="utf-8") as f:
                json.dump(error_data, f, indent=2, ensure_ascii=False, cls=CustomJSONEncoder)
            print(f"Error report saved to: {error_report_path}")
            sys.exit(1)

    except Exception as e:
        logger.exception(f"[DEBUG] Unexpected error: {str(e)}")
        sys.exit(1)

    finally:
        blobhandler.flush()




if __name__ == "__main__":
    main()