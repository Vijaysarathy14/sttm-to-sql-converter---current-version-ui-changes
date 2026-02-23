from dotenv import load_dotenv
from langchain_openai import AzureChatOpenAI
import os

# config/.env
load_dotenv()  # Load .env file
load_dotenv(dotenv_path="config/.env")
print("🔥 Azure OpenAI Endpoint:", os.getenv("AZURE_OPENAI_ENDPOINT"))
class LLMService:
    def __init__(self):
        self.client = AzureChatOpenAI(
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            azure_deployment=os.getenv("VITE_AZURE_OPENAI_DEPLOYMENT_NAME"),
            api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            api_version=os.getenv("OPENAI_API_VERSION"),
            temperature=0
        )

    def invoke(self, messages):
        response = self.client.invoke(messages)
        return response.content.strip()


llm_service = LLMService()