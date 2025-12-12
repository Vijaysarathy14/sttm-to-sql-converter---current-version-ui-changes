import os
from langchain_openai import AzureChatOpenAI


class LLM:

    model = None
    config = None

    @property
    def dedupe_cte_prompt(self):
        return self.config["prompt"]["dedupe_cte"]

    @property
    def rename_cte_prompt(self):
        return self.config["prompt"]["rename_cte"]

    @property
    def function_prompt(self):
        return self.config["prompt"]["function_cte"]

    @property
    def generate_function_equivalent(self):
        return self.config["prompt"]["generate_function_equivalent"]


class ChatgptLLM(LLM):

    def __init__(self, config):
        self.config = config
        self.setup_openai_creds(config)
        self.model = AzureChatOpenAI(
            openai_api_type="azure",
            openai_api_key=os.environ["OPENAI_API_KEY"],
            azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
            openai_api_version=os.environ["OPENAI_API_VERSION"],
            azure_deployment="gpt-4o-mini",
            temperature=0,
        )

    def setup_openai_creds(self, openai_config):
        os.environ.update(
            {
                "OPENAI_API_TYPE": openai_config["type"],
                "OPENAI_API_VERSION": openai_config["apiVersion"],
                "OPENAI_API_BASE": openai_config["apiBase"],
                "OPENAI_API_KEY": openai_config["apiKey"],
                "AZURE_OPENAI_ENDPOINT": openai_config["apiBase"],
                "AZURE_OPENAI_API_KEY": openai_config["apiKey"],
            }
        )


class VertexaiLLM(LLM):

    def __init__(self, config):
        from langchain_google_vertexai import VertexAI

        self.config = config
        self.model = VertexAI(
            model_name=config["modelName"],
            allowed_model_args=["temperature"],
            temperature=0.1,
        )


class LLMFactory:
    def get_llm(self, llm_cfg):
        if llm_cfg["type"] == "openai":
            return ChatgptLLM(llm_cfg["openai"])
        elif llm_cfg["type"] == "vertexai":
            return VertexaiLLM(llm_cfg["vertexai"])

        raise NotImplementedError(f"LLM type {llm_cfg['type']} is not supported")

    # def get_embeddings(self,model="text-embedding-ada-002"):
    #     # from langchain_openai import AzureOpenAIEmbeddings
    #     # os.environ["AZURE_OPENAI_ENDPOINT"] = "https://sanjoy-llm-accelerator.openai.azure.com/"
    #     # del os.environ["OPENAI_API_BASE"]
    #     # embeddings = AzureOpenAIEmbeddings(
    #     #     azure_deployment="llm-acelerator-embedding",
    #     #     model=model,
    #     #     api_key="ede9daf6a5424bc181860e02ed75b492",
    #     #     api_version="2023-03-15-preview",
    #     #     openai_api_type="azure"
    #     # )
    #     from langchain.embeddings import OpenAIEmbeddings
    #     os.environ["OPENAI_API_TYPE"] = "azure"
    #     os.environ["OPENAI_API_VERSION"] = "2023-03-15-preview"
    #     os.environ["OPENAI_API_BASE"] = "https://sanjoy-llm-accelerator.openai.azure.com/"
    #     os.environ["OPENAI_API_KEY"] = "ede9daf6a5424bc181860e02ed75b492"
    #     MODEL = "text-embedding-ada-002"
    #     embeddings = OpenAIEmbeddings(
    #         deployment="llm-acelerator-embedding",
    #         model=MODEL,
    #     )
    #     return embeddings
