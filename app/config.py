from dotenv import load_dotenv
from pydantic_settings import BaseSettings

# Load .env into the environment, so Pydantic AI also finds OPENAI_API_KEY.
load_dotenv()


class Settings(BaseSettings):
    google_client_id: str
    google_client_secret: str
    google_refresh_token: str
    database_url: str
    classifier_model: str = "openai:gpt-5.6-luna"
    agent_model: str = "openai:gpt-6-luna"
    poll_interval_seconds: int = 60
    company_name: str = "Muse"
    company_description: str = (
        "the maker of the Muse brain-sensing headbands and the Muse meditation and sleep app"
    )
    # Comma-separated addresses or @domains. When set, only these senders get an answer.
    allowed_senders: str = ""
    dashboard_username: str = "admin"
    dashboard_password: str = ""


settings = Settings()