terraform {
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# 1. Enable required Google Cloud APIs automatically
resource "google_project_service" "apis" {
  for_each = toset([
    "storage",
    "firestore",
    "cloudfunctions",
    "cloudresourcemanager",
    "run",
    "eventarc",
    "iam",
    "cloudbuild",
    "artifactregistry"
  ])
  service            = "${each.key}.googleapis.com"
  disable_on_destroy = false
}

# 2. Create the Three Cloud Storage Buckets
resource "google_storage_bucket" "upload" {
  name                        = "${var.project_id}-upload"
  location                    = var.region
  force_destroy               = true
  uniform_bucket_level_access = true
  depends_on                  = [google_project_service.apis]
}

resource "google_storage_bucket" "clean" {
  name                        = "${var.project_id}-clean"
  location                    = var.region
  force_destroy               = true
  uniform_bucket_level_access = true
  depends_on                  = [google_project_service.apis]
}

resource "google_storage_bucket" "quarantine" {
  name                        = "${var.project_id}-quarantine"
  location                    = var.region
  force_destroy               = true
  uniform_bucket_level_access = true
  depends_on                  = [google_project_service.apis]
}

# 3. Create Firestore Database (stores SHA-256 hashes for duplicate checks)
resource "google_firestore_database" "database" {
  name        = "(default)"
  location_id = var.region
  type        = "FIRESTORE_NATIVE"
  depends_on  = [google_project_service.apis]
}

# 4. Identity Management: Dedicated Service Account for the Validator
resource "google_service_account" "validator_sa" {
  account_id   = "file-validator-sa"
  display_name = "Cloud File Validator Service Account"
  depends_on   = [google_project_service.apis]
}

# 5. Least-Privilege Permissions: Grant access ONLY to these 3 buckets & Firestore
resource "google_storage_bucket_iam_member" "upload_access" {
  bucket = google_storage_bucket.upload.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.validator_sa.email}"
}

resource "google_storage_bucket_iam_member" "clean_access" {
  bucket = google_storage_bucket.clean.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.validator_sa.email}"
}

resource "google_storage_bucket_iam_member" "quarantine_access" {
  bucket = google_storage_bucket.quarantine.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.validator_sa.email}"
}

resource "google_project_iam_member" "firestore_access" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.validator_sa.email}"
}

# Permissions required for Eventarc (Cloud Storage triggers) to invoke Cloud Run Functions
resource "google_project_iam_member" "eventarc_receiver" {
  project = var.project_id
  role    = "roles/eventarc.eventReceiver"
  member  = "serviceAccount:${google_service_account.validator_sa.email}"
}

resource "google_project_iam_member" "run_invoker" {
  project = var.project_id
  role    = "roles/run.invoker"
  member  = "serviceAccount:${google_service_account.validator_sa.email}"
}

# Allow Cloud Storage's internal service agent to publish upload events to Pub/Sub/Eventarc
data "google_storage_project_service_account" "gcs_account" {
  depends_on = [google_project_service.apis]
}

resource "google_project_iam_member" "gcs_pubsub_publisher" {
  project = var.project_id
  role    = "roles/pubsub.publisher"
  member  = "serviceAccount:${data.google_storage_project_service_account.gcs_account.email_address}"
}

# Look up project details (needed for the default Compute/Build service account email)
data "google_project" "project" {}

# Allow file-validator-sa to deploy updates to Cloud Functions via CI/CD
resource "google_project_iam_member" "cf_developer" {
  project = var.project_id
  role    = "roles/cloudfunctions.developer"
  member  = "serviceAccount:${google_service_account.validator_sa.email}"
}

# Allow file-validator-sa to attach itself as the runtime identity
resource "google_service_account_iam_member" "sa_self_user" {
  service_account_id = google_service_account.validator_sa.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.validator_sa.email}"
}

# Allow file-validator-sa to use the default Compute/Build service account during Cloud Build
resource "google_service_account_iam_member" "build_sa_user" {
  service_account_id = format("projects/%s/serviceAccounts/%s-compute@%s.%s", var.project_id, data.google_project.project.number, "developer", "gserviceaccount.com")
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.validator_sa.email}"
}