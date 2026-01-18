from portkey_ai import Portkey
import json
import time
import requests
import argparse
import tiktoken
from datetime import datetime

# Initialize tiktoken encoder (using cl100k_base - OpenAI's standard)
encoder = tiktoken.get_encoding("cl100k_base")

def extract_request_text(request):
    """Extract all text content from a request object."""
    texts = []
    if isinstance(request, dict):
        messages = request.get("messages", [])
        for msg in messages:
            if isinstance(msg, dict):
                content = msg.get("content", "")
                if isinstance(content, str):
                    texts.append(content)
                elif isinstance(content, list):
                    for item in content:
                        if isinstance(item, dict) and item.get("type") == "text":
                            texts.append(item.get("text", ""))
        # Also include prompt if present (for completion models)
        if "prompt" in request:
            texts.append(str(request["prompt"]))
    return " ".join(texts)

def extract_response_text(response):
    """Extract all text content from a response object."""
    texts = []
    if isinstance(response, dict):
        # Handle chat completion format
        choices = response.get("choices", [])
        for choice in choices:
            if isinstance(choice, dict):
                message = choice.get("message", {})
                if isinstance(message, dict):
                    content = message.get("content", "")
                    if isinstance(content, str):
                        texts.append(content)
                    # Check content_blocks for Anthropic format
                    content_blocks = message.get("content_blocks", [])
                    for block in content_blocks:
                        if isinstance(block, dict) and block.get("type") == "text":
                            texts.append(block.get("text", ""))
        # Handle error responses
        if "error" in response:
            error = response.get("error", {})
            if isinstance(error, dict):
                texts.append(error.get("message", ""))
    return " ".join(texts)

def normalize_tokens(record):
    """Add normalized token counts to a record using tiktoken."""
    request_text = extract_request_text(record.get("request", {}))
    response_text = extract_response_text(record.get("response", {}))
    
    normalized_req = len(encoder.encode(request_text)) if request_text else 0
    normalized_res = len(encoder.encode(response_text)) if response_text else 0
    
    record["normalized_req_tokens"] = normalized_req
    record["normalized_res_tokens"] = normalized_res
    record["normalized_total_tokens"] = normalized_req + normalized_res
    record["normalization_method"] = "tiktoken-cl100k_base"
    
    return record

# Parse command-line arguments
parser = argparse.ArgumentParser(description='Export Portkey logs for a specific user')
parser.add_argument('username', help='Username to filter logs by (e.g., thushara.shenoi)')
parser.add_argument('--from-date', default='2026-01-01T00:00:00Z', help='Start date (default: 2026-01-01)')
parser.add_argument('--to-date', default='2026-01-31T23:59:59Z', help='End date (default: 2026-01-31)')
args = parser.parse_args()

username = args.username
print(f"Filtering logs for user: {username}")

portkey = Portkey(api_key="CV5juRY989Kuw5IXc2dvJMbXnfPq")

print("Creating export...")
export = portkey.logs.exports.create(
    filters={
        "time_of_generation_min": args.from_date,
        "time_of_generation_max": args.to_date,
        "metadata": {
            "_user": username
        }
    },
    description=f"Export logs for user: {username}",
    requested_data=[
        "id",                    # Unique identifier for the log entry
        "trace_id",              # Identifier for tracing related requests
        "created_at",            # Timestamp of the request
        "request",               # Request JSON payload
        "response",              # Response JSON payload
        "ai_org",                # AI Provider name
        "ai_model",              # AI Model name
        "req_units",             # Request tokens
        "res_units",             # Response tokens
        "total_units",           # Total tokens (request + response)
        "cost",                  # Cost in cents (USD)
        "cost_currency",         # Currency of the cost
        "response_time",         # Response time in milliseconds
        "response_status_code",  # HTTP response status code
        "config",                # Config ID used for the request
        "prompt_slug",           # Prompt ID used for the request
        "metadata"               # Custom metadata key-value pairs
    ]
)

export_id = export["id"]
print(f"Export created with ID: {export_id}")

# Start the export
print("Starting export...")
portkey.logs.exports.start(export_id=export_id)

# Poll for export completion
print("Waiting for export to complete...")
while True:
    status_res = portkey.logs.exports.retrieve(export_id=export_id)
    
    # Convert response to dict
    if hasattr(status_res, 'model_dump'):
        status_data = status_res.model_dump()
    elif hasattr(status_res, 'dict'):
        status_data = status_res.dict()
    else:
        status_data = json.loads(str(status_res))
    
    status = status_data.get("status", "")
    print(f"  Status: {status}")
    
    if status in ["completed", "success"]:
        print("Export completed!")
        break
    elif status in ["failed", "error"]:
        print(f"Export failed with status: {status}")
        exit(1)
    
    time.sleep(2)  # Wait 2 seconds before checking again

# Download the export data
print("Downloading export data...")
download_res = portkey.logs.exports.download(export_id=export_id)

# Convert response to dict
if hasattr(download_res, 'model_dump'):
    download_data = download_res.model_dump()
elif hasattr(download_res, 'dict'):
    download_data = download_res.dict()
else:
    download_data = json.loads(str(download_res))

# Get the signed URL and download the actual data
signed_url = download_data.get("signed_url") or download_data.get("url")

if signed_url:
    print(f"Downloading from signed URL...")
    response = requests.get(signed_url)
    records = response.json() if response.headers.get('content-type', '').startswith('application/json') else response.text
else:
    # If no signed URL, the data might be directly in the response
    records = download_data

print(f"\nExport contains {status_data.get('total_records', 'unknown')} records")

# Save the retrieved data to a JSON file
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
filename = f"export_data.json"

with open(filename, "w") as f:
    if isinstance(records, str):
        # Parse NDJSON (newline-delimited JSON) into a proper JSON array
        lines = records.strip().split('\n')
        parsed_records = []
        for line in lines:
            if line.strip():
                try:
                    parsed_records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        records_to_save = parsed_records
    else:
        records_to_save = records
    
    # Normalize tokens for each record
    print("Normalizing tokens...")
    for i, record in enumerate(records_to_save):
        normalize_tokens(record)
        if (i + 1) % 10 == 0:
            print(f"  Processed {i + 1}/{len(records_to_save)} records")
    
    print(f"  Completed normalizing {len(records_to_save)} records")
    json.dump(records_to_save, f, indent=2)

print(f"Data saved to {filename}")
