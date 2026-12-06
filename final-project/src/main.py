import json
import os
import tempfile

import functions_framework
from google.cloud import firestore, storage
from validator import validate_file

# Initialize Google Cloud clients once when the function starts
storage_client = storage.Client()
db = firestore.Client()

# Bucket names are passed in via environment variables during deployment
CLEAN_BUCKET_NAME = os.environ.get("CLEAN_BUCKET")
QUARANTINE_BUCKET_NAME = os.environ.get("QUARANTINE_BUCKET")

@functions_framework.cloud_event
def process_uploaded_file(cloud_event):
    """Triggered automatically when a file is uploaded to the Upload bucket."""
    data = cloud_event.data
    upload_bucket_name = data["bucket"]
    file_name = data["name"]

    upload_bucket = storage_client.bucket(upload_bucket_name)
    blob = upload_bucket.blob(file_name)

    # 1. Download the uploaded file to temporary storage (/tmp)
    _, temp_local_path = tempfile.mkstemp()
    named_temp_path = os.path.join(tempfile.gettempdir(), os.path.basename(file_name))

    try:
        blob.download_to_filename(temp_local_path)
        os.replace(temp_local_path, named_temp_path)

        # 2. Fetch existing SHA-256 hashes from Firestore to detect duplicates
        known_hashes = {doc.id for doc in db.collection("validated_hashes").stream()}

        # 3. Run your local validation logic
        report = validate_file(named_temp_path, known_hashes)

        # 4. Route the file based on validation results
        if report["valid"]:
            clean_bucket = storage_client.bucket(CLEAN_BUCKET_NAME)
            upload_bucket.copy_blob(blob, clean_bucket, file_name)

            # Save the valid file's hash in Firestore so future duplicates get caught
            db.collection("validated_hashes").document(report["sha256"]).set({
                "file_name": file_name,
                "size_bytes": report["size_bytes"],
            })
            print(f"SUCCESS: '{file_name}' validated and moved to {CLEAN_BUCKET_NAME}.")
        else:
            quarantine_bucket = storage_client.bucket(QUARANTINE_BUCKET_NAME)
            upload_bucket.copy_blob(blob, quarantine_bucket, file_name)

            # Upload a JSON report explaining why the file was quarantined
            report_blob = quarantine_bucket.blob(f"{file_name}.report.json")
            report_blob.upload_from_string(
                json.dumps(report, indent=2),
                content_type="application/json",
            )
            print(f"QUARANTINED: '{file_name}' failed validation. Reasons: {report['reasons']}")

        # 5. Remove the original file from the Upload bucket
        blob.delete()

    finally:
        # Clean up temporary local files
        for path in (temp_local_path, named_temp_path):
            if os.path.exists(path):
                os.remove(path)