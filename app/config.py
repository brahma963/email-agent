from dotenv import load_dotenv
from pydantic_settings import BaseSettings

# Load .env into the environment, so Pydantic AI also finds OPENAI_API_KEY.
load_dotenv()


class Settings(BaseSettings):
    google_client_id: str
    google_client_secret: str
    google_refresh_token: str
    database_url: str
    classifier_model: str = "gpt-5.6-luna"
    agent_model: str = "gpt-6-luna"
    poll_interval_seconds: int = 60
    company_name: str = "Harbor & Pine"
    company_description: str = "a home and outdoor store that sells on Amazon"
    dashboard_username: str = "admin"
    dashboard_password: str = ""


settings = Settings()