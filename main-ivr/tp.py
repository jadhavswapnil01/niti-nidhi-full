import os
import requests
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

API_URL = os.getenv("SCHEMES_API_URL")
ACCESS_TOKEN = os.getenv("ACCESS_TOKEN")

if not ACCESS_TOKEN:
    raise ValueError("ACCESS_TOKEN not found in .env")

headers = {
    "Authorization": f"Bearer {ACCESS_TOKEN}",
    "Content-Type": "application/json"
}

def get_schemes():
    try:
        response = requests.get(API_URL, headers=headers, timeout=10)

        if response.status_code == 200:
            return response.json()
        elif response.status_code == 401:
            print("❌ Unauthorized: Invalid or expired token")
        else:
            print(f"❌ Error {response.status_code}: {response.text}")

    except requests.exceptions.RequestException as e:
        print("❌ Request failed:", e)

    return None


if __name__ == "__main__":
    schemes = get_schemes()
    if schemes:
        print("✅ Schemes fetched successfully")
        print(schemes)
