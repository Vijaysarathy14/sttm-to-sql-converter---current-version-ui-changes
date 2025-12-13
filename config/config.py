"""Configuration settings for the STTM to SQL conversion system."""

import os
from typing import Optional
from dataclasses import dataclass
from dotenv import load_dotenv
import yaml

load_dotenv()


@dataclass
class AzureOpenAIConfig:
    """Azure OpenAI configuration settings."""

    api_key: str
    endpoint: str
    api_version: str = "2024-02-01"
    deployment_name: str = "gpt-4"
    embedding_deployment: Optional[str] = None
    temperature: float = 0.1
    max_tokens: int = 4000

# @dataclass
# class SystemConfig:
#     """System configuration settings."""

#     sttm_input_path: str = "sttm_input/sttm.csv"
#     output_path: str = "output"
#     verbose: bool = False
@dataclass
class SystemConfig:
    """System configuration settings."""

        # Instead of one file, we now point to a folder containing multiple sheet-extracted CSVs
    sttm_input_dir: str = "sttm_input"

    # Will store dynamically detected CSV file paths (updated later in runtime)
    sttm_files: Optional[list[str]] = None  
    output_path: str = "output"
    verbose: bool = False


def get_azure_openai_config() -> AzureOpenAIConfig:
    """Get Azure OpenAI configuration from environment variables."""
    # Try VITE_ prefixed variables first (for .env compatibility), then fallback to non-prefixed
    api_key = os.getenv("VITE_AZURE_OPENAI_API_KEY") or os.getenv("AZURE_OPENAI_API_KEY")
    endpoint = os.getenv("VITE_AZURE_OPENAI_ENDPOINT") or os.getenv("AZURE_OPENAI_ENDPOINT")

    if not api_key or not endpoint:
        raise ValueError(
            "Azure OpenAI configuration missing. Please set VITE_AZURE_OPENAI_API_KEY "
            "and VITE_AZURE_OPENAI_ENDPOINT environment variables (or their non-VITE equivalents)."
        )

    # Get API version with fallbacks
    api_version = (
        os.getenv("VITE_AZURE_OPENAI_API_VERSION") or
        os.getenv("AZURE_OPENAI_API_VERSION") or
        "2024-02-01"
    )

    # Get deployment name with fallbacks
    deployment_name = (
        os.getenv("VITE_AZURE_OPENAI_DEPLOYMENT_NAME") or
        os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME") or
        "gpt-4"
    )

    # Get embedding deployment
    embedding_deployment = (
        os.getenv("VITE_AZURE_OPENAI_EMBEDDING_DEPLOYMENT") or
        os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT")
    )
    # config_path = os.path.join(os.getcwd(), ".env")
    # if os.path.exists(config_path):
    #     with open(config_path) as f:
    #         config = yaml.safe_load(f.read())
    # config = config["llm"]["openai"]

    return AzureOpenAIConfig(
        api_key=api_key,
        endpoint=endpoint,
        api_version=api_version,
        deployment_name=deployment_name,
        embedding_deployment=embedding_deployment,
        temperature=float(os.getenv("AZURE_OPENAI_TEMPERATURE", "0.1")),
        max_tokens=int(os.getenv("AZURE_OPENAI_MAX_TOKENS", "4000"))
    )


def get_system_config() -> SystemConfig:
    """Load configuration and prepare system paths."""
    
    config = SystemConfig(
        sttm_input_dir=os.getenv("STTM_INPUT_DIR", "sttm_input"),
        output_path=os.getenv("OUTPUT_PATH", "output"),
        verbose=os.getenv("VERBOSE", "false").lower() == "true",
    )

    # Auto-detect CSVs inside the input directory
    if os.path.isdir(config.sttm_input_dir):
        config.sttm_files = [
            os.path.join(config.sttm_input_dir, f)
            for f in os.listdir(config.sttm_input_dir)
            if f.lower().endswith(".csv")
        ]
    else:
        config.sttm_files = []

    return config
