# Cloud File Validation System

An event-driven, serverless file validation pipeline built on **Google Cloud Platform (GCP)** using **Terraform**, **Python**, **Cloud Run functions (2nd Gen)**, **Cloud Storage**, **Firestore**, and **GitHub Actions**.

---

## 1. Architecture Overview

    [User Uploads File]
            |
            v
    +-----------------------+

    |  GCS: Upload Bucket   |  (<project-id>-upload)
    +-----------+-----------+
                | Eventarc Trigger (google.cloud.storage.object.v1.finalized)
                v
    +-----------------------+      Check/Save SHA-256      +-----------------------+

    | Cloud Run Function    | <--------------------------> |   Cloud Firestore     |
    | (Python 3.12)         |                              |  (validated_hashes)   |
    +-----+-----------+-----+                              +-----------------------+

          |           |
      [Valid]     [Invalid]

          |           |
          v           v
    +-----------+ +---------------------------+

    |   Clean   | |    Quarantine Bucket      |
    |  Bucket   | | (+ <file>.report.json)    |
    +-----------+ +---------------------------+

### Validation Checks Performed (`src/validator.py`)
1. **File Size & Integrity:** Rejects empty (`0` byte) files and files exceeding `10 MB`.
2. **Allowed Extensions:** Restricts uploads strictly to `.pdf` and `.txt` files.
3. **Content / Magic Byte Verification:**
   * Flags disguised Windows executables (`MZ` header) regardless of extension.
   * Verifies `.pdf` files begin with the `%PDF` magic byte signature.
   * Verifies `.txt` files decode cleanly as valid `UTF-8` text rather than binary data.
4. **SHA-256 Hashing & Duplicate Detection:** Computes the file's `SHA-256` fingerprint and compares it against previously validated hashes stored in Firestore.
5. **Automated Quarantine Reporting:** Invalid, duplicate, or suspicious files are moved to the Quarantine bucket alongside a detailed `.report.json` file explaining every failed check.

---

## 2. Identity, Permissions & Security

### Dedicated Service Account (`file-validator-sa`)
Instead of using broad default roles (`Editor` or `Owner`), the application runs under a dedicated, least-privilege Service Account:

| IAM Role | Scope | Justification |
| :--- | :--- | :--- |
| `roles/storage.objectAdmin` | Specific Project Buckets Only | Read/delete files in `-upload` and write files/reports to `-clean` and `-quarantine`. |
| `roles/datastore.user` | Project | Read and write `SHA-256` hash records in Firestore for duplicate detection. |
| `roles/eventarc.eventReceiver` | Project | Receive Cloud Storage object creation events via Eventarc. |
| `roles/run.invoker` | Project | Allow Eventarc triggers to invoke the underlying 2nd-gen Cloud Run service. |
| `roles/cloudfunctions.developer` | Project | Allow GitHub Actions CI/CD to deploy updates to the Cloud Function. |
| `roles/iam.serviceAccountUser` | Runtime & Build SAs | Allow CI/CD deployments to attach the runtime and Cloud Build identities. |

### Keyless CI/CD Security (Workload Identity Federation)
* **Zero Static Keys:** No GCP JSON service account keys are stored in GitHub Secrets.
* **OIDC Authentication:** GitHub Actions authenticates to GCP via **Workload Identity Federation (WIF)**, restricted strictly by attribute condition (`assertion.repository == '<owner>/<repo>'`).

---

## 3. Repository Structure

    final-project/
    ├── src/
    │   ├── main.py              # Cloud Function event handler & GCS/Firestore routing
    │   ├── validator.py         # Core Python file validation & hashing logic
    │   └── requirements.txt     # Cloud Function runtime dependencies
    ├── tests/
    │   └── test_validator.py    # Pytest unit test suite (5 validation scenarios)
    ├── terraform/
    │   ├── main.tf              # GCP APIs, GCS buckets, Firestore, Service Account & IAM
    │   └── variables.tf         # Configurable project_id and region variables
    └── README.md                # Project documentation

*(Note: The GitHub Actions workflow resides at `.github/workflows/pipeline.yml` in the IT3200 repository root, since I made a subfolder for the project within my IT3200 class repo.)*

---

## 4. Local Testing (`pytest`)

To run the unit test suite locally without deploying to GCP:

    cd final-project
    python -m pip install pytest
    python -m pytest -v

The test suite (`tests/test_validator.py`) validates five scenarios using isolated temporary files (`tmp_path`):
1. Valid `.pdf` file passes validation and generates a 64-character `SHA-256` hash.
2. Empty (`0`-byte) file is rejected.
3. Oversized (`>10 MB`) file is rejected.
4. Duplicate file matching an existing `SHA-256` hash is rejected.
5. Disguised Windows executable (`MZ` header renamed to `.pdf`) is flagged as suspicious.

---

## 5. Installation & Deployment Guide

### Prerequisites
* Google Cloud Platform project with billing enabled
* Google Cloud CLI (`gcloud`)
* Terraform (`>= 1.5`)

### Step 1: Provision Infrastructure with Terraform
1. Authenticate with GCP and set your project ID:

       gcloud auth application-default login
       gcloud config set project <YOUR_PROJECT_ID>

2. Update `project_id` in `terraform/variables.tf` (or pass `-var="project_id=<YOUR_PROJECT_ID>"`).
3. Initialize and apply Terraform:

       cd final-project/terraform
       terraform init
       terraform apply

### Step 2: Deploy the Cloud Run Function
From the `final-project/` directory:

    gcloud functions deploy file-validator \
      --gen2 \
      --runtime=python312 \
      --region=us-central1 \
      --source=./src \
      --entry-point=process_uploaded_file \
      --trigger-bucket=<YOUR_PROJECT_ID>-upload \
      --service-account=file-validator-sa@<YOUR_PROJECT_ID>.iam.gserviceaccount.com \
      --set-env-vars="CLEAN_BUCKET=<YOUR_PROJECT_ID>-clean,QUARANTINE_BUCKET=<YOUR_PROJECT_ID>-quarantine"

### Step 3: Configure GitHub Actions CI/CD (Optional)
1. Create a Workload Identity Pool and OIDC Provider in GCP trusting `https://githubusercontent.com` scoped to your GitHub repository.
2. Grant `roles/iam.workloadIdentityUser` on `file-validator-sa` to your repository principal set.
3. Update `workload_identity_provider`, `service_account`, and bucket names in `.github/workflows/pipeline.yml`.
4. Push to `main`—GitHub Actions will automatically run `pytest`, `terraform validate`, and deploy the Cloud Function.

---

## 6. Live Verification Steps

    # 1. Upload a valid file (routes to -clean bucket and logs hash to Firestore)
    echo "Hello Cloud!" > sample.txt
    gcloud storage cp sample.txt gs://<YOUR_PROJECT_ID>-upload/
    gcloud storage ls gs://<YOUR_PROJECT_ID>-clean/

    # 2. Upload the same file again (detected as duplicate; routes to -quarantine with JSON report)
    gcloud storage cp sample.txt gs://<YOUR_PROJECT_ID>-upload/
    gcloud storage ls gs://<YOUR_PROJECT_ID>-quarantine/
    gcloud storage cat gs://<YOUR_PROJECT_ID>-quarantine/sample.txt.report.json