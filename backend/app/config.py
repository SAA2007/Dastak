from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    aws_region: str = "ap-southeast-2"
    dynamodb_prefix: str = "karobar_"
    s3_bucket_name: str = "karobar-ai-268387609819-sydney"

    llm_provider: str = "bedrock"
    bedrock_model_id: str = "apac.amazon.nova-pro-v1:0"
    bedrock_fallback_model_id: str = "global.amazon.nova-2-lite-v1:0"
    bedrock_embed_model_id: str = "global.cohere.embed-v4:0"

    meganova_api_key: str = ""
    meganova_base_url: str = "https://api.meganova.ai/v1"
    meganova_model: str = "gpt-4o-mini"

    hold_ttl_seconds: int = 600
    whatsapp_bridge_url: str = "http://127.0.0.1:3001"
    operator_simulate_rider_wa: bool = True


settings = Settings()
