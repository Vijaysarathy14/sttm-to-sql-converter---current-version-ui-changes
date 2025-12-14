"""Base agent class for the STTM to SQL conversion system."""

import logging
from abc import ABC, abstractmethod
from typing import Dict, List, Any, Optional
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage
from langchain_openai import AzureChatOpenAI
import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), '../..'))

from config.config import get_azure_openai_config
from src.core.models import AgentMessage, AgentState

class BaseAgent(ABC):
    """Abstract base class for all agents in the STTM conversion system."""

    def __init__(self, agent_id: str, description: str):
        self.agent_id = agent_id
        self.description = description
        self.logger = logging.getLogger(f"{__class__.__name__}_{agent_id}")
        self.state = AgentState(agent_id=agent_id, status="initialized")

        # Initialize Azure OpenAI client
        config = get_azure_openai_config()
        self.llm = AzureChatOpenAI(
            azure_endpoint=config.endpoint,
            api_key=config.api_key,
            api_version=config.api_version,
            azure_deployment=config.deployment_name,
            temperature=config.temperature,
            max_tokens=config.max_tokens
        )

    @abstractmethod
    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process input data and return results."""
        pass

    def get_system_prompt(self) -> str:
        """Get the system prompt for this agent."""
        return f"""You are {self.agent_id}, a specialized agent in the STTM to SQL conversion system.

Description: {self.description}

Your role is to process specific types of mapping transformations and generate accurate SQL expressions.
Always respond with valid JSON containing your results.
Be precise and follow SQL standards.
"""

    def invoke_llm(self, messages: List[BaseMessage]) -> str:
        """Invoke the language model with messages."""
        try:
            response = self.llm.invoke(messages)
            return response.content
        except Exception as e:
            self.logger.error(f"Error invoking LLM: {str(e)}")
            raise

    def log_info(self, message: str):
        """Log an info message."""
        self.logger.info(f"[{self.agent_id}] {message}")

    def log_error(self, message: str):
        """Log an error message."""
        self.logger.error(f"[{self.agent_id}] {message}")

    def update_state(
        self,
        status: str,
        current_task: Optional[str] = None,
        results: Optional[Dict[str, Any]] = None,
        error_message: Optional[str] = None
    ):
        """Update the agent's state (SAFE: does not overwrite aggregated results)."""

        self.log_info(
            f"🔄 update_state called | status={status} | "
            f"current_task={current_task} | "
            f"results_param={'SET' if results else 'NONE'}"
        )

        # --- Update status & task ---
        self.state.status = status
        self.state.current_task = current_task

        # --- Handle errors ---
        if error_message:
            self.log_error(f"❌ update_state error_message: {error_message}")
            self.state.error_message = error_message

        # --- IMPORTANT FIX ---
        # ❗ Only set results if explicitly provided
        # ❗ Never overwrite existing aggregated results with None
        if results is not None:
            self.log_info(
                f"⚠️ update_state explicitly setting results keys: {list(results.keys())}"
            )
            self.state.results = results
        else:
            self.log_info(
                f"✅ update_state preserved existing results keys: "
                f"{list(self.state.results.keys()) if getattr(self.state, 'results', None) else 'NONE'}"
            )


    def get_state(self) -> AgentState:
        """Get the current state of the agent."""
        return self.state