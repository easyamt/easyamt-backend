from google import genai


PROJECT_ID = "gen-lang-client-0222987100"

# Utiliza automáticamente las credenciales ADC.
client = genai.Client(
    vertexai=True,
    project=PROJECT_ID,
    location="global",
)

response = client.models.generate_content(
    model="gemini-3.8-flash",
    contents="""
    Eres un asistente de EasyAmt.
    Explica brevemente en español qué es
    una Anmeldung en Alemania y para qué sirve.
    """,
)

print(response.text)
