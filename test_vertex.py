"""Manual, billable Vertex smoke check; never run during imports or image builds."""
from app.core.settings import Settings


def main() -> None:
    settings = Settings()
    if not all((settings.google_cloud_project, settings.google_cloud_location, settings.gemini_model)):
        raise SystemExit("Set GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION and GEMINI_MODEL first.")
    location = settings.google_cloud_location
    if location != "eu" and not location.startswith("europe-"):
        raise SystemExit("Configure a verified EU Vertex location (eu or a supported EU region); no global fallback is allowed.")

    from google import genai

    # Local: developer OAuth ADC. Cloud Run: the attached easyamt-backend identity.
    # Never pass an API key, load a private key or select a service account here.
    with genai.Client(
        vertexai=True,
        project=settings.google_cloud_project,
        location=settings.google_cloud_location,
    ) as client:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents="Reply with exactly: EasyAmt Vertex AI connection OK",
        )
        print(response.text)


if __name__ == "__main__":
    main()
