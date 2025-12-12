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

def main():
    # logger.info(f"Current working directory: {os.getcwd()}")
    # logger.info(f"Output directory resolved to: {output_dir}")
    """Main entry point for the STTM to SQL conversion system."""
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

    parser.add_argument(
        "--sttm-file",
        type=str,
        help="Path to the STTM CSV file"
    )

    parser.add_argument(
        "--output-dir",
        type=str,
        default=None,
        help="Output directory for generated SQL (default: temporary directory)"
    )

    parser.add_argument(
        "--output-format",
        choices=["sql", "json", "both"],
        default="both",
        help="Output format for results (default: both)"
    )

    parser.add_argument(
        "--create-sample",
        action="store_true",
        help="Create a sample STTM file for testing"
    )

    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging"
    )

    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Only validate the STTM file without conversion"
    )

    args = parser.parse_args()

    # Setup logging
    blobhandler = setup_logging(args.verbose)
    logger = logging.getLogger(__name__)

    logger.info("Starting STTM to SQL Conversion System")

    # Validate environment
    if not validate_environment():
        logger.error("Environment validation failed. Please check your configuration.")
        sys.exit(1)

    # Set up output directory using temporary directory manager
    # if args.output_dir:
    #     # If user specified output directory, migrate it to temporary path
    #     output_dir = migrate_legacy_path(args.output_dir)
    #     os.makedirs(output_dir, exist_ok=True)
    # else:
    #     # Use default temporary output directory
    #     output_dir = str(get_output_directory())
    output_dir = str(get_output_directory())
    try:
        # Handle sample creation
        if args.create_sample:
            sample_path = os.path.join(output_dir, "sample_sttm.csv")
            create_sample_sttm(sample_path)
            logger.info(f"Sample STTM file created at: {sample_path}")

            if not args.sttm_file:
                args.sttm_file = sample_path
                logger.info("Using created sample file for processing")

        if not args.sttm_file:
            logger.error("No STTM file specified. Use --sttm-file or --create-sample")
            sys.exit(1)

        if not os.path.exists(args.sttm_file):
            logger.error(f"STTM file not found: {args.sttm_file}")
            sys.exit(1)

        # Initialize orchestrator
        logger.info("Initializing STTM Orchestrator")
        orchestrator = OrchestratorAgent()

        # Process the STTM file
        logger.info(f"Processing STTM file: {args.sttm_file}")

        input_data = {
            "sttm_path": args.sttm_file
        }

        if args.validate_only:
            # TODO: Implement validation-only mode
            logger.info("Validation-only mode not yet implemented")
            sys.exit(0)

        # Execute conversion
        result = orchestrator.process(input_data)
        logger.debug(f"saramuns: {result}")


        if result["success"]:
            logger.info("STTM conversion completed successfully")

            # Generate output files
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            base_filename = f"sttm_conversion_{timestamp}"

            # Ensure output directory exists (it should already exist from earlier setup)
            os.makedirs(output_dir, exist_ok=True)
            # Save SQL output
            if args.output_format in ["sql", "both"]:
                sql_path = os.path.join(output_dir, f"{base_filename}.sql")
                with open(sql_path, 'w', encoding='utf-8') as f:
                    f.write(result["consolidated_sql"])
                logger.info(f"SQL script saved to: {sql_path}")

            # Save JSON output
            if args.output_format in ["json", "both"]:
                json_path = os.path.join(output_dir, f"{base_filename}.json")
                output_data = {
                    "success": True,
                    "timestamp": datetime.now().isoformat(),
                    "input_file": args.sttm_file,
                    "consolidated_sql": result["consolidated_sql"],
                    "sql_snippets_count": result.get("sql_snippets_count", 0),
                    "orchestrator_state": orchestrator.get_state().__dict__
                }

                with open(json_path, 'w', encoding='utf-8') as f:
                    json.dump(output_data, f, indent=2, ensure_ascii=False, cls=CustomJSONEncoder)
                logger.info(f"JSON output saved to: {json_path}")

            # Print summary
            print("\n" + "="*60)
            print("STTM TO SQL CONVERSION COMPLETED")
            print("="*60)
            print(f"Input STTM File: {args.sttm_file}")
            print(f"SQL Snippets Processed: {result.get('sql_snippets_count', 0)}")
            print(f"Output Directory: {output_dir}")

            if args.output_format in ["sql", "both"]:
                print(f"SQL Script: {sql_path}")
            if args.output_format in ["json", "both"]:
                print(f"JSON Output: {json_path}")

            print("\nGenerated SQL Preview:")
            print("-" * 40)
            sql_preview = result["consolidated_sql"]
            single_line_sql = sql_preview.replace("\n", "")
            logger.info(f"SQL PREVIEW: {single_line_sql}")
            
            # logger.info(f"SQL PREVIEW: {sql_preview}")
            # print(sql_preview)
            # if len(result["consolidated_sql"]) > 500:
            #     print("... (truncated)")
            print("="*60)

        else:
            logger.error(f"STTM conversion failed: {result.get('error', 'Unknown error')}")

            # Save error report
            error_report_path = os.path.join(output_dir, f"error_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
            error_data = {
                "success": False,
                "timestamp": datetime.now().isoformat(),
                "input_file": args.sttm_file,
                "error": result.get('error', 'Unknown error'),
                "orchestrator_state": orchestrator.get_state().__dict__
            }

            with open(error_report_path, 'w', encoding='utf-8') as f:
                json.dump(error_data, f, indent=2, ensure_ascii=False, cls=CustomJSONEncoder)

            print(f"\nError report saved to: {error_report_path}")
            sys.exit(1)

    except KeyboardInterrupt:
        logger.info("Process interrupted by user")
        sys.exit(1)

    except Exception as e:
        logger.exception(f"Unexpected error: {str(e)}")
        sys.exit(1)
    finally:
        blobhandler.flush()

if __name__ == "__main__":
    main()